# Agent Swarm Study Lab

A lab for studying how agent swarms communicate, respond to different goals, and produce emergent behavior as the population grows from 3 to 100. Configure a run, watch messages and metrics, replay it, and compare conditions.

This repository holds a custom Python FastAPI engine, mock / OpenAI / Mistral providers, an instrumented swarm harness, four starter experiments, and a Next.js exploration UI.

The core runtime is a custom harness. CAMEL, CrewAI, LangGraph, the OpenAI Agents SDK, the Claude Agent SDK, and Mistral subagents are not used as the engine.

## What you can do

- Configure an experiment: study, population, model, topology, incentive, seed, and rounds
- See estimated cost before a live run starts
- Watch a live run: agent grid, message stream, communication graph, and metric charts
- Replay a finished run and scrub rounds
- Compare two runs side by side
- Save a short “what we saw” note with a run
- Run everything in mock mode with no API keys

The harness can:

- Create 3 to 100 agents with identity, role, private goal, private memory, and incentive
- Route talk over random pairs, ring, small-world, fully connected, or a broadcast board
- Score individual, shared, or competing incentives
- Cap message length, truncate history, limit concurrency, and enforce token/cost budgets
- Log prompts, replies, senders, recipients, tokens, latency, and cost to SQLite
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

Open [http://127.0.0.1:4317](http://127.0.0.1:4317). The lab UI talks to the engine through the Next.js rewrite of `/engine/*` (engine default `http://127.0.0.1:8765`).

Useful engine routes:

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
- `GET /runs/{id}/replay` — full replay payload from SQLite

Example mock naming-game run:

```bash
curl -s http://127.0.0.1:8765/runs \
  -H 'Content-Type: application/json' \
  -d '{"experiment":"naming_game","preset":8,"provider":"mock","seed":7}'
```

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
