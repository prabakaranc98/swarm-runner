# What changed when the swarm had to revise its work?

1 January 2027 · [Checklist guide](checklist-guide.md) · [36 live trials](release-repair.csv) · [Previous evidence](collective-gain.md)

**Nightly candidate.** The most informative assignment was a correction known to one agent. On the first attempt most swarms could not even post a draft. On the second, five of six delivered a correct, independently reviewed notice. We still saw many invalid actions. A parallel scheduler alone does not explain these outcomes.

All decisions in these trials used live Anthropic Claude Sonnet 5.6. Inputs, evaluators, capabilities, costs and schedules were controlled. Some studies intentionally assign a reader or restrict audience. Tool outcomes, revisions, messages and votes came from the runs. Offline tests used fixtures only for software contracts. Keep the local traces, prompts and outputs private.

## 1 · Find the first broken step

| Experiment | Observed result | What to change or test next |
|---|---|---|
| Independent scheduling, same assignment as the previous failure | Peak simultaneous calls reached 5, 6 and 7. The 5- and 6-agent runs passed. The 7-agent run sent 24 messages, exhausted its cap and left no solution. One timed-out call lacked usage. | Keep lease fencing, test suspension during a pending request, reconcile billing and measure work remaining at admission. |
| Correction, original instructions | 203 invalid JSON replies out of 224 replies. Five missing files. One correct body with an integer deadline instead of the required string. Even an approving reader could not make that file pass. | Clarify the schema and syntax. Keep malformed writes inert and show useful retry feedback. |
| Correction, clarified instructions | 80 invalid JSON replies out of 262. Five of six passed. One five-agent run again failed before publishing. | Evaluate constrained tool transport independently of prompt wording. Retain failed starts in the denominator. |
| Three-reader newsletter | All four current files passed two-peer review. The pitch reached version 3. Student, owner and teacher editions reached versions 3, 4 and 2. | Investigate 73 file reads and 33 peer checks out of 125 tool calls. Compare selective delivery with complete visibility. |
| Library accessibility walk | Five agents delivered one guide and a matching completion receipt. It covers arrival, navigation and a separate repair verifier. | Check task linkage after a competing edit. This assignment has no independent editorial approval gate. |
| Mechanism selection | Five of five ballots selected majority. The required threshold was three. A report compared majority and consensus. | Repeat with conflicting objectives and missing ballots. One unanimous vote does not establish collective intelligence. |

There were zero overlapping activations of the same actor in the measured runs. This measures scheduler occupancy. Model overlap does not establish independent reasoning. The local lease change uses elapsed time during exclusive ownership. It does not establish distributed fencing across hosts.

## 2 · Follow the correction

[Study](../../examples/revision_study.py) · A fictional repair cafe changes its venue, time, capacity and reservation deadline. The bulletin reader must read a published draft before the update can be retrieved. A different actor from the final author checks a frozen write against the original and amended bulletins. The reference is in the operator configuration and reviewer prompt. Keep secrets out of it. Normal acting prompts have no reference grant.

| Agents | Original, retention off / on | Clarified, retention off / on | Clarified versions off / on | Distinct writers off / on |
|---|---|---|---|---|
| 5 | Missing / missing | Approved / missing | 3 / 0 | 2 / 0 |
| 6 | Invalid / missing | Approved / approved | 2 / 3 | 1 / 3 |
| 7 | Missing / missing | Approved / approved | 2 / 3 | 2 / 3 |

In the successful five-agent run, a002 saved the first notice. The first correction request failed because the read had not returned. After reading the current version, a000 obtained R2, cited the tool receipt and revised the notice. Agent a002 cited a peer message and a read in the third write. Agent a000 approved that exact version. This reader was a prior contributor. The assessment was independent of the last writer and remained unblinded.

The five approved bodies included the new venue, time, date, seven available places, free entry, one small appliance and the 12 March cutoff. Four had multiple writers. Only one final write directly cited a message. Fifteen prompts carried rejected draft material across the clarified runs. Prompt exposure alone cannot prove a merge or attribute influence. The comparison bundles format guidance, retry feedback and a clearer deadline type. One seed per size and setting cannot identify the effect of retaining messages.

