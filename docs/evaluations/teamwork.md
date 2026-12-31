# Can a team turn its knowledge into a verified result?

[Illustrated trace](../design/atlas/07-trace.svg) · [Explore 27 recorded teams](teamwork.html) · [Evaluation checklist](../master-checklist.md) · [Native five-agent trial](../../examples/team_assignment.py)

**The biggest observed gap is between finding an answer and updating the deliverable.** Test that transition before expanding the tool catalog. These findings come from read-only replay of existing Anthropic runs on different engine revisions. No new model decisions were generated for this report.

## Follow one decision

In the seven-agent procurement run `scaling-comparison/harbor-7-0`, demand changed from a preliminary 140 units to 147. The buyer had to choose whole crates within supplier capacities, pay each supplier's freight once, and minimize cost before minimizing excess units.

| Recorded step | What happened |
|---|---|
| Event 81 | The writer began a decision with a partial set of quotes. |
| Events 83 and 94 | The last supplier's quote arrived while the writer was deciding. The shared draft used two suppliers and cost 211. |
| Events 98 and 104 | The writer received the missing quote on the board. |
| Tool traces 206, 228 and 370 | Three successful private Python calculations returned a cheaper feasible solution. |
| Events 111, 124 and 206 | The next prompts contained that result. |
| Events 117, 126, 223, 245, 271 and 297 | The computed ranking was absent. A bounded historical copy fits in each of those prompts. |
| Event 349 | The writer asked again for another supplier's terms. The run reached its cost limit without a second shared write. |

Events and tool traces use separate sequence numbers. The join uses actor and action identities. The evidence establishes a lost opportunity to revise. It cannot establish why the writer made its choices.

**Independent check.** Three B crates supply 51 units for 73 including freight. Twelve C crates supply 96 for 137. Together they supply exactly 147 for 210. The saved order of nine A and three B supplies 150 for 211. Enumerating all allowed crate counts with [the original scorer](../../examples/scaling.py) confirms that 210 is optimal.

Across all 14 procurement runs I matched the eight saved order files to the digests in their write receipts and regraded them. Seven had the optimal numbers, one was suboptimal, and six runs had no order. A numerically correct order can still fail the handover. For example, two optimal orders explicitly said a supplier quote was missing and did not establish global optimality. The historical task flags also reflect budget and final review failures.

## Across the sample

The selected runs cover 147 agent slots, 458 posts, and 40 tracked output paths, including individual submissions. Thirty paths received a versioned shared write. Six received multiple writes. Different graders, budgets, models of coordination and role assignments make the sample unsuitable for ranking policies.

| Question | Observation | Interpretation |
|---|---|---|
| Did agents get the shared goal? | The exact common goal appeared in all 124 first answered system prompts with a recorded goal for comparison. For the other 23 slots, the archive lacked a comparison goal. | Prompt inclusion alone cannot establish comprehension. |
| Could they plan? | Only 15 slots explicitly had the private planning tool. None saved a structured plan. In the library studies, 24 of 30 agents made a successful task post, claim or completion. | A private plan, shared work commitments and informal planning are distinct. Missing plan records do not establish a lack of reasoning. |
| Did knowledge reach shared work? | All eight published procurement orders cited a peer message. None of those citations had a complete link back to the sender's explicitly cited read. | A delivered quote may be correct even when its source is hard to audit. |
| Did review produce revision? | Peers read each of the six library guides. None received another write. The newsletter team revised three audience editions. A student edition cited both its earlier draft and the team's pitch. | A read, review, requested change and later version need separate receipts. A good draft may need no change. |
| Did parallel exploration finish? | The two fuel-economy teams called the fitting tool 40 times and wrote nine of ten model files. Both missed the shared report. | Count the integrated output separately from exploration. |
| Did discussion settle obligations? | The market teams sent 87 posts and produced one of two ledgers. Neither passed the original objective. | Discussion volume is a poor substitute for independently checked settlement. |

## What changed

- The action guidance now invites agents to attach exact references when sharing a finding or publishing a result. Agents choose whether to plan, delegate, challenge, revise or finish.
- The existing effect receipt joins a sent message to its action. The new SDK audit follows a successful read, the sender's cited references, a delivery to the recipient, the actual prompt, and a cited write. It reports missing links. It never credits matching prose. File readers are bound to path, version, digest and author.
- The optional `retain_results` setting takes a mapping from a granted tool name to one result field. During the current activation it fits up to one complete private observation per configured tool in remaining prompt space. A later failure supersedes an earlier result. Shared or versioned records remain under the existing version checks. Historical results can be wrong or outdated. They cannot authorize an action. The setting defaults to empty.
- The SDK and HTML report keep agent text private. The audit describes recorded versions. It does not check current disk contents or replace the task's grader.

