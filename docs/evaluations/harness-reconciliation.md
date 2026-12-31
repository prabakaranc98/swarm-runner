# Can an agent choose how to coordinate?

We found that the runner could discard a valid recipient, suppress a second message because its wording matched the first, or retain an obsolete failure beside a success. These are mechanical failures we can test without prescribing what a good team should say.

## Our design

Let an agent select an effect. Check the effect against the audience, grants, versions and budget. Record what happened so peers and evaluators can distinguish delivery, access, revision and acceptance. A team can complete a task without using every operation.

| Agent's intent | Available mechanism | What counts as evidence |
| --- | --- | --- |
| Share information | Send a message to one peer or reachable neighbors | Addressed recipients and subsequent prompt exposure |
| Invite a subset | Give a meeting an explicit audience | Delivery to the specified reachable peers |
| Offer work | Send a handoff, optionally with a file | Receipt for the recipient's copy, followed separately by reads, replies or citations |
| Coordinate a commitment | Post work, suggest a peer or claim an item | Owner and revision on the task board |
| Share or challenge an output | Publish a version, request a correction or review it | Write identity, versioned request and later response |
| Stop this turn | Pass | No new commitment |

For example, a lab member can ask two colleagues the same question separately. Both messages must travel. A recipient may respond with a finding, post a task or do neither. Calling a message a “handoff” in prose cannot copy a file or appoint its author. A decline does not prove disagreement about the underlying facts.

[Interaction definitions](../../engine/swarm_lab/harness/interactions.py) drive the JSON action parser and action prompt. Direct, nested and tool-shaped inputs resolve to the same action. Conflicting fields or an invalid audience cannot silently broaden delivery. Task state and private file transfer still use different handlers because their permissions and effects differ. These four built-in actions do not constitute a plugin API for new transports. Study tools remain independently pluggable through ToolKit.

## What the evidence supports

Replay the private archives from the project root. Omit the archive argument for the indexed campaign alone.

```sh
PYTHONPATH=engine engine/.venv/bin/python examples/replay_harness.py --archive engine/data/runs.sqlite
```

- In 21 Sonnet runs, 78 of 149 consolidation events had the original seed and complete recorded window. We excluded 71 clipped windows. The old result retained 38 of 141 non-summary observations. Reapplying the new selection kept 141. Both stayed inside the 16-entry cap. Stored characters including seeds grew from 56,828 to 62,838, about 10.6%. These small windows test loss with unused capacity. They cannot establish quality under overflow or actual billed prompt size.
- Of 1,542 replies, 89 lacked usable full normalized input. All 440 eligible interaction batches matched their recorded payloads. These contained 332 messages and 244 passes. No meetings or handoffs were represented.
- A separate older multi-provider archive included 3,301 eligible batches with 36 handoffs and nine meetings. Of those batches 3,230 matched the original recording, 49 differed and 22 were rejected. Recorded normalization varied across releases. Comparing both parsers directly on the same input against revision `8abe916` isolated two changed batches. One nested meeting now retains its audience. One nested handoff now retains its recipient and path. No additional batches were rejected relative to that revision.
- The parser comparison excludes reference credit, which requires a fitted prompt, and uses the stored actor grants with shorthand enabled. It executes no actions. The replay cannot show whether the agents made good choices, noticed feedback or improved their deliverables.

The independent review reproduced stale summaries, collisions in Japanese keys containing a colon and a space, and regressions with literal quoted keys and private annotations. Regression tests cover these cases, conflicting audiences, private passes, repeated text sent to distinct peers and a full eight-entry prompt. New keys with ambiguous delimiters are encoded explicitly. Missing information in already compacted journals cannot be reconstructed.

## Reference designs and independent decisions

- [Letta's architecture comparison](https://www.letta.com/blog/studying-swarm-architectures/) and [swarm harness experiments](https://www.letta.com/blog/swarm-harness/) explore different ways to organize parallel context. We can vary who directs work independently of who can see a document.
- [Claude Code teams](https://code.claude.com/docs/en/agent-teams) combine direct messaging with a shared task list. Our task board records commitments. The inbox retains the original audience.
- [OpenAI's handoffs](https://openai.github.io/openai-agents-python/handoffs/) expose delegation as a callable operation. Our file offer leaves the receiving agent free to decide whether to act. It does not switch the active model or transfer ownership.
- [LangGraph's graph API](https://docs.langchain.com/oss/python/langgraph/graph-api) makes state updates and merge rules explicit. Our immediate need is smaller. Preserve versions and reject conflicting writes while allowing discussion to proceed.

## Open checks

Run a paired live comparison at fixed model, spending cap, team size and inputs. Include a revision after a handoff, independent search, and a creative task with blind review. Record delivery success, quality, stale decisions, repeated work, prompt tokens and cost. Do not reward the number of handoffs. Keep a single-agent comparison for tasks where collaboration could be unnecessary.

Legacy observer scores still use prompt, path and tool hints. They are heuristic and should stay outside success criteria. Recovery checks include tool descriptions. Finish any in-flight study on its original build or start a fresh study when fingerprints differ.
