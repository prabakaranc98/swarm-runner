# Agent Swarm Study Lab

[Swarm design (PNG)](docs/design/atlas/figure/swarm-design.png) · [Swarm schematic](docs/design/atlas/figure/swarm-schematic.pdf) · [Harness contract](docs/design/atlas/figure/harness-contract.pdf) · [Peer network](docs/design/atlas/figure/peer-interactions.pdf) · [Architecture figures](docs/design/atlas/README.md)

[How teams use evidence](docs/evaluations/teamwork.md) · [Explore 27 recorded teams](docs/evaluations/teamwork.html)

[Four-framework comparison](docs/evaluations/frameworks/README.md) · [Explore 56 live teams](docs/evaluations/frameworks/teams.html)

[Interactive checklist](docs/evaluations/releases/da496db.html) · [Latest findings](docs/evaluations/releases/da496db.md) · [Manifest](docs/evaluations/manifest.json) · [Run the checks](docs/evaluations/checklist-guide.md)

[Release plan and 12 epics](docs/release-plan.md) · [Single-agent audit against LangGraph](docs/evaluations/releases/970857a.md) · [Release checks and study outcomes](docs/evaluations/releases/b4ed87b.md)

[Master checklist and release blockers](docs/master-checklist.md)

[First release guide, primitive inventory, experiments and results](docs/release.md)

A lab for studying how agent swarms communicate, respond to different goals, and produce emergent behavior. Configure a run, watch messages and metrics, replay it, and compare conditions. The teamwork runner accepts configurations of up to 1,000 agents in one service. The latest matched live concurrency study covered five to seven.

This repository holds a custom Python FastAPI engine, OpenAI, Mistral, Anthropic and mock providers, four social experiments, a reusable teamwork runner for independent agents, and a Next.js exploration UI.

Current implementation guide: [independent-agent architecture](docs/architecture.md).
Build your own study with the [private Python SDK quickstart](examples/README.md).
Read the [live SDK and ten-agent results](docs/evaluations/sdk-and-contributions.md),
[swarm architecture comparison](docs/swarm-architecture-patterns.md) and
[release gates and experiment plan](docs/release-plan.md).
Testing and behavioral evidence: [evaluation guide](docs/evaluations.md).
Proposed platform evolution: [design RFC](docs/design/platform-rfc.md) and
[primary references](docs/design/references.md).

The core runtime is a custom harness. CAMEL, CrewAI, LangGraph, the OpenAI Agents SDK, the Claude Agent SDK, and Mistral subagents are not used as the engine.

Keep API keys on your machine. Copy `.env.example` to `.env` and fill keys there. Do not commit `.env`. Mock mode runs the UI, the starter experiments, and the capstone with no keys. A Mistral key is optional.

## What you can do

- Configure an experiment: study, population, model, topology, incentive, seed, and rounds
- See estimated cost before a live run starts
- Watch a live run: agent grid, message stream, communication graph, and metric charts
- Replay a finished run and scrub rounds
- Read the run trace of communications, handoffs, interactions, tool calls, and file writes
- Read an analysis of how the agents did, on the run page
- Compare two runs side by side
- Save a short “what we saw” note with a run
- Use live providers for the studio studies. Legacy fixtures are available offline for selected studies and provide no model quality evidence.

## Harness design

The swarm runner is general. A study can be knowledge work, a social situation, a market, a mechanism-design game, or an open-ended goal. The point is to watch agents interact and see what emerges.

The code is layered. Primitives feed the agent harness. The agent harness feeds the swarm.

- Primitives: tools, filesystem, bash and script interpreters, markdown memory, and the per-agent database.
- Agent harness: one agent's environment and the only caller of those primitives.
- Swarm: shared goal, shared context, messages, meetings, and handoffs. It runs the agent harnesses in parallel.

Studies can bind approved MCP operations to the same capability registry as
local tools. The browser can grant host-installed operations by name.

Each agent has its own harness: private memory, a private workspace, tools, and its own work. Agents run in parallel, so one can be designing while another tests.

The run page shows a work graph of who did what, a communication graph over time, and how long each agent worked. Each live call is priced by its own model. The token budget stays in force. A dollar cap stops the run only when one is set. Agents can claim work, see open claims, and must read a shared version before they write over it. A refused write names the author. Agents can open the rendered artifact to judge it against the goal before the mentor sees it. Coordination is scored separately from the deck.

