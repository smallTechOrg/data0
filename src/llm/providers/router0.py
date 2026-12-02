"""router0 provider — the production LLM path.

router0 is smallTech's OpenAI-compatible gateway: `POST {base_url}/chat/completions`
with a Bearer token. Selected when `AGENT_ROUTER0_API_KEY` is set (auto-detect) or
`AGENT_LLM_PROVIDER=router0` is explicit. Plain httpx — no vendor SDK.

Token usage comes from the OpenAI-style `usage` block: `prompt_tokens` (input),
`completion_tokens` (output) and, when the gateway reports it,
`prompt_tokens_details.cached_tokens` (C39 — the subset of input served from the
prompt cache; absent -> 0).
"""
from __future__ import annotations

import time

import httpx

from llm.providers.base import LLMResponse
from observability.events import get_logger

logger = get_logger("llm.router0")

DEFAULT_BASE_URL = "https://api.router0.smalltech.in/v1"

_TIMEOUT_S = 180.0
# Non-streaming request: keep the output cap generous but bounded.
_MAX_TOKENS = 16_000
# Retry only on rate limits / transient gateway errors; zero added latency otherwise.
_RETRY_STATUSES = {429, 500, 502, 503, 504}
_FALLBACK_DELAYS_S = (2.0, 8.0, 20.0)
_MAX_RETRY_AFTER_S = 30.0


def _retry_after_s(response: httpx.Response) -> float | None:
    raw = response.headers.get("retry-after")
    if not raw:
        return None
    try:
        return max(0.0, float(raw))
    except ValueError:
        return None


class Router0Provider:
    DEFAULT_MODEL = "claude-haiku-5-5"

    def __init__(self, api_key: str, model: str, base_url: str = "") -> None:
        self._api_key = api_key
        self._model = model or self.DEFAULT_MODEL
        self._endpoint = (base_url or DEFAULT_BASE_URL).rstrip("/") + "/chat/completions"

    def _post(self, payload: dict) -> httpx.Response:
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        for attempt in range(len(_FALLBACK_DELAYS_S) + 1):
            response = httpx.post(
                self._endpoint, json=payload, headers=headers, timeout=_TIMEOUT_S
            )
            if response.status_code not in _RETRY_STATUSES or attempt >= len(_FALLBACK_DELAYS_S):
                return response
            delay_s = _retry_after_s(response)
            if delay_s is None or delay_s > _MAX_RETRY_AFTER_S:
                delay_s = _FALLBACK_DELAYS_S[attempt]
            logger.warning(
                "router0_retry",
                status=response.status_code,
                attempt=attempt + 1,
                delay_s=round(delay_s, 2),
            )
            time.sleep(delay_s)
        raise RuntimeError("unreachable: retry loop exited without return")

    def complete(self, prompt: str, *, system: str | None = None) -> LLMResponse:
        messages: list[dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        payload = {"model": self._model, "messages": messages, "max_tokens": _MAX_TOKENS}

        response = self._post(payload)
        if response.status_code >= 400:
            # Never include request headers (the Bearer token) in the error.
            raise RuntimeError(
                f"router0 request failed: HTTP {response.status_code}: "
                f"{response.text[:500]}"
            )
        data = response.json()
        text = (data["choices"][0]["message"].get("content") or "")
        usage = data.get("usage") or {}
        tokens_input = int(usage.get("prompt_tokens", 0) or 0)
        tokens_output = int(usage.get("completion_tokens", 0) or 0)
        details = usage.get("prompt_tokens_details") or {}
        tokens_cached = int(details.get("cached_tokens", 0) or 0)
        return LLMResponse(text, tokens_input, tokens_output, tokens_cached)

    def call_model(self, prompt: str, *, system: str | None = None) -> str:
        return self.complete(prompt, system=system).text
