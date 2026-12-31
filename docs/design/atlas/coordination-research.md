# Who can observe a swarm interaction?

**Design decision.** Let agents choose how to coordinate within explicit permissions. Keep the audience of a message, access to an artifact, ownership of work and the right to schedule another turn independent. A can ask B alone to review a draft readable by C. C can see the draft without receiving the request. B can decline without changing the draft or acquiring the task.

## What the runner does

| Boundary | Current mechanism | Invariant to test |
| --- | --- | --- |
| Private state | An [agent harness](../../../engine/swarm_lab/harness/agent_harness.py) has its own memory, context and workspace. | Another agent cannot discover private filenames or content through summaries or listings. |
| Directed exchange | The [message service](../../../engine/swarm_lab/harness/collaboration.py) routes to recipient inboxes. A [file handoff](../../../engine/swarm_lab/harness/workspace.py) copies one version to the receiving workspace. | Sending, prompt inclusion, opening a version and accepting it are distinct events. |
| Shared records | A [work board](../../../engine/swarm_lab/harness/work_board.py) tracks work independently from discussion and shared files. | Publishing a file does not add a conversation to the file or grant ownership to readers. |
| Host state | The runtime stores traces, scheduling state and costs across agents. | Only authorized observations can flow back into a prompt or shared artifact. |

[Fixes, limitations and the twelve-run audit](coordination-validation.md)

## Reproduced gaps at revision `b10f296`

1. **A recap can widen the audience.** In an offline three-identity probe, A wrote a private file and addressed a meeting and handoff to B. C had an empty inbox. Passing [file metadata](../../../engine/swarm_lab/harness/observe.py) and the two trace events through the [recap builders](../../../engine/swarm_lab/harness/recap.py) and [follow-up prompt](../../../engine/swarm_lab/experiments/capstone/prompts.py) exposed the private filename and both messages to C. The shared recap contained the filename and handoff text. Neither output contained the file body. The probe exercised the builders directly, without a model. The original inbox check inspected only a slice of the prompt. The [expanded regression test](../../../engine/tests/test_board_run_fixes.py) now checks full prompts and the shared summary.
2. **A sparse message graph can coexist with global observations.** The [tool description](../../../engine/swarm_lab/harness/kit.py) discloses that successful web searches can post hits to the shared board. The [execution path](../../../engine/swarm_lab/harness/teamwork.py) writes the query and hits to a shared file. This is useful for open research. A study of strictly local interactions needs to disable that publication or constrain the readers. Audit listings, notices, work summaries and tool access together.
3. **A send can outlive the recipient’s last turn.** The [archived five-agent study](figure/peer-counts.json) recorded 9 of 11 direct deliveries and 9 of 20 broadcast deliveries in prompts. The other 13 had no later recipient prompt. The run contained no explicit handoffs. This measures exposure and leaves the effect of additional turns on quality open.

## Engineering order

1. **Enforce visibility on derived outputs.** Build common recaps from explicitly shared records and permitted aggregates. Keep restricted payloads in the operator trace. Test with distinct markers for a private filename, a file body, a directed note, an invitation, a handoff and a public artifact. Check every nonrecipient prompt and exported shared artifact, including after resume. Verify the public artifact remains visible.
2. **Make delivery observable.** Link message ID, recipient, turn and artifact version. Distinguish a missing prompt, an omitted message, an excerpt and an explicit response. For requests that require a reply, test bounded wake-ups under the existing deadline and spend limits. Routine broadcasts should remain cheap.
3. **Compare patterns before adding adapters.** Hold model, evidence, task, budget and evaluation fixed. Compare directed exchange alone, shared records alone and both together. Rotate identities. Measure unauthorized exposure, unanswered requests, duplicate work, verified output quality and cost. Require every adapter to pass the same visibility tests.

## What other systems clarify

- [AutoGen Core](https://microsoft.github.io/autogen/stable/user-guide/core-user-guide/framework/message-and-communication.html) distinguishes direct request and response from topic publication. Preserve which operations can return a response.
- [OpenAI Agents SDK](https://openai.github.io/openai-agents-python/handoffs/) transfers conversational control and can forward prior history. Our file handoff copies selected work. An adapter must explicitly map control and filter history.
- [LangGraph subgraphs](https://docs.langchain.com/oss/python/langgraph/use-subgraphs) can transform inputs and outputs across separate state schemas. Use a narrow interface when a worker has private history.
- [Letta shared memory](https://docs.letta.com/concepts/shared-memory) attaches a versioned repository to selected agents. Track which revision each agent has observed independently from which repositories it can access.
