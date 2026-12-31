"""Follow declared inputs to recorded output versions without exporting prompt or document text."""

from collections import Counter, defaultdict
import json

from swarm_lab.harness.goal_audit import goal_audit


def _events(db, run_id, agents):
    prompts, actions, messages = {}, {}, {}
    for seq, actor, kind, raw in db.execute(
        """
        SELECT seq,agent_id,kind,payload_json FROM events WHERE run_id=?
        AND kind IN ('message','prompt','action','reply') ORDER BY seq""",
        (run_id,),
    ):
        if not actor:
            continue
        event = json.loads(raw)
        person = agents[actor]
        turn = actor, event.get("turn_id")
        if kind == "message":
            key = event.get("message_id")
            if key and event.get("sender") == actor:
                messages[key] = seq, actor, set(event.get("recipients") or ())
                person["messages"] += 1
        elif kind == "prompt" and turn[1]:
            refs = set(event.get("input_refs") or ())
            # Do not infer presentation from delivery or quoted text.
            shown = {}
            for key, channel in (event.get("message_inputs") or {}).items():
                if key in messages and actor in messages[key][2] and "msg-" + key in refs:
                    shown[key] = channel
            prompts[turn] = (seq, refs, shown)
            person["prompts"] += 1
            person["prompts_with_peer_input"] += bool(shown)
            person["results_recalled"] += len(event.get("retained_results", ()))
            person["prompts_with_notes"] += bool(event.get("memory_inputs"))
            plan = event.get("plan_input") or {}
            if plan.get("shown") and plan.get("state") == "current":
                person["current_plan_prompts"] += 1
            if (event.get("project_inputs") or {}).get("tasks"):
                person["task_board_prompts"] += 1
        elif kind == "reply":
            person["invalid_replies"] += event.get("parse") == "invalid"
        elif kind == "action" and event.get("ok") and event.get("action_id"):
            actions[actor, event["action_id"]] = (seq, turn[1], set(event.get("uses") or ()))
    return prompts, actions, messages


