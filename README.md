# Agent Swarm Study Lab

A lab for studying how agent swarms communicate, respond to different goals, and produce emergent behavior as the population grows from 3 to 100. Configure a run, watch messages and metrics, replay it, and compare conditions.

This repository holds a custom Python FastAPI engine, mock / OpenAI / Mistral providers, an instrumented swarm harness, four starter experiments, and a Next.js exploration UI.

The core runtime is a custom harness. CAMEL, CrewAI, LangGraph, the OpenAI Agents SDK, the Claude Agent SDK, and Mistral subagents are not used as the engine.

Keep API keys on your machine. Copy `.env.example` to `.env` and fill keys there. Do not commit `.env`. Mock mode runs the UI and all four experiments with no keys.

## What you can do

- Configure an experiment: study, population, model, topology, incentive, seed, and rounds
- See estimated cost before a live run starts
- Watch a live run: agent grid, message stream, communication graph, and metric charts
- Replay a finished run and scrub rounds
- Read the run trace of communications, handoffs, and interactions
- Read an analysis of how the agents did, on the run page
- Compare two runs side by side
- Save a short “what we saw” note with a run
- Run everything in mock mode with no API keys

The harness can:

- Create 3 to 100 agents with identity, role, private goal, private memory, and incentive
- Route talk over random pairs, ring, small-world, fully connected, or a broadcast board
- Score individual, shared, or competing incentives
- Cap message length, truncate history, limit concurrency, and enforce token/cost budgets
- Log prompts, replies, senders, recipients, tokens, latency, and cost to SQLite
- Store a run trace of communications, handoffs, and interactions
- Analyze a finished run with the configured LLM when a key is present, or with a deterministic mock analysis when no key is present
- Replay a finished or stopped run from that event log

The starter experiments are:

1. **Naming game** — agents invent names for an unmarked object; a shared convention can emerge.
2. **Majority / consensus** — binary opinions spread; an optional committed minority can tip the swarm.
3. **Public goods / information sharing** — the same search task under individual reward or shared reward; watch sharing versus free-riding.
4. **Competing incentives** — two camps paid only for their own agreed outcome; compare neighbor-only talk with global talk.

Scale presets are 3, 8, 20, 50, and 100 agents. Presets of 50 and 100 default to short messages, truncated history, cheap models (`gpt-6-luna`, `mistral-small-latest`), and a hard token/USD budget.

## Requirements

- Python 3.11 or newer
- Node.js 20 or newer

## Run locally

Clone the repository, check out this branch, then set up the engine and UI:

```bash
git clone <repository-url>
cd <repository>
git checkout cursor/swarm-trace-analysis-a896

cp .env.example .env

python3 -m venv engine/.venv
engine/.venv/bin/pip install -e "./engine[dev]"

npm install
```

Leave the key fields in `.env` blank to stay in mock mode.

Start the API on port 8765 (from the repo root):

```bash
engine/.venv/bin/uvicorn swarm_lab.main:app --app-dir engine --host 127.0.0.1 --port 8765 --reload
```

Start the UI on port 4317 in a second terminal:

```bash
npm run dev
```

Open [http://127.0.0.1:4317](http://127.0.0.1:4317). The lab UI talks to the engine through the Next.js rewrite of `/engine/*` (engine default `http://127.0.0.1:8765`).

A typical mock session: pick an experiment and population, start the run, watch the live board, scrub the replay slider, open the finished run page to read the trace and analysis, save a “what we saw” note, start a second condition, then compare the two runs.

To open the analysis: start or pick a run, wait until it finishes, then stay on `/runs/<id>`. The Analysis card sits under the trace. Mock mode fills that card with a deterministic write-up. With `OPENAI_API_KEY` or `MISTRAL_API_KEY` in `.env`, the engine asks that provider to analyze the same trace.

## Add keys

Mock mode works with an empty `.env`. To call live models, put keys in `.env` on your machine (never commit that file):

```bash
OPENAI_API_KEY=...
MISTRAL_API_KEY=...
```

Restart the engine after editing `.env`. The home page then offers OpenAI and Mistral when the matching key is present. Default cheap models are `gpt-6-luna` and `mistral-small-latest`; override them with `OPENAI_MODEL` and `MISTRAL_MODEL` if needed.

If a live provider is selected without its key, the UI marks it unavailable and the engine refuses the run.

## Add an experiment

The UI catalog is loaded from the engine, so a new study needs engine wiring plus a label in the UI.

1. Add the id to `ExperimentName` in `engine/swarm_lab/harness/types.py`.
2. Add defaults, a catalog entry, and the id in `EXPERIMENT_IDS` in `engine/swarm_lab/experiments/catalog.py`.
3. Implement agents, prompts, mock replies, scoring, and metrics in `engine/swarm_lab/experiments/runtime.py`. Mock replies are required so the study still runs with no keys.
4. Add extra request validation in `engine/swarm_lab/experiments/resolve.py` if the study needs it.
5. Add the id to `ExperimentId` in `src/lib/lab-types.ts` and a display name in `src/lib/lab-format.ts`. Add any experiment-only form fields in `src/components/lab/config-form.tsx`.
6. Cover the new id in `engine/tests/test_experiments.py`, then restart the engine.

Start a mock run from the UI or with:

```bash
curl -s http://127.0.0.1:8765/runs \
  -H 'Content-Type: application/json' \
  -d '{"experiment":"naming_game","preset":8,"provider":"mock","seed":7}'
```

## Engine routes

- `GET /health` — process health
- `GET /status` — mock mode, default provider, and whether each provider is ready
- `GET /harness` — topologies, incentives, experiments, and scale limits
- `GET /experiments` — starter experiments and 3–100 agent presets
- `GET /experiments/{id}` — one experiment, its defaults, and presets
- `POST /complete` — one chat completion through `mock`, `openai`, or `mistral`
- `POST /runs/estimate` — resolve a config and return the cost estimate without starting
- `POST /runs` — start a harness run or a starter experiment
- `GET /runs` — list recent runs
- `GET /runs/{id}` — run status, budget, metrics, and notes
- `POST /runs/{id}/stop` — request a stop
- `POST /runs/{id}/notes` — save a short “what we saw” note
- `GET /runs/{id}/events` — event log
- `GET /runs/{id}/trace` — communications, handoffs, and interactions
- `GET /runs/{id}/analysis` — stored analysis, generated on demand if the run has finished
- `POST /runs/{id}/analyze` — re-run analysis for a finished run
- `GET /runs/{id}/replay` — full replay payload from SQLite, including trace and analysis

Other experiment ids: `majority`, `public_goods`, `competing_incentives`. Useful extras: `committed_fraction` on majority, `incentive` of `shared` or `individual` on public goods, and `topology` of `ring` (neighbor-only) or `fully_connected` (global) on competing incentives.

Run logs are stored in `SWARM_DB_PATH` (default `engine/data/runs.sqlite`).

## Tests

```bash
engine/.venv/bin/pytest engine/tests
```

## Layout

- `engine/` — FastAPI app, provider adapters, and swarm harness
- `src/` — Next.js lab UI
- `.env.example` — key names and local defaults
