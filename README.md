# Agent Swarm Study Lab

A lab for studying how agent swarms communicate, respond to different goals, and produce emergent behavior as the population grows from 3 to 100. Configure a run, watch messages and metrics, replay it, and compare conditions.

This repository currently holds a custom Python FastAPI engine, mock / OpenAI / Mistral providers, and an instrumented swarm harness. The four starter experiments and the full exploration UI come next.

The core runtime is a custom harness. CAMEL, CrewAI, LangGraph, the OpenAI Agents SDK, the Claude Agent SDK, and Mistral subagents are not used as the engine.

## What you can do now

- Start the FastAPI engine and Next.js lab UI
- Confirm health and provider status
- Run mock completions with no API keys
- Start, stop, and replay a harness run
- Point the engine at OpenAI (`gpt-6-luna`) or Mistral (`mistral-small-latest`) once keys are in the environment

The harness can:

- Create 3 to 100 agents with identity, role, private goal, private memory, and incentive
- Route talk over random pairs, ring, small-world, fully connected, or a broadcast board
- Score individual, shared, or competing incentives
- Cap message length, truncate history, limit concurrency, and enforce token/cost budgets
- Log prompts, replies, senders, recipients, tokens, latency, and cost to SQLite
- Replay a finished or stopped run from that event log

A generic coordination task is enough to exercise the harness. Naming-game, majority, public-goods, and competing-incentive experiments land in the next slice.

## Requirements

- Python 3.11 or newer
- Node.js 20 or newer

## Setup

```bash
cp .env.example .env

python3 -m venv engine/.venv
engine/.venv/bin/pip install -e "./engine[dev]"

npm install
```

Mock mode works with an empty `.env`. To call live models, put keys in `.env` (never commit that file):

```bash
OPENAI_API_KEY=...
MISTRAL_API_KEY=...
```

## Run locally

Engine (from the repo root):

```bash
engine/.venv/bin/uvicorn swarm_lab.main:app --app-dir engine --host 127.0.0.1 --port 8765 --reload
```

UI (second terminal):

```bash
npm run dev
```

Open [http://127.0.0.1:4317](http://127.0.0.1:4317). The lab page reads engine status from `ENGINE_URL` (default `http://127.0.0.1:8765`).

Useful engine routes:

- `GET /health` — process health
- `GET /status` — mock mode, default provider, and whether each provider is ready
- `GET /harness` — topologies, incentives, and scale limits
- `POST /complete` — one chat completion through `mock`, `openai`, or `mistral`
- `POST /runs` — start a harness run
- `GET /runs` — list recent runs
- `GET /runs/{id}` — run status, budget, and metrics
- `POST /runs/{id}/stop` — request a stop
- `GET /runs/{id}/events` — event log
- `GET /runs/{id}/replay` — full replay payload from SQLite

Example mock completion:

```bash
curl -s http://127.0.0.1:8765/complete \
  -H 'Content-Type: application/json' \
  -d '{"provider":"mock","messages":[{"role":"user","content":"Name the object."}]}'
```

Example mock harness run:

```bash
curl -s http://127.0.0.1:8765/runs \
  -H 'Content-Type: application/json' \
  -d '{"n_agents":8,"topology":"ring","incentive":"shared","provider":"mock","seed":7,"rounds":4}'
```

Then poll `GET /runs/{id}` and open `GET /runs/{id}/replay`. Stop with `POST /runs/{id}/stop`.

Run logs are stored in `SWARM_DB_PATH` (default `engine/data/runs.sqlite`).

## Tests

```bash
engine/.venv/bin/pytest engine/tests
```

## Layout

- `engine/` — FastAPI app, provider adapters, and swarm harness
- `src/` — Next.js lab UI
- `.env.example` — key names and local defaults

## Later slices

- Experiments: naming game, majority/consensus, public-goods sharing, competing incentives
- Exploration UI: configure and run, live graph and metrics, replay and compare
