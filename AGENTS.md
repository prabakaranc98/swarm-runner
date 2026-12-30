<!-- BEGIN:nextjs-agent-rules -->

## This is NOT the Next.js you know

This version has breaking changes — APIs, conventions, and file structure may all differ from your training data. Read the relevant guide in `node_modules/next/dist/docs/` (resolved from this file's directory; in monorepos the `next` package may not be visible from the repo root) before writing any code. Heed deprecation notices.

This block is written and re-added by `next dev` — verify at `node_modules/next/dist/server/lib/generate-agent-files.js`. Removing it from a diff only re-creates the uncommitted change; committing it with your work keeps the tree clean.

<!-- END:nextjs-agent-rules -->

<!-- BEGIN:nextjs-agent-upgrade -->

## Next.js upgrade reminders

Upgrade reminders emitted by this project's installed Next.js CLI during `next dev` or `next build` are part of the `experimental.agentUpgrade` workflow. Follow these reminders' instructions while respecting user instructions declining upgrades.

<!-- END:nextjs-agent-upgrade -->

## Swarm design and code review

When asked to review the swarm runner for generality or hardcoding, use the read-only
`swarm_reviewer` role in [.codex/agents/swarm-reviewer.toml](.codex/agents/swarm-reviewer.toml).
If the client only supports generic subagents, give one reviewer the instructions in that file.
Include the scope or revision and ask for an unrelated counterexample. Keep reviews separate
from paid swarm runs. Record which findings were reproduced and which checks remain open.
