"""Direct Anthropic Messages API. No fallback to a different account or model."""
import time

import httpx

from swarm_lab.providers.base import ProviderError, UsageUnknown
from swarm_lab.schemas import CompletionResult, ProviderStatus

SONNET = "claude-sonnet-5-6"
SUPPORTED = {SONNET, "claude-haiku-4-5-20251001"}


class AnthropicProvider:
    name = "anthropic"
    default_model = SONNET

    def __init__(self, settings):
        self._key = (settings.anthropic_api_key or "").strip()

    def available(self):
        return bool(self._key)

    def status(self):
        return ProviderStatus(name=self.name, available=self.available(), default_model=SONNET,
                              reason=None if self.available() else "Set ANTHROPIC_API_KEY")

    async def complete(self, messages, *, model=None, max_tokens=256):
        model = model or SONNET
        if model not in SUPPORTED or not self.available():
            raise ProviderError("Check Anthropic key and supported model")
        body = dict(model=model, max_tokens=max_tokens,
                    messages=[m.model_dump() for m in messages if m.role != "system"])
        system = "\n\n".join(m.content for m in messages if m.role == "system")
        if system:
            body["system"] = system
        start = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=90, trust_env=False) as client:
                response = await client.post("https://api.anthropic.com/v1/messages", json=body,
                    headers={"x-api-key": self._key, "anthropic-version": "2023-06-01"})
        except httpx.TimeoutException:
            raise TimeoutError("Anthropic generation timeout") from None
        except httpx.ConnectError:
            raise ProviderError("Anthropic connection failed") from None
        except httpx.HTTPError:
            raise UsageUnknown("Anthropic transport failed") from None
        if response.status_code != 200:
            reason = "credit limit" if "credit" in response.text.lower() else "request failed"
            error = UsageUnknown if response.status_code >= 500 or response.status_code == 408 else ProviderError
            raise error(f"Anthropic HTTP {response.status_code} {reason}")
        try:
            data = response.json()
            if data["model"] != model:
                raise UsageUnknown("Unexpected Anthropic model")
            usage = data["usage"]
            if any(type(usage[k]) is not int or usage[k] < 0 for k in ("input_tokens", "output_tokens")):
                raise UsageUnknown("Invalid Anthropic usage")
            return CompletionResult(
                provider=self.name, model=model,
                text="".join(b["text"] for b in data["content"] if b["type"] == "text"),
                input_tokens=usage["input_tokens"], output_tokens=usage["output_tokens"],
                latency_ms=(time.monotonic()-start)*1000, finish_reason=data.get("stop_reason"))
        except (AttributeError, ValueError, TypeError, KeyError):
            raise UsageUnknown("Invalid Anthropic response") from None
