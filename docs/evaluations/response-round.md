# Does giving authors priority improve corrections?

**Both teams solved the order. The priority branch was not exercised live.** This pair tests the complete SDK path and shows why the number of late messages alone is a weak measure of missed work.

Five Sonnet 5.6 agents per team had three synchronized rounds, identical private evidence and goals, a broadcast board, versioned requests, and an estimated $0.40 limit per team. The control ran first. The second condition added the response deadline, reserved prompt space and conditional ordering. Both ran through the Anthropic API. No responses or votes were scripted.

| Observation | Ordinary rounds | Response round enabled |
| --- | ---: | ---: |
| Model calls | 64 | 53 |
| Peak concurrent calls | 5 | 5 |
| Agent turns | 15 | 15 |
| Shared order versions | 2 | 2 |
| Messages | 16 | 16 |
| Deliveries without a later recipient prompt | 5 of 25 | 8 of 28 |
| Formal requests | 1 | 0 |
| Estimated USD | 0.333634 | 0.289144 |

Independent arithmetic for 126 units gives 16 oak crates at 12 each with no freight, totaling 192. Eleven ash crates cost 204 delivered and seven elm crates cost 211. Both final files state the winning quantity, demand, fee, total and rejected alternatives correctly.

In c0961650f18c404cb5156eff6dafc442 the freight specialist requested a change on version one. Turn 2.a000.1 received the full correction. The author cited it in version two, trace 223. In f37182d8dc6b4a46b1d254bcebe1e2e6 ordinary messages supplied the evidence. The final batch recorded no priority authors. Late messages included confirmations and checks on an already correct order. The observed difference in cost cannot establish an efficiency benefit.

## What changed

With the opt-in policy, an outstanding request delays early completion until resolved or the last round. The runtime checks the requested write identity and current bytes at the final barrier. Each eligible author keeps one turn and may decline or report a blocker. Others retain their scheduled turns. New formal requests close in the last round. Up to three complete requests share at most 1,600 characters within the message budget. Mandatory task text takes precedence. The trace records deferred reminders. A model reply does not prove agreement.

Offline tests replayed pre-deadline requests against archived shared versions from failed orders and checked that owners were scheduled first without duplicating the roster. This tests eligibility, not a counterfactual decision. A request originating only in the final round would be rejected with a deadline explanation. Ordinary messages and file handoffs have no guaranteed reply.

## Next experiment

Use a held-out document with a time-dependent update delivered between rounds through a study input. Keep the updated evidence, permissions, budget and timing identical. Randomize the policy order. Measure the fraction of open requests with a full prompt, an explicit response and independently verified correction. Count trials without requests separately. Compare against single-agent and ordinary-round controls. Do not count acknowledgements as fixes.

The targeted engine suite passed 138 tests with four skips. Both recorded runs passed audit_runtime.py. The UI preview sent both flags at 390 and 1280 pixels. The SDK wheel installed and previewed both conditions offline. No repeated live runs were used to select a favorable result.