## Agent environment and parallel execution

Each agent's working environment is its own workspace, private database, markdown memory, and tool permissions.

Agents run at the same time in those environments. They interact only through shared context, messages, meetings, and handoffs.

Studies register tools, filesystem actions, and script interpreters in the
capability registry. An omitted grant uses the study defaults. An explicit
list grants only the named tools. An empty list grants zero tools.

Under **Configure → Run documents**, add a brief, reference, or private
experimental input to a teamwork run. Choose the agent IDs that can read it
or leave the audience blank to share it with the team. The [run context
contract](docs/architecture.md#run-context-documents) also supports API clients.

## Independent scheduling

Teamwork runs accept `"scheduling":"independent"` to let each agent advance
through main-phase local steps without waiting for slow peers. The default
`"rounds"` mode retains synchronized rounds for existing experiments. Both
modes enforce per-agent ordering, concurrency, budget admission and shared
write rules. Blog and mentor phases still use explicit barriers.

The UI exposes agent timing and active-agent capacity. Independent replay
checkpoints group local progress; they do not imply simultaneous rounds.
Use lifecycle traces and timestamps for actual execution ordering.

## Storage layout

The runner uses ordinary storage, not a special intuition module.

- Per-agent store: `agents/<id>/agent.sqlite`, plus markdown `memory/journal.md` and `notes/`.
- Shared log: the lab SQLite database holds run state, messages, traces, and handoffs.
- Artifact storage: `shared/` holds the deck, blog, design view, and other published files.

A new experiment reuses the same three stores.

The swarm harness is the shared layer: common goal, shared context, messages, meetings, and handoffs of work and thoughts. Agents decide themselves when to meet or pass work. Subgoals and behavior can emerge or change. Roles are not assigned in advance.

Traces record private work, shared context, handoffs, and meetings, along with talk and tool calls.

The 10-agent AI 2026–2027 capstone asks the team to produce a presentation and publish its own `blog.md`. Replay verifies the final blog bytes against the producing agent action and workspace ledger. If there is no verified blog, the UI says so. The harness writes `trace-recap.md` separately and labels it as generated; mock runs produce the recap, not an agent-authored blog.

A mentor agent is not on the team. It reviews the deck and blog and gives hard feedback. After each critique, the team works together again. The lab records what changed in ideas, design, and quality, and who responded.

Each agent stores private reasoning, the action it tried, and what happened. Memory is summarized over time, including a quiet consolidation pass between stretches of work. The default mock capstone records an eight-Luna/two-Sol mix and makes no provider calls. Live capstone requires a verified model snapshot; assigning a model does not assign a role. Live capstone agents return JSON actions.

A reviewable live preset, not the default start, pins ten agents to `gpt-4o-2024-08-06` with 3 main rounds, 2 blog rounds, 1 mentor critique, and 1 revision round. `GET /experiments` includes that dry-run under `review_presets`, with the verified attempt bound kept separate from modeled throughput. A `mistral-small-2603` alternative uses the same phases and concurrency 1, because one Mistral attempt reserves 262,144 tokens. The default capstone config is unchanged. Custom agent goals and behavior are rejected above 480 characters rather than shortened. An accepted note stays in the prompt in full.

The run page shows the Marp slides, messages, tool calls, and each agent's `memory/journal.md`. To verify live coordination, use `/runs/{id}/events` and `/runs/{id}/trace`: match a successful read's `read_ref` to the next answered prompt's `input_refs` and to a subsequent action's validated `uses`. A named file handoff links the source and recipient writes and the recipient's read via `handoff_id`. A keyed journal read carries the refs of the entries it returned. These links show the information was presented and the agent cited it; they don't establish what the agent understood. IDs are scoped to a run.

## Two uses

- **Work**: run the swarm to get a usable deck, blog, and revised result.
- **Experiment**: run the same swarm and study it at agent, interaction, team, and critique levels.

Both uses keep the same traces.

Other studies on the same runner: open collective goal, social meetup, market exchange, and mechanism design vote.

## Interaction model

Agents talk as a collective. The lab does not force a `STANCE:` / `MESSAGE:` reply, and it does not require a two-line format.

- Social runs: each agent writes ordinary speech. They can ask, disagree, propose, or answer what they heard. The engine stores the spoken message. A stance is inferred later from the words, if analysis needs one.
- Teamwork and the capstone: agents can converse, question the work, propose a split, use tools, write files, and hand work to a teammate. Live capstone replies use JSON actions, including `say` for public messages. Mock mode produces scripted messages, tool traces, and a deck.

## What the harness can do

- Create 3 to 100 agents with identity, role, private goal, private memory, and incentive
- Route talk over random pairs, ring, small-world, fully connected, or a broadcast board
- Score individual, shared, or competing incentives
- Cap message length, truncate history, limit concurrency, and enforce token/cost budgets
- Log prompts, replies, senders, recipients, tokens, latency, and cost to SQLite
- Store a run trace of communications, handoffs, interactions, tool calls, and file writes
- Analyze finished runs from the stored trace without an API call. Teamwork re-analysis also stays local.
- Replay a finished or stopped run from that event log
- Run teamwork studies with a shared workspace, tools, memory, and observation of emergent work

The starter experiments are:

1. **Naming game** — agents invent names for an unmarked object; a shared convention can emerge.
2. **Majority / consensus** — binary opinions spread; an optional committed minority can tip the swarm.
3. **Public goods / information sharing** — the same search task under individual reward or shared reward; watch sharing versus free-riding.
4. **Competing incentives** — two camps paid only for their own agreed outcome; compare neighbor-only talk with global talk.

The swarm runner studies are:

5. **AI 2026–2027 capstone** — ten agents share the goal of presenting a sourced 2026 retrospective and 2027 outlook to PhD students, with implications for researchers, builders, and investors. The same team then enters a blog follow-up phase.
6. **School lunchbox design** — eight agents share a school lunchbox design goal. Completion requires a design note and a graphical view. Tools include Python, HTML/CSS, and a WebGL wireframe renderer. Per-agent goals and behavior are optional experimental settings.
7. **Open collective goal** — the shared goal can change; watch what result the team decides to make.
8. **Social meetup** — a social situation: talk, optional meetings, and a shared account of the conversation.
9. **Market exchange** — offers, private notes, and a shared ledger.
10. **Mechanism design vote** — agents propose a decision rule and write up what they settled on.
11. **Mobile planner** — three agents design a responsive planner with dated tasks, journal entries, and a vision board with local images. A goal's next step can become a task. Agents choose the starting section, task order, reflection prompts and goal groups in `planner.json`. The run page previews and downloads the standalone app.

Teamwork runs accept 1–1,000 agents. Use one agent as a baseline and two for a paired condition. The participation control chooses all agents, one agent per step, or a rotating subset. Social runs accept 3–100. Their 50 and 100 presets use short messages, truncated history, low-cost models and estimated admission.

### Strict live capstone

Live capstone defaults to 2,000,000 tokens, rejects budgets over 8,000,000 tokens and requires a documented per-request bound for every selected agent and mentor model. Select the exact model snapshot in the form or pass `model` explicitly. The previous GPT-6 Luna/Sol mixes are disabled: their whole-window reservations exceed the run cap, and Sol has no strict backend.

- [`mistral-small-2603`](https://docs.mistral.ai/models/mistral-small-4-0-26-03): reserves 262,144 tokens per attempt using the documented 256K context; the [Chat Completions contract](https://docs.mistral.ai/api/endpoint/chat) limits prompt plus requested completion to that context.
- [`gpt-4o-2024-08-06`](https://developers.openai.com/api/docs/models/gpt-4o): reserves the documented 128,000-token input ceiling plus the requested completion limit. OpenAI [documents the context limit](https://developers.openai.com/api/docs/guides/conversation-state#managing-the-context-window) and the [completion limit, including reasoning](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create). OpenAI marks this snapshot deprecated; it requires account access to the snapshot. No automatic fallback uses an unverified model.

These are conservative admission bounds; a run can stop before spending its requested token budget. One reservation covers one physical request without transport retries. Known usage replaces that reservation; a dispatch with unknown, invalid, or canceled usage keeps the full allocation without calling it reported usage. Length recovery needs its own reservation. The trace records each dispatch, denial, and settlement. A provider-reported violation is retained and stops the run, not clipped. These controls limit provider token usage under the documented request bounds; the USD meter is a rate-card estimate, not the invoice. Strict capstone analysis, including refresh, always runs locally.

#### Opt-in Luna Responses (account verification required)

The offline-tested route is disabled by default. It does not allow Luna through strict Chat Completions. For a live capstone API request, use `"provider": "openai", "model": "gpt-6-luna", "luna_responses": true` and no `model_mix`. The server also requires `OPENAI_LUNA_RESPONSES_ACCOUNT_VERIFIED=true`; do not set it until the intended project has been verified. A request flag alone cannot unlock the route. An estimate is local and does not check the account or preflight a prompt.

[OpenAI’s token-counting guide](https://developers.openai.com/api/docs/guides/token-counting) documents the exact Responses input count for the same model and input; the [OpenAI Help Center](https://help.openai.com/en/articles/4936856-what-are-tokens-and-how-to-count-them) confirms that the count is free and does not use normal inference quota. The adapter sends one frozen, stateless text prompt to both endpoints, with no hosted tools, prior response IDs or automatic truncation. After counting, it reserves `input_tokens + max_output_tokens` against the same run budget as every other attempt. [`max_output_tokens`](https://developers.openai.com/api/reference/resources/responses/methods/create) includes visible output and reasoning. Generation uses Standard processing; the adapter rejects counts above 272,000 instead of using the long-context rate band. The [Luna model card](https://developers.openai.com/api/docs/models/gpt-6-luna) publishes Standard rates of $0.10 input and $0.50 output per million tokens, with separate cache and regional pricing. The lab records rate-card estimates, not invoice totals.

A 16-token completion limit is not a fair test of tool use. After a rejected parse, the action runtime stores the normalized fallback `{"actions": []}` beside a bounded, secret-scrubbed copy of the provider completion and the specific parse rejection reason. A small real action probe needs a completion limit that can hold one JSON tool call, such as 256 output tokens, a 3-agent schedule, and a separately sized budget on the order of 18,000 tokens and $0.009. `retry_attempts` limits transport retries only. The action runtime allows one invalid-reply correction, then ends that agent's turn so another admitted agent can run if the budget still admits the call. Roles are not assigned; a later agent can still depend on an earlier write or handoff. Reply traces record parse outcome and finish reason when the adapter already provides one.

The count endpoint provides no documented binding ID to pin a later generation to the same deployment. The model card lists `gpt-6-luna` but does not document a separate immutable Luna ID. Before enabling the route, verify that the intended project can count and generate with these fields and returns the expected model ID, Standard tier, exact input usage and valid reasoning-inclusive output usage. A smoke check would establish observed behavior, not a future alias guarantee; if a hard cap requires a deployment-level guarantee beyond the documented same-model contract, keep the gate off until the provider confirms it. Any observed count, model or output drift is detected at settlement: reported usage is preserved, missing usage keeps the full reservation, and further admission stops. This cannot retroactively prevent a provider breach.

## Requirements

- Python 3.11 or newer
- Node.js 20 or newer

## Run locally

Clone the repository, check out this branch, then set up the engine and UI:

```bash
git clone <repository-url>
cd <repository>
git checkout <lab-branch>

cp .env.example .env

python3 -m venv engine/.venv
engine/.venv/bin/pip install -e "./engine[dev]"

npm install
```

Leave the key fields in `.env` blank to stay in mock mode.

Start the API on port 8765 (from the repo root). Watch only the engine package so a run that writes Python files does not restart the server:

```bash
engine/.venv/bin/uvicorn swarm_lab.main:app --app-dir engine --host 127.0.0.1 --port 8765 --reload --reload-dir engine/swarm_lab
```

Start the UI on port 4317 in a second terminal:

```bash
npm run dev
```

Open [http://127.0.0.1:4317](http://127.0.0.1:4317). The lab UI talks to the engine through the Next.js rewrite of `/engine/*` (engine default `http://127.0.0.1:8765`).

A typical mock session: pick an experiment and population, start the run, watch the live board, scrub the replay slider, open the finished run page to read the trace and analysis, save a “what we saw” note, start a second condition, then compare the two runs.

To open the analysis: start or pick a run, wait until it finishes, then stay on `/runs/<id>`. The Analysis card sits under the trace. The default write-up is deterministic and does not use a provider. Explicit re-analysis of a live non-teamwork run can use the configured provider and is billed separately.

Teamwork analysis adds `evidence` (recorded outcomes, counts, sample trace refs, and blog write provenance when available) and `unverified` (judgments the trace does not establish). Trace refs point to `seq` and `kind` in the same run's trace. When `evidence` is present, the legacy numeric `score` is a compatibility placeholder, not a measured zero. Older observation scores remain diagnostic only.

## Start the capstone

From the UI, choose **AI 2026–2027 capstone**, keep 10 agents, pick implicit or explicit prompts, pick work or experiment, and start a mock run. The run page shows the prompt condition, artifacts, traces and recorded outcomes, alongside labeled legacy heuristics.

From the API:

```bash
curl -s http://127.0.0.1:8765/runs \
  -H 'Content-Type: application/json' \
  -d '{"experiment":"capstone_roundup","n_agents":10,"provider":"mock","seed":7,"prompt_condition":"implicit"}'
```

Use `"prompt_condition":"explicit"` for the other condition. Add `"purpose":"work"` for a work run. Mock mode writes a scripted Marp deck, a generated trace recap, mentor critiques, traces, and heuristic diagnostics. It does not establish live coordination or an agent-authored blog.

Teamwork tools stay inside the run workspace under `engine/data/workspaces/<run_id>/`. Agents can search, read and write files, keep a small memory, render Marp markdown, and run a short allowlist of workspace commands. They do not get unrestricted host bash.

## Reusable teamwork engine

The capstone is one plugin on a general runner. `SwarmRunner` owns agents, private harnesses, parallel turns, shared context, meetings, handoffs, tools, traces, and observation. A plugin supplies the common goal, system prompts, mock plan, search briefing, an `ObservationSpec`, an optional follow-up such as the capstone blog, and an optional mentor loop.

Provider-backed action-only turns use `run_turn(TurnRequest, TurnPorts)` in `engine/swarm_lab/harness/agent_turn.py`. It fits the prompt, checks displayed evidence references, runs the action/feedback loop, and emits prompt, reply, and action records. A standalone caller can supply a private workspace and memory, a normalized completion function, and an event sink without creating a swarm or SQLite database. In capstone, the teamwork runner supplies those ports and retains the scheduler, phase prompts, attempt admission, shared locks, and message routing. Scripted mock plans and legacy prose turns keep their existing paths.

## Adopt or extend the runner

1. Keep `SwarmRunner` as the engine. Do not hard-code a study goal there.
2. Add a plugin with `id`, `kind`, `common_goal`, `default_n_agents`, `observation`, prompts, `mock_plan`, and `search`. Set `turn_protocol` to `actions` for action-only model replies or `legacy` for the existing prose-compatible parser.
3. Optional: `follow_up` plus `follow_up_mock_plan` / `follow_up_messages`.
4. Optional: `mentor` plus `mentor_revision_mock_plan` / `mentor_revision_messages`. The mentor is not added to the team.
5. Register new teamwork studies with `register_study(plugin, name=..., summary=..., defaults=...)` at application startup. The registration supplies catalog, request and dispatch metadata; see [the example](docs/architecture.md#extending-the-lab).
6. Mock plans are required so the study still runs with no API keys.
7. If `OPENAI_MENTOR_MODEL` or `MISTRAL_MENTOR_MODEL` is set and that provider is available, the mentor uses it. Otherwise the mentor uses the same provider as the run. Mistral is optional.

A study can register local tools, host-bound MCP tools, and versioned skills. Per-agent tool permissions and skill selections let the same study compare different agent configurations. See [capabilities and checkpoints](docs/architecture.md#capabilities-and-checkpoints).

Independent teamwork runs can resume after process loss from a sealed main-phase checkpoint. Use **Resume run** on the run page or `POST /runs/{id}/resume`. [Recovery behavior](docs/architecture.md#recover-an-interrupted-lab-run).

Taste, judgment, and agency are shared heuristic diagnostics, not verified psychological or behavioral measures:

- The initial system prompt sets each agent's starting labels and scores.
- Tool use, file writes, messages, and heard reviews or handoffs can move those scores.
- Each agent gets a short timeline. The team view lists who shifted, who stayed close to the prompt, and which interaction caused the shift.

Later knowledge-work, social, mechanism-design, or complexity studies can reuse the same runner and the same three measures.

## Add keys

Mock mode works with an empty `.env`. To call live models, put keys in `.env` on your machine (never commit that file):

```bash
OPENAI_API_KEY=...
MISTRAL_API_KEY=...
```

Restart the engine after editing `.env`. The home page then offers OpenAI and Mistral when the matching key is present. Default cheap models are `gpt-6-luna` and `mistral-small-latest`; override them with `OPENAI_MODEL` and `MISTRAL_MODEL` if needed.

If a live provider is selected without its key, the UI marks it unavailable and the engine refuses the run.

## Add an experiment

The UI catalog is loaded from the engine. New registered teamwork studies appear without adding a core dispatch branch or a TypeScript identifier union.

### Social study

1. Choose a unique lowercase experiment id.
2. Add defaults, a catalog entry, and the id in `EXPERIMENT_IDS` in `engine/swarm_lab/experiments/catalog.py`.
3. Implement agents, prompts, mock replies, scoring, and metrics in `engine/swarm_lab/experiments/runtime.py`. Mock replies are required so the study still runs with no keys.
4. Add extra request validation in `engine/swarm_lab/experiments/resolve.py` if the study needs it.
5. Add an optional friendly run-list label in `src/lib/lab-format.ts`. Add experiment-only form fields in `src/components/lab/config-form.tsx` if needed.
6. Cover the new id in `engine/tests/test_experiments.py`, then restart the engine.

### Teamwork study

1. Add a plugin next to `engine/swarm_lab/experiments/capstone/` with a common goal, prompts, mock plan, search function, and `ObservationSpec`.
2. Call `register_study` with the plugin and its name, summary and defaults, then import that module at application startup. IDs, supported defaults, catalog entries and dispatch are validated together.
3. Supply explicit artifact names and observation rules for the study. Mock mode must still work without keys; scripted output is fixture evidence.
4. Add independent correctness and information-flow tests before interpreting behavioral results.

Start a mock social run from the UI or with:

```bash
curl -s http://127.0.0.1:8765/runs \
  -H 'Content-Type: application/json' \
  -d '{"experiment":"naming_game","preset":8,"provider":"mock","seed":7}'
```

## Engine routes

- `GET /health` — process health
- `GET /status` — mock mode, default provider, and whether each provider is ready
- `GET /harness` — topologies, incentives, experiments, and scale limits
- `GET /experiments` — starter experiments, the capstone, and 3–100 agent presets
- `GET /experiments/{id}` — one experiment, its defaults, and presets
- `POST /complete` — one chat completion through `mock`, `openai`, or `mistral`
- `POST /runs/estimate` — resolve a config and return the cost estimate without starting
- `POST /runs` — start a harness run or a starter experiment
- `GET /runs` — list recent runs
- `GET /runs/{id}` — run status, budget, metrics, and notes
- `POST /runs/{id}/stop` — request a stop
- `POST /runs/{id}/notes` — save a short “what we saw” note
- `GET /runs/{id}/events` — event log
- `GET /runs/{id}/runtime` — measured turn stages, outcomes, queue time, execution time, and peak active turns
- `GET /runs/{id}/effects?unresolved=true` — recorded provider and action operations awaiting a conclusive receipt
- `GET /runs/{id}/trace` — communications, handoffs, interactions, tool calls, file writes, and `agent_turn` lifecycle rows
- `GET /runs/{id}/analysis` — stored analysis or a local trace summary for a terminal run; never calls a provider
- `POST /runs/{id}/analyze` — re-run analysis for a finished run; teamwork analysis always runs locally
- `GET /runs/{id}/replay` — full replay payload from SQLite, including trace, analysis, and teamwork observation
- `GET /runs/{id}/teamwork` — swarm observation, including deck, blog, meetings, private work, shared context, subgoals, and dispositions
- `GET /runs/{id}/capstone` — alias of the teamwork observation

Other experiment ids: `majority`, `public_goods`, `competing_incentives`, `capstone_roundup`. Useful extras: `committed_fraction` on majority, `incentive` of `shared` or `individual` on public goods, `topology` of `ring` (neighbor-only) or `fully_connected` (global) on competing incentives, and `prompt_condition` of `implicit` or `explicit` on the capstone.

Run logs are stored in `SWARM_DB_PATH` (default `engine/data/runs.sqlite`). Teamwork files are stored in `SWARM_WORKSPACE_PATH` (default `engine/data/workspaces`).

## Tests

```bash
engine/.venv/bin/pytest engine/tests
```

## Layout

- `engine/` — FastAPI app, provider adapters, swarm harness, and teamwork runner
- `src/` — Next.js lab UI
- `.env.example` — key names and local defaults
