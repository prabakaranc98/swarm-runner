# Agent Swarm Study Lab

A lab for studying how agent swarms communicate, respond to different goals, and produce emergent behavior as the population grows from 3 to 100. Configure a run, watch messages and metrics, replay it, and compare conditions.

This repository currently holds the first runnable slice: a custom Python FastAPI engine, mock / OpenAI / Mistral providers, and a Next.js lab shell. The swarm harness, four starter experiments, and the full exploration UI come next.

The core runtime is a custom harness. CAMEL, CrewAI, LangGraph, the OpenAI Agents SDK, the Claude Agent SDK, and Mistral subagents are not used as the engine.

## What you can do now

- Start the FastAPI engine and Next.js lab UI
- Confirm health and provider status
- Run mock completions with no API keys
- Point the engine at OpenAI (`gpt-6-luna`) or Mistral (`mistral-small-latest`) once keys are in the environment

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
- `POST /complete` — one chat completion through `mock`, `openai`, or `mistral`

Example mock completion:

```bash
curl -s http://127.0.0.1:8765/complete \
  -H 'Content-Type: application/json' \
  -d '{"provider":"mock","messages":[{"role":"user","content":"Name the object."}]}'
```

## Tests

```bash
engine/.venv/bin/pytest engine/tests
```

## Layout

- `engine/` — FastAPI app and provider adapters
- `src/` — Next.js lab UI
- `.env.example` — key names and local defaults

## Later slices

- Swarm harness: agents, topologies, incentives, message bus, event log, metrics, budget caps, SQLite replay
- Experiments: naming game, majority/consensus, public-goods sharing, competing incentives
- Exploration UI: configure and run, live graph and metrics, replay and compare
