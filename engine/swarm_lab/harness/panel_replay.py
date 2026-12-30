"""Copy only reviewed shared evidence into a new, separately metered decision run."""
import json

from swarm_lab.harness.workspace import Workspace


def case_config(record, size, tokens, usd):
    if record is None or record.status != "failed" or record.stop_reason != "review_limit":
        raise ValueError("Select a completed live run that stopped at the review limit")
    if record.config.dispute_panel_size or record.config.panel_source or record.config.provider == "mock":
        raise ValueError("Select an original live run without a prior panel")
    return dict(record.config.model_dump(), panel_source=record.id, dispute_panel_size=size,
                rounds=1, repair_rounds=0, staged_review=False, budget_tokens=tokens, budget_usd=usd)


def copy_files(source, destination, paths):
    ledger = [row for row in source.ledger() if row.get("path") in paths]
    files = {}
    for path in paths:
        text, identity = source.read_version(path)
        last = next((row for row in reversed(ledger) if row["path"] == path), None)
        if not last or not identity.get("write_id") or identity["write_id"] != last["write_id"]:
            raise ValueError("Shared artifact changed outside its recorded revision")
        files[path] = text
    for path, text in files.items():
        target = destination.resolve(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as handle:
            handle.write(text.encode("utf-8"))
    # Keep the authentic IDs for dependency and review binding. No new author credit.
    with destination.ledger_path.open("x", encoding="utf-8") as handle:
        for row in ledger:
            handle.write(json.dumps(row) + "\n")


def validate_source(store, config):
    from swarm_lab.experiments.registry import get_teamwork_plugin
    from swarm_lab.harness.review_policy import policy_for
    from swarm_lab.experiments.resolve import resolve_run_config
    original = store.get_run(config.panel_source)
    expected = case_config(original, config.dispute_panel_size, config.budget_tokens, config.budget_usd)
    if config != resolve_run_config(expected) or store.context_documents(original.id):
        raise ValueError("A replay preserves the source roster, brief and permissions and excludes private context packs")
    plugin = get_teamwork_plugin(config.experiment)
    policy = policy_for(plugin)
    gate = (store.get_teamwork(original.id) or {}).get("acceptance") or {}
    if gate.get("policy_version") != policy.version(plugin.criteria):
        raise ValueError("The source used a different or unversioned review policy. "
                         "Choose a new review-limit run under the current policy.")
    return original


def import_case(store, root, config, criteria, destination, trace):
    original = validate_source(store, config)
    source = Workspace(root / original.id / "shared", initialize=False)
    copy_files(source, destination, criteria)
    for receipt in store.review_receipts(original.id):
        p = receipt.payload
        if not p.get("ok"):
            continue
        result = p.get("result") or {}
        if p["tool"] == "peer_check":
            if result.get("path") not in criteria or "panel" in result:
                continue
        else:
            result = {"source": result.get("source"), "query": result.get("query"),
                      "hits": [{"url": hit.get("url")} for hit in result.get("hits", []) if isinstance(hit, dict)]}
        trace.add("review_import", dict(source_run=original.id, source_seq=receipt.seq, agent_id=p["agent_id"],
                                        tool=p["tool"], result=result, ok=True,
                                        **({"research_source":p["research_source"]} if p.get("research_source") else {})))