def team_audit(db, run_id, paths):
    """One snapshot, two clocks. Join events and traces by identities, never by nearby timestamps."""
    row = db.execute(
        """SELECT status,config_json,metrics_json,teamwork_artifacts.payload_json
        FROM runs LEFT JOIN teamwork_artifacts ON runs.id=teamwork_artifacts.run_id
        WHERE runs.id=?""",
        (run_id,),
    ).fetchone()
    if not row:
        raise KeyError(run_id)
    status, config, metrics, observation = row
    cfg = json.loads(config)
    obs = json.loads(observation or "{}")
    versions = {
        v["path"]: (v["write_id"], v["sha256"])
        for v in obs.get("artifact_versions", [])
        if v.get("path") and v.get("write_id") and v.get("sha256")
    }
    targets = dict.fromkeys(paths if paths is not None else versions)
    agents = defaultdict(Counter)
    tools = defaultdict(Counter)
    for i in range(cfg["n_agents"]):
        agents[f"a{i:03d}"]["prompts"] = 0
    prompts, actions, messages = _events(db, run_id, agents)
    reads, sources, drafts = {}, {}, {}
    writes = defaultdict(list)
    origins = {}
    peer_reads = defaultdict(set)
    completed = set()

    def citations(actor, turn, action, uses):
        prompt = prompts.get((actor, turn))
        receipt = actions.get((actor, action))
        if not prompt or not receipt or receipt[1] != turn or receipt[0] <= prompt[0]:
            return []
        return sorted(prompt[1].intersection(receipt[2], uses))

    def inputs(actor, turn, action, uses):
        links = []
        for ref in citations(actor, turn, action, uses):
            if (actor, ref) in reads:
                links.append(dict(reads[actor, ref]))
            elif ref.startswith("msg-") and ref[4:] in prompts[actor, turn][2]:
                key = ref[4:]
                _, sender, _ = messages[key]
                if sender != actor:
                    links.append(
                        dict(
                            sender=sender,
                            message=key,
                            channel=prompts[actor, turn][2][key],
                            cited_reads=sources.get(key, []),
                        )
                    )
        return links

    for seq, kind, raw in db.execute(
        """
        SELECT seq,kind,payload_json FROM traces WHERE run_id=? AND
        (kind IN ('tool_call','file_write') OR (kind='effect'
          AND json_extract(payload_json,'$.receipt.message_id') IS NOT NULL)) ORDER BY seq""",
        (run_id,),
    ):
        p = json.loads(raw)
        actor, turn, action = p.get("agent_id"), p.get("turn_id"), p.get("action_id")
        if not actor:
            continue
        person = agents[actor]
        if kind == "tool_call":
            name = p.get("tool")
            person["tools"] += 1
            if name:
                tools[actor][name] += 1
            if not p.get("ok"):
                person["failed_tools"] += 1
                continue
            result = p.get("result")
            if not isinstance(result, dict) or result.get("skipped"):
                continue
            if name == "plan_update" and result.get("status") == "current":
                person["plans_saved"] += 1
            if name == "work_update":
                item = result.get("work_item") or {}
                if result.get("operation") in {"post", "claim", "complete"}:
                    person["task_updates"] += 1
                if item.get("state") == "done" and item.get("artifact"):
                    version = item["artifact"]
                    completed.add((item.get("owner"), version.get("path"), version.get("write_id")))
            if action and result.get("read_ref") == action:
                person["reads"] += 1
                reads[actor, action] = dict(tool=name, trace=seq)
                if name == "fs_read" and p.get("scope") == "shared" and result.get("write_id"):
                    version = result.get("path"), result["write_id"], result.get("sha256")
                    if version in origins and origins[version]["author"] == result.get("author"):
                        reads[actor, action]["source"] = origins[version]
                        peer_reads[version].add(actor)
        elif kind == "effect":
            receipt = p["receipt"]
            key = receipt["message_id"]
            if (
                p.get("state") == "returned"
                and receipt.get("ok")
                and key in messages
                and messages[key][1] == actor
                and (actor, action) in actions
            ):
                refs = citations(actor, turn, action, actions[actor, action][2])
                if refs and prompts[actor, turn][0] < messages[key][0]:
                    sources[key] = [reads[actor, ref] for ref in refs if (actor, ref) in reads]
                    person["posts_citing_reads"] += bool(sources[key])
        elif kind == "file_write" and p.get("write_id") and p.get("sha256"):
            linked = inputs(actor, turn, action, p.get("uses") or [])
            identity = (actor, p["write_id"], p["sha256"])
            if p.get("scope") == "private":
                drafts[identity] = linked
            elif p.get("scope") == "shared" and p.get("path") in targets:
                origins[p["path"], p["write_id"], p["sha256"]] = dict(path=p["path"], author=actor, trace=seq)
                if p.get("tool") == "publish" and p.get("source_write_id"):
                    linked += drafts.get((actor, p["source_write_id"], p["sha256"]), [])
                writes[p["path"]].append(
                    dict(
                        trace=seq,
                        author=actor,
                        round=p["round"],
                        write_id=p["write_id"],
                        sha256=p["sha256"],
                        inputs=linked,
                    )
                )
                person["output_writes"] += 1

    outputs = []
    for path in targets:
        history = writes[path]
        latest = history[-1] if history else None
        output = dict(path=path, writes=len(history), latest=latest)
        if latest:
            version = latest["write_id"], latest["sha256"]
            output.update(
                matches_recorded_version=versions[path] == version if path in versions else None,
                peer_readers=sorted(peer_reads[path, *version] - {latest["author"]}),
                completed_task=(latest["author"], path, version[0]) in completed,
            )
        outputs.append(output)
    people = {}
    for who, person in agents.items():
        grants = (cfg.get("tool_permissions") or {}).get(who)
        people[who] = dict(
            person,
            tool_calls=dict(tools[who]),
            plan_granted="plan_update" in grants if grants is not None else None,
        )
    return dict(
        status=status,
        success=json.loads(metrics or "{}").get("task_success"),
        goals=goal_audit(db, run_id, cfg, obs.get("common_goal")),
        agents=people,
        outputs=outputs,
    )
