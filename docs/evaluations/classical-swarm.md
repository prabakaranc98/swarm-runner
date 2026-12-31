# Does this run demonstrate classical swarm intelligence?

Use the [Dorigo and Birattari definition](https://www.scholarpedia.org/article/Swarm_intelligence) as a research lens. Look for distributed decisions, local direct or environmental interactions, and group organization developing through those interactions. Keep robustness, scalability and quality as separate empirical questions. A fixed population can self-organize. A dynamic population can still follow centrally assigned commands.

## Which system ran?

SwarmEngine dispatches by experiment. In the social loop, the host chooses the communication graph, takes an inbox snapshot, schedules speakers, then publishes the batch and computes metrics. A speaker sees its private state and prior messages, never another speaker's current reply during that batch. A central event loop and global observers are compatible with decentralized decisions if they avoid feeding those observations back into decisions.

Teamwork studies use a different execution path. Individual agents choose actions under their tool grants. The host can assign reviewers and schedule response phases. A sparse routing graph restricts messages, but the shared workspace, claims, project summaries and work list can expose activity across the team. An environment used for indirect coordination counts as a local mechanism only if access to relevant signals is local. A globally visible board supports a useful separate experimental condition.

## Replayed evidence

Run `engine/.venv/bin/python engine/scripts/audit_locality.py` from the repository root to reconstruct local history from saved social events. This audit checks recipients against the configured graph and checks whether each recorded user prompt contains the expected recent inbox block. It does not rule out other information sources.

- The 36-agent Mistral majority trial cd15187f used a ring. All 216 deliveries of 108 messages obeyed the graph and all 108 prompts matched expected inbox history. Nine adjacent agents were instructed to remain committed. Three rounds permit at most three message hops across a ring with diameter 18. A message published in round one can affect at most two subsequent decision rounds. The final recorded split was 19–17.
- In four older three-agent Luna naming studies, the 88 recipient deliveries followed changing neighbor links. All 66 prompts contained the expected inbox history. One run reached consensus in round six. Three agents with reshuffled links give little evidence about scalability.
- In the five-agent Sonnet library trial, roles were open but board use was instructed. Peers negotiated a writer, released a competing claim and attempted a backup. Broadcast and shared access were global. No guide was delivered. See [campaign audit](production-campaign.md).

## Measurement repair

The old routine searched the inbox after the batch was published and could fall back to an unrelated message. Eighteen of 22 historical influence labels in the ring refer to same-round messages unavailable at decision time. The remaining four have plausible timing only. New traces log stance changes with all matching prior messages from the pre-decision inbox, including an empty list where appropriate. The operator should never interpret these as causal links.

Parsed stances are measurements. In round three, a007 endorsed beta while mentioning a neighbor arguing for alpha. The old parser recorded alpha. The new fallback preserves the previous state on ambiguous multiple mentions without a recognized commitment. It can miss a genuine change. Prior runs and their scores remain unchanged.

## Next controlled test

Compare isolated agents, a bounded ring, a global board and a designated coordinator. Keep the objective, allowed resources, total spend and evaluator fixed. In the ring condition, filter every observation channel, including file listings, changes, board queries and rewards. Mark mandatory roles and interventions in the trace. Vary the placement of committed agents and rotate IDs. Measure convention formation, recovery after removing an active peer, duplicate effort, convergence time relative to graph diameter, and objective outcome. Repeat across seeds. A selected leader or a dominant idea is evidence of self-organization only to the extent that the selection was left to participants and observed across trials.
