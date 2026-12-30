"""Validate one lab request from JSON. Add --live to spend the configured model budget."""
import argparse
import asyncio
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from swarm_lab.config import get_settings
from swarm_lab.experiments.resolve import StartRunRequest, resolve_run_config
from swarm_lab.harness.manager import RunManager
from swarm_lab.providers.registry import ProviderRegistry


def load_request(path):
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Supply one JSON run request object")
    unknown = payload.keys() - StartRunRequest.model_fields.keys()
    if unknown:
        raise ValueError(f"Unknown run options: {sorted(unknown)}")
    request = StartRunRequest.model_validate(payload)
    config = resolve_run_config(request)
    if (config.provider == "mock" or not request.budget_usd or request.budget_usd <= 0
            or not math.isfinite(request.budget_usd) or request.budget_usd != config.budget_usd):
        raise ValueError("Choose a live provider and an explicit finite positive budget_usd")
    return request


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", type=Path)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    try:
        request = load_request(args.request)
    except (ValueError, OSError) as error:
        parser.error(str(error))
    manager = RunManager(get_settings().swarm_db_path, ProviderRegistry())
    try:
        report = manager.estimate(request)
        config = report["config"]
        print(json.dumps(dict(study=config["experiment"], agents=config["n_agents"],
                              scheduling=config["scheduling"], models=report["model_counts"],
                              max_tokens=config["max_tokens"], agent_max_tokens=config["agent_max_tokens"],
                              tokens=config["budget_tokens"], estimated_ceiling_usd=config["budget_usd"],
                              ready=report["provider_ready"])), flush=True)
        if not args.live:
            return 0
        if not report["provider_ready"]:
            parser.error(report["reason"] or "A provider is unavailable")
        record = await manager.start(request)
        print("started", record.id, flush=True)
        await manager._tasks[record.id]
        record = manager.get(record.id)
        print(record.status, record.stop_reason, flush=True)
        return int(record.status != "completed")
    finally:
        manager.close()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
