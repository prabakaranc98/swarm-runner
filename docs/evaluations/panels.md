# When reviewers disagree

**December 30, 2026 · local live evaluation.** [Run dashboard](http://127.0.0.1:4317/evaluations) · [Team output](http://127.0.0.1:4317/runs/9804c240bcc94df1ba73651954a6d6cd#artifacts) · [Costs and tools](live-panels.json) · [Panel evidence](panel-replay.json) · [Full run checks](newsletter-recheck.json)

The latest newsletter team completed all four files through ordinary corrections. It missed three of five runtime targets. In a separate experiment, independent readers overturned a demonstrably mistaken objection in a historical case and left two other files contested. The original runs remain unchanged. These results cover a single brief with assigned roles.

## The full run

[Trace the revision and its three reviews](http://127.0.0.1:4317/runs/9804c240bcc94df1ba73651954a6d6cd#work). The [brief](newsletter-plan.json) asked for an original newsletter concept and three editions. Four Luna, three Mistral Flash, two Nano and one Large agents worked across four rounds with ten slots, paced within 850,000 tokens and $1.15. Real provider calls peaked at ten simultaneously for 5.46 seconds. Average occupancy was 38.29% of ten slots over the traced interval. All 172 calls returned.

The pitch proposed trying one free AI task each week and deciding whether to keep, change or skip it. The editions covered a phone quiz, a shop sign and an offline reading exercise. The student, owner and teacher editions measured 171, 177 and 163 words against a 90–180 word brief.

Three files passed before the final round. The shop-owner author a002 saved v3 at trace 1527. Critics a004, a009 and a008 approved that exact write at 1575, 1586 and 1593. No other file changed in that round. **No split remained**, so the optional panel made zero calls. The run used 492,721 tokens in 164.2 seconds for an estimated $0.14677. Two of the [four full correction trials](repair.md) have now passed peer review. They used different harness settings.

| [Runtime check](trace-rules.json) | Observed | Target | Result |
|---|---:|---:|---|
| Rejected replies | 12 / 172 (7.0%) | ≤5% | Fail |
| Failed tool actions | 14 / 196 (7.1%) | ≤5% | Fail |
| Full messages in later recipient prompts | 219 / 249 (88.0%) | ≥90% | Fail |
| Shared writes | 14 | >0 | Pass |
| Mean input tokens | 2,376 | ≤2,700 | Pass |

- Seven truncated replies, three JSON errors and two bare tool names accounted for 49,227 tokens including their inputs. Of 108 versioned reads, 31 repeated a page within the same round. A reread can be appropriate after a context change.
- Eight writes and four reviews lacked a read of the current version. One claim and one size check also failed. Keep the safeguards. Measure whether surfacing the changed version and next valid read reduces retries.
- The team sent 33 messages. Of 249 intended recipient deliveries, 27 had no later prompt and three were absent despite a later prompt. One delivery was explicitly cited in a shared write. There were no formal handoffs. Measure important requests separately from broadcasts and reserve recipient turns for unresolved requests. Prompt inclusion alone cannot demonstrate comprehension.
- Peer approval leaves editorial gaps. The teacher lesson works offline, but drafting extra stems is optional and the example never demonstrates the AI prompt promised in the pitch. Test the pitch against each edition and observe readers attempting the task before drawing conclusions about usefulness.

## Independent review of historical splits

[Earlier trial C](http://127.0.0.1:4317/runs/a6044bdbb2434547a14cfbf6b56b6698#work) stopped because a reviewer said the teacher edition lacked an oral extension. Event 1073 contained that extension. Trace 1746 still objected. Two peers approved. A strict veto kept the file open.

| Live re-review | Valid votes | Result | Tokens | Seconds | Estimated USD |
|---|---:|---|---:|---:|---:|
| [Teacher v5](http://127.0.0.1:4317/runs/5494142c81cb452f81f185fea05eb663#work) | 2/2 | Both dismissed the objection | 6,859 | 8.64 | 0.00407 |
| [Two files](http://127.0.0.1:4317/runs/2bc2bc312ad34988846aa1537fc792af#work) | 3/4 | Both files still contested | 39,538 | 40.01 | 0.02113 |
| [Same two files again](http://127.0.0.1:4317/runs/b834d3f13d0f4eb2a171088d82ea5e89#work) | 4/4 | Teacher upheld, student split | 21,256 | 22.76 | 0.01191 |

Luna a000 and Mistral Large a001 independently cited the oral option at traces 61 and 68. The [second source](http://127.0.0.1:4317/runs/bace8f465de74aea8f61ab548ab67fd6#work) tested whether fresh reviewers would automatically wave work through. One reviewer read a page three times without voting. Another joined separate passages with ellipses and failed quote validation. We changed the instruction after a successful read and added an optional passage ID. The repeat used 46% fewer tokens and all four voted. Every live vote used a direct quote. Only contract tests exercised passage IDs. Sampling and simultaneous changes limit causal interpretation.

The three re-reviews and full run together used 560,374 tokens and an estimated $0.18388. No Firecrawl credits were used. Estimates use local model pricing. No newsletter was sent.

## Decision procedure and limits

1. In [Configure](http://127.0.0.1:4317/configure?study=newsletter), stage the final review, reserve a correction round and enable **Split decisions**. The default is off. The scheduler attempts panels after the final recheck, within the original budget.
2. Require a split on the current write. Skip files failing configured size requirements and block cases with more than 4,000 characters of objections. Select unused agents with read and review permissions, excluding the current author and current voters. Prefer provider diversity. A panelist gets one file. A small or occupied roster can leave no eligible panel.
3. Each panelist can list, read, check or pass. Messages and edits are closed. Require a prior successful shared read in this activation. Bind the vote to the write, original review IDs, roster, read ID and a contiguous 12–360 character passage. The host can resolve a displayed line ID to original text. A valid quote proves provenance only.
4. Only unanimous approval dismisses the original objections as a group. Any change request or missing vote keeps the file open. Structure, revision, size, research and reviewer requirements still apply. Reviewers may share model biases or previous context. Per-objection dispositions and false-dismissal rates on blinded held-out work remain open.
5. A replay starts a separate run with the same brief, roster and permissions. It checks the source files against their recorded writes, imports only declared files and relevant successful receipts, and excludes private workspaces and context packs. Only new model calls are metered. A replay can resolve the gate without generating any work. Its outcome is tracked separately from a full team's completion.

## Reproduce

Run from the repository root with the original local database and workspaces. These commands inspect or validate without calling providers. Append `--live` only to the first two commands to commission fresh work. A live replay has a default cap of 90,000 tokens and $0.20. Model outputs may vary.

```sh
PY=engine/.venv/bin/python
"$PY" engine/scripts/live_newsletter.py --concurrency 10 --repair-rounds 1 --dispute-panel-size 2 --pace-tokens
"$PY" engine/scripts/review_dispute.py a6044bdbb2434547a14cfbf6b56b6698 --size 2
export SWARM_PANEL_IDS="5494142c81cb452f81f185fea05eb663 2bc2bc312ad34988846aa1537fc792af b834d3f13d0f4eb2a171088d82ea5e89"
export SWARM_REPLAY_IDS="61afbf581cb044df9ce1b59a99fcbc69 ecdec263411f44a3bc39f1c744c48afa a6044bdbb2434547a14cfbf6b56b6698 9804c240bcc94df1ba73651954a6d6cd"
"$PY" engine/scripts/trace_evaluation.py 5494142c81cb452f81f185fea05eb663 2bc2bc312ad34988846aa1537fc792af b834d3f13d0f4eb2a171088d82ea5e89
"$PY" engine/scripts/trace_evaluation.py 9804c240bcc94df1ba73651954a6d6cd --rules docs/evaluations/trace-rules.json --plan docs/evaluations/newsletter-plan.json
"$PY" engine/scripts/parallel_audit.py 9804c240bcc94df1ba73651954a6d6cd
(cd engine && .venv/bin/python -m pytest -q tests/test_disputes.py tests/test_repair.py tests/test_repair_replay.py)
```

Apply work and communication thresholds to the full run only. Inspect panel-only runs for disjoint reviewers, valid quotes, preserved source receipts, missing votes and absence of edits.
