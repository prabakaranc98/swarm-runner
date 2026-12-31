"""Explicit local Claude Code transport. Tool actions belong to the lab."""
import asyncio
import json
import os
import shutil
import tempfile
import time

from swarm_lab.providers.base import ProviderError
from swarm_lab.schemas import CompletionResult, ProviderStatus

HAIKU = "claude-haiku-4-5-20251001"


class ClaudeCLIProvider:
    name = "anthropic"
    default_model = HAIKU

    def available(self):
        return bool(shutil.which("claude"))

    def status(self):
        return ProviderStatus(name=self.name, available=self.available(), default_model=HAIKU,
                              reason=None if self.available() else "Claude Code CLI is missing")

    async def complete(self, messages, *, model=None, max_tokens=256):
        if model and model != HAIKU:
            raise ProviderError("Only pinned Haiku 4.5 is supported")
        executable = shutil.which("claude")
        if not executable:
            raise ProviderError("Claude Code CLI is missing")
        env = {k: os.environ[k] for k in ("PATH", "HOME", "USER", "LOGNAME", "TMPDIR", "LANG")
               if k in os.environ}
        env.update(CLAUDE_CODE_MAX_OUTPUT_TOKENS=str(max_tokens), CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1")
        started = time.monotonic()
        system = "\n".join(m.content for m in messages if m.role == "system")
        prompt = "\n".join(f"{m.role}: {m.content}" for m in messages if m.role != "system")
        with tempfile.TemporaryDirectory() as cwd:
            process = await asyncio.create_subprocess_exec(
                executable, "-p", "--model", HAIKU, "--tools", "", "--strict-mcp-config",
                "--disable-slash-commands", "--setting-sources", "", "--no-session-persistence",
                "--max-budget-usd", "0.05", "--output-format", "json", "--system-prompt",
                "The external runtime executes actions. Follow the requested response format exactly.\n"+system,
                cwd=cwd, env=env, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL)
            try:
                raw, _ = await asyncio.wait_for(process.communicate(prompt.encode()), 90)
            finally:
                if process.returncode is None:
                    process.kill()
                    await process.wait()
        return self.parse(raw, process.returncode, (time.monotonic()-started)*1000)

    def parse(self, raw, code, latency):
        try:
            data = json.loads(raw)
            if code or data.get("is_error") or data["subtype"] != "success":
                reason = str(data.get("result", "")).lower()
                if any(s in reason for s in ("credit", "quota", "usage limit", "rate limit")):
                    raise ProviderError("Claude reported a credit or usage limit")
                raise ProviderError("Claude CLI failed. Check login and usage limits")
            if set(data["modelUsage"]) != {HAIKU}:
                raise ProviderError("Unexpected Claude model usage")
            usage = data["usage"]
            inputs = usage["input_tokens"] + sum(usage.get(k, 0) for k in
                       ("cache_creation_input_tokens", "cache_read_input_tokens"))
            return CompletionResult(text=data["result"], provider=self.name, model=HAIKU,
                                    input_tokens=inputs, output_tokens=usage["output_tokens"],
                                    reported_cost_usd=data["total_cost_usd"], latency_ms=latency,
                                    finish_reason=data.get("stop_reason"))
        except (AttributeError, ValueError, TypeError, KeyError):
            raise ProviderError("Invalid Claude CLI response") from None
