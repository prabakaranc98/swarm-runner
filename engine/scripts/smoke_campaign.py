import argparse
import asyncio
from collections import Counter
import hashlib
import json
from pathlib import Path
import socket
import tempfile
import time

import httpx
import uvicorn

from swarm_lab.config import Settings
from swarm_lab.harness.analysis_evidence import peer_file_evidence
from swarm_lab.harness.budget import Budget, token_cost
from swarm_lab.harness.manager import reset_run_manager
from swarm_lab.harness.types import RunConfig
from swarm_lab.providers import luna_responses
from swarm_lab.providers.registry import ProviderRegistry
from swarm_lab.schemas import ChatMessage

REPO = Path.cwd()
TERMINAL = {'completed', 'failed', 'stopped', 'budget_exhausted'}


def persist(root, report):
    (root / 'report.json').write_text(json.dumps(report, indent=2) + '\n')


async def preflight(settings, root, report, cap):
    request = luna_responses.prepare([
        ChatMessage(role='system', content='Return only a JSON object with action pass. No other text.'),
        ChatMessage(role='user', content='Confirm the action protocol.'),
    ], 64)
    if not settings.openai_api_key:
        raise RuntimeError('OpenAI credential is missing')
    counted = await luna_responses.count(settings.openai_api_key, request)
    if counted.input_tokens is None:
        raise RuntimeError('Luna count preflight was not accepted; no generation dispatched')
    budget = Budget(RunConfig(experiment='capstone_roundup', provider='openai', model=luna_responses.LUNA_MODEL,
                              luna_responses=True, budget_tokens=cap, budget_usd=1.0))
    bound = counted.input_tokens + 64
    reservation, _ = budget.try_reserve(bound, token_cost('openai', counted.input_tokens, 64, luna_responses.LUNA_MODEL))
    if not reservation:
        raise RuntimeError('Canary does not fit aggregate campaign budget')
    report['preflight'] = {'state': 'dispatched', 'counted_input_tokens': counted.input_tokens, 'reserved_tokens': bound, 'count_request_id': counted.request_id}
    persist(root, report)
    try:
        reply = await luna_responses.generate(settings.openai_api_key, request)
    except BaseException:
        budget.allocate_unknown(reservation)
        report['preflight'].update(state='unknown', allocated_tokens=bound)
        persist(root, report)
        raise
    if reply.usage is None:
        budget.allocate_unknown(reservation)
        report['preflight'].update(state='unknown', allocated_tokens=bound, request_id=reply.request_id)
        persist(root, report)
        raise RuntimeError('Canary usage unavailable; further generation stopped')
    inp, out = reply.usage
    budget.commit(reservation, inp + out, token_cost('openai', inp, out, luna_responses.LUNA_MODEL), reply.model)
    report['preflight'].update(state='settled', reported_model=reply.model, input_tokens=inp,
                              output_tokens=out, tokens=inp + out, estimated_usd=budget.cost_usd, request_id=reply.request_id)
    persist(root, report)
    from swarm_lab.harness.agent_turn import parse_actions
    if (reply.model != luna_responses.LUNA_MODEL or inp != counted.input_tokens or out > 64
        or reply.contract_error or reply.completion is None or reply.completion.finish_reason != 'stop'):
        raise RuntimeError('Canary model, tier, count, usage or completion contract failed')
    parsed = parse_actions(reply.completion.text)
    if parsed.get('broken') or not parsed.get('actions') or parsed['actions'][0].get('action') != 'pass':
        raise RuntimeError('Canary did not return a usable pass action')
    report['preflight']['verified_for_this_campaign'] = True
    persist(root, report)
    print(json.dumps({'stage': 'live_canary_passed', 'tokens': inp + out, 'model': reply.model}), flush=True)
    return inp + out, budget.cost_usd


