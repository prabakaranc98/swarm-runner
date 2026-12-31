# When should an agent stop to reflect?

**Recommendation** — Keep reflection available to the agent. Automatically protect the hard budget. Test background consolidation separately, with its own cost limit and evidence of reuse.

A practical example is a five-person data study. One worker notices that a validation split has changed. It can save the new split and the source version, or ask another worker to replicate the result. A recipient who read the old version can reopen the source. A background job proposing a general lesson about validation must show a benefit on a different dataset before changing a default.

## Scale context three ways

| Direction | Mechanism | What to measure |
| --- | --- | --- |
| Vertical, within one agent | Bounded active notes, reversible focus, targeted retrieval and rereading a changed source | Correct recall, missing evidence and total input tokens per accepted result |
| Horizontal, across agents | Independent private contexts, addressed messages, shared versioned artifacts and peer verification | Distinct evidence that reaches the final decision, duplicate work, disagreement that changed an output, latency and total spend |
| Across time | Revisit prior work, propose a reusable note or skill, evaluate on a new case | Net time and cost saved after paying for reflection, transfer to unseen tasks and stale advice |

More workers increase simultaneous capacity. A downstream agent still has to find and verify the relevant result. Prefer a short claim, a source identity and an uncertainty over copying an entire history. Sharing is an explicit action within the granted audience. Keep the unabridged evidence addressable under its original permissions.

## What runs today

```mermaid
flowchart LR
    A[Agent chooses work] --> B[Tools and peer interactions]
    B --> C[Private observations and shared versions]
    C --> D[Fit the next prompt]
    D --> E[Report actual omissions when enabled]
    E --> A
    A --> F[Optional private note or focus]
    F --> D
    C -. proposed .-> G[Metered background review]
    G -. candidate only .-> H[Test on future tasks]
    H -. opt-in reuse .-> C
```

The agent can use `memory_write`, `memory_read` and `context_focus` when granted. A focus summary replaces automatic excerpts, preserves the journal and can be reset. Changes to tracked notes or referenced shared versions retire the summary. The completion of a round, a pass or a period of inactivity does not invoke an extra model. Existing compaction is mechanical.

With `context_policy.runtime_guide` enabled, the action loop can show a short status when it shortened feedback, fitted a partial teammate update, omitted a plan or clipped the prompt. The status uses spare space only. The host records the event even if the model cannot see a warning. This is a character budget for the harness. Actual usage comes from the provider. A focus summary cannot make a long tool response complete.

## Why an automatic trigger would be premature

[Replay](../../examples/replay_harness.py) found 1,563 measured prompts in the 21-run campaign. Six further prompts lacked context counters. Of 474 earlier size gaps, at least 394 fell within the minimum available space after even the largest correction reservation, with no private plan to omit. An unmodified prompt list could be reused during fitting and guidance added to it, then counted twice. The remaining gaps are unresolved. The replay also found 23 prompts with at least one partial message and 199 with a repeated read in the turn so far. These are prompt counts. Repetition can be legitimate.

New traces record final size, limit, reservation, actual clipping, shortened feedback, partial updates and whether an advisory fit. Old size gaps remain separately countable. A large prompt alone should never trigger an extra billable call.

## Experiment before adopting sleep or dreaming

1. **Baseline.** Keep mandatory context fitting and the same memory grants. Compare with and without a pressure advisory, keeping the rest of the instructions identical.
2. **Agent-requested review.** In a separate treatment, expose a request for a bounded review of selected evidence. Make it optional. Return a private candidate with sources. A stale candidate cannot overwrite newer work.
3. **Idle review.** Compare that request with a host-scheduled review only when work is idle, evidence has changed since the last review and the experiment has reserved funds. Cancel or defer it when foreground work needs resources. Prevent recursive scheduling. Charge all calls to the same campaign.
4. **Learning.** Compare candidate skills or notes on held-out tasks. Promote only when they improve cost-adjusted results. Preserve the prior version and rollback. No in-place program rewriting or automatic disclosure of private notes.

First vary one axis at a time. Compare a single worker to five, six and seven workers at equal total cost. Then hold team size fixed and vary context allocation. Include shared-source research, data analysis with a changed split and a creative brief reviewed blind. Compare a reused project against unrelated work to measure when background processing repays its cost.

[Sleep-time Compute](https://arxiv.org/abs/2504.13171) studies shifting computation ahead of queries and amortizing it across related requests. [Letta's dreaming controls](https://docs.letta.com/configuration/memory) illustrate alternative scheduling triggers. [Letta's swarm experiments](https://www.letta.com/blog/swarm-harness/) distinguish parallel contexts from managing a single worker's context. These motivate comparisons. Our release criteria depend on local results.