Replay of 16 procurement and forecasting runs confirmed room for an additional complete Python result in **65 of 126** later prompts within the same activation. The additions totalled 22,233 characters. The other prompts include 52 with no additional placement and nine with insufficient evidence to tell. The seven-agent example still has six placements at 303 characters each. These are fixed-history fit checks. Later choices, costs and completion rates under this change are unmeasured.

**Correction.** The initial count of 74 included nine prompts from a single forecasting run. Its archived output was cut at 800 characters. Using that prefix underestimated the space required by the actual result. The replay now marks those prompts unknown and suppresses superseded values.

## What changed after the design review

The engineering checks below exercise the turn loop and stored observations offline. The archived procurement run predates these changes. Its writer had no need to hand off its own calculation, so the separate handoff defect cannot explain that run.

| Reproduced failure | Correction and check |
| --- | --- |
| A final communication slot could lose an earlier result after a different tool ran. | Keep eligible results within the same activation. A message can cite a shown read. An extra tool request still fails. |
| Enabling review removed recall even during ordinary drafting. | Reuse the remaining evidence allowance after earlier reads and draft recovery. Keep isolated dispute panels on their own evidence rules. |
| A field with value 70 suppressed an unrelated observation of 7. | Compare the complete, displayed feedback record. Another tool returning the same value cannot stand in for the original receipt. |
| Historical recall could reintroduce a field filtered from normal feedback. | Apply the same field filter to both paths. A retired private summary stays out of the prompt. |
| A complete document already included for review could displace a different result. | Reuse an identical, fully displayed excerpt from the same read. A partial excerpt still qualifies for full recall if it fits. |
| Checkpoints from before the option existed failed recovery. | An absent setting restores the original empty mapping. Changing the policy during recovery is still rejected. |

See the [turn tests](../../engine/tests/test_agent_turn.py) and [receipt and recovery tests](../../engine/tests/test_team_audit.py). The replay uses the recorded prompt and evidence limits. New traces include the space left after earlier evidence. For older traces with review or a final writer, missing allowances are marked unknown. Replay estimates capacity only. It does not authorize access or simulate future decisions.

## Next live evaluation

The [crew assignment example](../../examples/team_assignment.py) splits five travel-time rows across five private document grants. Each participant has equal access to planning, shared work, messages, memory, private Python and files. A shared objective requires a feasible optimum, a strictly worse feasible alternative, both pairs of recomputed metrics and an explanation. The runtime leaves leadership, task allocation and decision rules to the participants. The scorer checks objective values and requires a nonempty explanation. A reviewer must still check the explanation's logic.

For a controlled comparison, hold the brief, grants, team size, input, model, budget and schedule constant. Vary only retained private results. Run fresh instances and rotate row assignments. Predeclare completion with a correct artifact as the primary outcome. Report time until first feasible draft, old results recalled, corrections after later evidence, failed tools, duplicate calculations, token cost and unresolved work. Separately compare a solo solver with all five inputs to test whether collaboration adds value. Do not promote a default based on one successful run.

## Reproduce locally

From the repository root with the private archives installed, the following makes no provider calls.

```sh
export PYTHONPATH=engine
engine/.venv/bin/python examples/audit_teamwork.py board-trial scaling-comparison closing-control closing-window exploration-timing editorial-retry programme-pair market-settlement market-visible --html .swarm-lab/teamwork.html > .swarm-lab/teams.json
engine/.venv/bin/python examples/replay_results.py .swarm-lab/{board-trial,scaling-comparison,exploration-timing}/*/ > .swarm-lab/recall-replay.json
engine/.venv/bin/python examples/team_assignment.py
```

To enable private result recall, select the tool and result field in the existing context policy. Each grant still controls which agent can call the tool. Use a field that makes sense as a historical observation. A newer result from that tool replaces the earlier one. At most eight tool names can be configured.

```python
options["context_policy"] = {
    **options.get("context_policy", {}),
    "retain_results": {"python": "stdout", "context_read": "content"},
    "evidence_chars": 1200,
}
```

For one run, pass the expected targets so the audit also lists files nobody produced.

```python
from swarm_lab.sdk import audit_teamwork

report = audit_teamwork(run_id, directory=run_directory, paths=["dispatch.json"])
print(report["goals"], report["agents"], report["outputs"])
```