async def run(args):
    root = Path(tempfile.mkdtemp(prefix=f'swarm-{args.mode}-smoke-', dir='/private/tmp'))
    report = {'kind': f'{args.mode}_smoke_campaign', 'token_ceiling': args.token_cap if args.mode == 'live' else 0,
              'workspace': str(root), 'results': [], 'state': 'preparing'}
    persist(root, report)
    print(json.dumps({'campaign': args.mode, 'evidence': str(root / 'report.json')}), flush=True)
    if args.mode == 'live':
        settings = Settings(_env_file=(REPO.parent / 'swarm-runner/.env', REPO / '.env'))
        try:
            used, cost = await preflight(settings, root, report, args.token_cap)
        except Exception as exc:
            report.update(state='preflight_blocked', error=f'{type(exc).__name__}: {str(exc)[:250]}')
            persist(root, report)
            print(json.dumps({'stage': 'preflight_blocked', 'error': report['error']}), flush=True)
            return
        # The existing account gate is changed only in this isolated process,
        # after count/create identity, tier, count parity and usage were verified.
        settings = settings.model_copy(update={'openai_luna_responses_account_verified': True})
        token_each = min(49_000, (args.token_cap - used) // 2)
        dollar_each = (1.0 - cost) / 2
        jobs = [dict(experiment='capstone_roundup', provider='openai', model=luna_responses.LUNA_MODEL,
                     luna_responses=True, n_agents=3, rounds=2, blog_rounds=1, mentor_enabled=False,
                     purpose='work', seed=7, scheduling=mode, concurrency=2, max_tokens=2048,
                     retry_attempts=1, prompt_condition='explicit', budget_tokens=token_each,
                     budget_usd=dollar_each) for mode in ('rounds', 'independent')]
    else:
        settings = Settings(_env_file=None, openai_api_key=None, mistral_api_key=None)
        from swarm_lab.experiments.catalog import experiment_catalog
        jobs = []
        if args.teamwork_matrix:
            jobs = [
                dict(experiment=experiment, provider='mock', seed=7, scheduling=mode,
                     n_agents=population, rounds=args.teamwork_rounds, blog_rounds=1, mentor_enabled=False,
                     purpose='work', concurrency=2)
                for experiment in ('capstone_roundup', 'mobile_planner', 'lunchbox_design')
                for population in (1, 2, 3)
                for mode in ('rounds', 'independent')
            ]
        else:
            for seed in (7, 11, 19):
                for spec in experiment_catalog()['experiments']:
                    teamwork = spec.get('runner') == 'teamwork'
                    for mode in (('rounds', 'independent') if teamwork else ('rounds',)):
                        jobs.append(dict(experiment=spec['id'], provider='mock', seed=seed, scheduling=mode,
                                         n_agents=3 if teamwork else 8, mentor_enabled=False, blog_rounds=1,
                                         purpose='experiment'))
                jobs.extend([
                    dict(experiment='majority', provider='mock', seed=seed, n_agents=8, committed_fraction=.25),
                    dict(experiment='public_goods', provider='mock', seed=seed, n_agents=8, incentive='individual'),
                ])
    registry = ProviderRegistry(settings)
    import swarm_lab.main as api
    api.registry = registry
    manager = reset_run_manager(root / 'runs.sqlite', registry)
    server = serving = None
    if args.teamwork_matrix:
        transport = httpx.ASGITransport(app=api.app)
        base_url = 'http://swarm.test'
    else:
        sock = socket.socket()
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(api.app, host='127.0.0.1', port=port, log_level='warning'))
        serving = asyncio.create_task(server.serve(sockets=[sock]))
        while not server.started:
            if serving.done():
                await serving
            await asyncio.sleep(.02)
        transport = None
        base_url = f'http://127.0.0.1:{port}'
    report.update(state='running', conditions=len(jobs))
    persist(root, report)
    limiter = asyncio.Semaphore(1 if args.mode == 'live' else 3)
    try:
        async with httpx.AsyncClient(transport=transport, base_url=base_url, timeout=30, trust_env=False) as client:
            async def one(payload):
                async with limiter:
                    response = await client.post('/runs', json=payload)
                    if response.status_code != 200:
                        report['results'].append({'config': payload, 'state': 'start_rejected', 'http_status': response.status_code, 'detail': response.json().get('detail')})
                        persist(root, report)
                        return
                    identity = response.json()['id']
                    started = time.monotonic()
                    last_log = started
                    stopped = False
                    while True:
                        record = (await client.get(f'/runs/{identity}')).json()
                        if record['status'] in TERMINAL:
                            break
                        now = time.monotonic()
                        if now - last_log > 20:
                            runtime = manager.runtime(identity)['runtime']
                            print(json.dumps({'run': identity, 'provider': payload['provider'], 'mode': payload.get('scheduling', 'rounds'), 'elapsed_s': round(now-started), 'started_turns': runtime.get('stages', {}).get('started', 0)}), flush=True)
                            last_log = now
                        if now - started > (210 if args.mode == 'live' else 90) and not stopped:
                            await client.post(f'/runs/{identity}/stop')
                            stopped = True
                        if now - started > 370:
                            task = manager._tasks.get(identity)
                            if task is not None:
                                task.cancel()
                                await asyncio.gather(task, return_exceptions=True)
                            record = manager.get(identity).model_dump()
                            break
                        await asyncio.sleep(.1)
                    replay = manager.replay(identity)
                    view = replay.get('teamwork') or {}
                    traces = manager.store.list_traces(identity)
                    actions = [entry.payload for entry in traces if entry.kind == 'tool_call']
                    settled = [entry.payload for entry in traces if entry.kind == 'model_attempt' and entry.payload.get('state') == 'settled']
                    budget = record.get('budget') or {}
                    telemetry = manager.runtime(identity)
                    result = {'id': identity, 'status': record['status'], 'stop_reason': record.get('stop_reason'),
                              'elapsed_seconds': round(time.monotonic()-started, 2), 'config': record['config'],
                              'budget': budget, 'metrics': record.get('metrics'), 'runtime': telemetry['runtime'],
                              'effects': telemetry['effects'],
                              'messages': len(replay.get('messages') or []), 'tool_calls': dict(Counter(row.get('tool') for row in actions)),
                              'successful_tools': sum(row.get('ok') is True for row in actions),
                              'rejected_tools': sum(row.get('ok') is False for row in actions),
                              'shared_reads': sum(row.get('tool') == 'fs_read' and row.get('scope') == 'shared' and row.get('ok') is True for row in actions),
                              'handoffs': sum(entry.kind == 'handoff' for entry in traces),
                              'artifact_present': bool(view.get('deck_produced')), 'artifact_validation': view.get('artifact_validation'),
                              'blog_status': view.get('blog_status'),
                              'model_attempts': len(settled), 'reported_models': sorted({str(row.get('reported_model')) for row in settled}),
                              'artifact_files': []}
                    if view:
                        result['peer_file_evidence'] = peer_file_evidence(traces, view).model_dump()
                        result['draft_checks'] = view.get('artifact_checks') or []
                    shared = manager.workspace_root / identity / 'shared'
                    if shared.exists():
                        for path in sorted(shared.rglob('*')):
                            if path.is_file() and not path.name.startswith('.'):
                                result['artifact_files'].append({'path': str(path), 'bytes': path.stat().st_size, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
                    allocated = budget.get('tokens_used', 0) + budget.get('tokens_unknown', 0) + budget.get('tokens_reserved', 0)
                    assert allocated <= payload.get('budget_tokens', record['config']['budget_tokens']), 'token cap violated'
                    report['results'].append(result)
                    persist(root, report)
                    print(json.dumps({'experiment': payload['experiment'], 'provider': payload['provider'], 'seed': payload.get('seed'), 'mode': payload.get('scheduling', 'rounds'), 'status': record['status'], 'tokens': budget.get('tokens_used', 0), 'successful_tools': result['successful_tools'], 'shared_reads': result['shared_reads'], 'artifact_present': result['artifact_present']}), flush=True)
                    if args.mode == 'live' and budget.get('bound_violated'):
                        raise RuntimeError('Provider bound violation; campaign stopped')
            # Live calls are sequential, with fixed disjoint per-run allocations.
            if args.mode == 'live':
                for payload in jobs:
                    await one(payload)
            else:
                await asyncio.gather(*(one(payload) for payload in jobs))
        report['state'] = 'finished'
        if args.mode == 'live':
            total = report['preflight'].get('tokens', report['preflight'].get('allocated_tokens', 0)) + sum(sum(row.get('budget', {}).get(key, 0) for key in ('tokens_used', 'tokens_unknown', 'tokens_reserved')) for row in report['results'])
            report['aggregate_allocated_tokens'] = total
            assert total <= args.token_cap
        persist(root, report)
    finally:
        if server is not None:
            server.should_exit = True
            await serving
        manager.close()
    print(json.dumps({'campaign': args.mode, 'state': report['state'], 'outcomes': dict(Counter(row.get('status', row.get('state')) for row in report['results'])), 'report': str(root/'report.json')}), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--mode', choices=['mock', 'live'], required=True)
    parser.add_argument('--token-cap', type=int, default=100000)
    parser.add_argument('--teamwork-matrix', action='store_true', help='Run offline study, population and scheduler comparisons')
    parser.add_argument('--teamwork-rounds', type=int, default=8, help='Main ticks per agent in the teamwork matrix')
    args = parser.parse_args()
    if args.teamwork_matrix and args.mode != 'mock':
        parser.error('--teamwork-matrix requires --mode mock')
    asyncio.run(run(args))