The longer newsletter produced an original concept called *Call It First*. Students test recall, shop owners check a guess against receipts, and teachers sort exit slips before deciding whom to help. One actor wrote the pitch, another wrote all three editions. The examples fit different constraints. The proposed return test has no reader data yet. No newsletters were sent.

## 3 · Separate more computation from collaboration

[Selection study](../../examples/selection_study.py) · Two new seven-by-seven assignments, seeds 977 and 991. Every solver could see the same complete matrix. The evaluator exhaustively ranked all 5,040 assignments for each input. A valid response also had to supply a worse feasible alternative and correct totals. Each condition had a $0.70 ceiling per input. A valid result could stop the run. Access and caps matched. Actual token usage varied.

| Condition | Correct submitted results | Estimated spend across both inputs |
|---|---:|---:|
| One solver | 2/2 | $0.064750 |
| Five isolated candidates with a fixed selector | 2/2 selected, 10/10 candidates | $0.269432 |
| Five agents allowed to communicate | 2/2 | $0.255930 |

The selector counted identical primary assignment arrays, breaking ties by earliest slot without seeing the grade. Slot zero won twice. Both swarms sent zero messages and produced one saved version. The swarm cost about four times as much as one solver for identical accuracy. This task saturated. A multiplier claim needs harder held-out work, a fixed compute comparison and evidence that agents used information from others.

## 4 · Separate speech, decisions and incentives

In the first public-goods run all five final messages backed ember, the hidden target. The old interpreter also picked up quoted clues and recorded three different stances. The prompt described unanimity even though payoff was based on plurality. Social checklist plans now use an explicit choice and public message. Only the message enters peer prompts. The previous stance survives malformed replies and the delivery is suppressed. Invalid decisions are visible in reply events. The SDK retains ordinary conversational mode by default.

| Protocol and reward | Decisions | Final outcome |
|---|---:|---|
| Inferred speech, shared | 30 inferred | Recorded cobalt. Ambiguous measurement. |
| Explicit, shared, 180 tokens | 5/30 valid | All 25 invalid responses reached the output limit. Discard this condition for behavior claims. |
| Explicit, shared, 768 tokens | 30/30 valid | Cobalt 3, flint 2. Target missed. |
| Explicit, individual, 768 tokens | 30/30 valid | Ember 3, cobalt 2. Target won by plurality. |

Both longer runs used five agents, six rounds, seed 71 and the same starting clues. The reward rule changed. A correct plurality can be smaller than the two-thirds consensus threshold. A single pair gives no reliable incentive effect. The disclosure metric still relies on wording. Do not use it as proof of truthfulness or free riding. Test whether showing earned rewards changes exploration.

## 5 · Evidence and limits

- 36 starts, 28 completed, 7 failed, 1 exhausted. Some completed social studies missed their objective. The CSV distinguishes completion, task flag, file validation and version approval. Blank columns mean the measure was inapplicable or not collected.
- Reported local estimate $8.370302 against $10 authorized. One missing usage result carried a $0.022796 provider reservation estimate. Counting the entire affected run at its $0.57 limit brings the conservative allocation to $8.413376. Actual provider billing remains unverified.
- A read-only reviewer reproduced premature lease loss and identified inspection bypass, stale review projection, untrustworthy truncated verdicts and trace sink failures. Regression checks include an unrelated exhibition catalogue, duplicate verdict fields, same-byte replacements, transport interruption and log failure. Cross-host recovery, stable quality across seeds and strict Sonnet deck support remain open.
- The controller and prompts changed between recorded conditions. The release snapshot aggregates earlier revisions too. No cross-framework ranking follows from these trials.

With the original private directories, regenerate the per-run table without invoking any model.

```sh
PYTHONPATH=engine engine/.venv/bin/python examples/audit_release_repair.py .swarm-lab/release-repair
```

The audit reads existing databases, checks matching receipts and provider identity and verifies saved dispatch and notice digests. Use the checklist artifact audit for the other deliverables. Keep original recordings when changing the software. The study scripts print a preview without `--live`.
