"""Offline stub provider.

Engages ONLY when `AGENT_LLM_PROVIDER=stub` is set explicitly (tests and
offline local dev) — zero API keys, zero network I/O. It is never auto-selected,
so a production deploy without a key is disabled, not faked. It branches **only** on the injected node
tag found in the prompt text (`<node:plan>`, `<node:finalize>`, ...), never on
prose keywords. The tag table is the contract in
`spec/agent.md` -> "## Stub provider node-tag branching".
"""
from __future__ import annotations

import re

from llm.providers.base import LLMResponse

# Canned synthesis returned for <node:finalize> and as the wrap-up FINAL ANSWER
# for later <node:plan> calls. Kept plain so the app renders something sensible.
_FINALIZE_SUMMARY = (
    "[stub] Based on the available data, here is a best-effort summary. "
    "Set AGENT_ROUTER0_API_KEY in .env for a real analysis."
)

# 1st-call action for <node:plan>: a bare pandas expression execute_action runs.
_PLAN_FIRST_ACTION = "df.describe().to_string()"

# Safe default when no recognised tag (or an unparseable plan tag) is present.
_PLAN_FALLBACK = "FINAL ANSWER: [stub] Unable to process"


class StubProvider:
    """Node-tag-branching offline provider. Takes no API key."""

    def __init__(self, **kwargs) -> None:  # tolerant: factory may pass model/api_key
        # Intentionally ignores api_key/model — the stub needs neither.
        pass

    def complete(self, prompt: str, *, system: str | None = None) -> LLMResponse:
        """Offline reply + a chars/4 token estimate (no real provider to meter)."""
        text = self.call_model(prompt, system=system)
        tokens_input = max(1, len(prompt or "") // 4)
        if system:
            tokens_input += max(1, len(system) // 4)
        tokens_output = max(1, len(text or "") // 4)
        return LLMResponse(text, tokens_input, tokens_output)

    def call_model(self, prompt: str, *, system: str | None = None) -> str:
        text = prompt or ""

        if "<node:finalize>" in text:
            return _FINALIZE_SUMMARY

        if "<node:plan>" in text:
            return self._plan(text)

        if "<node:clarify>" in text:
            return "proceed"

        if "<node:suggest>" in text:
            return "[]"

        # No recognised tag -> safe default.
        return _PLAN_FALLBACK

    # --- per-tag handlers ----------------------------------------------------

    def _plan(self, text: str) -> str:
        """1st call -> describe action; later call -> FINAL ANSWER.

        "Later" is inferred from the action-history transcript: every executed
        step leaves a `Result:` or `Error:` marker in the prompt. One or more
        markers means we have already run at least one action, so we wrap up.
        Successive calls differ (action then answer) so the loop terminates.
        """
        markers = self._count_markers(text)
        if markers >= 1:
            return (
                "FINAL ANSWER: [stub] Here is a best-effort summary based on the "
                "computed result above. Set AGENT_ROUTER0_API_KEY in .env for a "
                "real analysis."
            )
        return _PLAN_FIRST_ACTION

    @staticmethod
    def _count_markers(text: str) -> int:
        """Count `Result:` / `Error:` markers in the action-history transcript.

        Each executed step in the assembled prompt is rendered with a
        `Result:` or `Error:` label, so the marker count is the number of
        actions already run this turn.
        """
        return len(re.findall(r'\b(?:Result|Error)\s*:', text))
