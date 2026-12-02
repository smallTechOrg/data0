"""Offline provider tests — zero env, no network, no API key.

Covers provider resolution (router0 auto-detect, explicit selection, the
not-configured state — never a silent stub), the `LLMClient.provider` public
attribute, every stub node-tag branch from `spec/agent.md` -> "## Stub provider
node-tag branching", and the router0 HTTP provider (usage parsing + retry) with
a faked `httpx.post`.
"""
import json

import pytest


def _reset_settings_env(monkeypatch, tmp_path, **keys):
    """Clear all provider env vars, then apply the given overrides; reset singleton."""
    monkeypatch.setenv("AGENT_DATABASE_URL", f"sqlite:///{tmp_path}/t.db")
    for var in (
        "AGENT_ANTHROPIC_API_KEY",
        "AGENT_ROUTER0_API_KEY",
        "AGENT_LLM_PROVIDER",
        "AGENT_LLM_MODEL",
    ):
        monkeypatch.setenv(var, "")
    monkeypatch.delenv("AGENT_ROUTER0_BASE_URL", raising=False)
    for var, value in keys.items():
        monkeypatch.setenv(var, value)
    import config.settings as m
    m._settings = None


# ---------------------------------------------------------------------------
# Provider resolution
# ---------------------------------------------------------------------------

def test_no_key_is_not_configured_not_stub(monkeypatch, tmp_path):
    """No key -> LLM disabled. The stub is NEVER chosen implicitly."""
    _reset_settings_env(monkeypatch, tmp_path)
    from llm.client import (
        LLMClient, LLMNotConfiguredError, llm_configured, resolve_provider_name,
    )
    assert resolve_provider_name() == "none"
    assert llm_configured() is False
    with pytest.raises(LLMNotConfiguredError, match="AGENT_ROUTER0_API_KEY"):
        LLMClient()


def test_router0_key_autodetects_router0(monkeypatch, tmp_path):
    _reset_settings_env(monkeypatch, tmp_path, AGENT_ROUTER0_API_KEY="r0-fake")
    from llm.client import LLMClient, resolve_provider_name
    assert resolve_provider_name() == "router0"
    client = LLMClient()
    assert client.provider == "router0"
    assert client.model == "claude-haiku-5-5"  # provider default


def test_router0_uses_configured_model_and_base_url(monkeypatch, tmp_path):
    _reset_settings_env(
        monkeypatch, tmp_path,
        AGENT_ROUTER0_API_KEY="r0-fake",
        AGENT_LLM_MODEL="claude-sonnet-5-5",
        AGENT_ROUTER0_BASE_URL="https://example.test/v1/",
    )
    from llm.client import LLMClient
    client = LLMClient()
    assert client.model == "claude-sonnet-5-5"
    assert client._provider._endpoint == "https://example.test/v1/chat/completions"


def test_router0_default_base_url(monkeypatch, tmp_path):
    _reset_settings_env(monkeypatch, tmp_path, AGENT_ROUTER0_API_KEY="r0-fake")
    from llm.client import LLMClient
    assert (
        LLMClient()._provider._endpoint
        == "https://api.router0.smalltech.in/v1/chat/completions"
    )


def test_anthropic_key_autodetects_anthropic(monkeypatch, tmp_path):
    _reset_settings_env(monkeypatch, tmp_path, AGENT_ANTHROPIC_API_KEY="sk-ant-fake")
    from llm.client import resolve_provider_name
    assert resolve_provider_name() == "anthropic"


def test_autodetect_priority_router0_over_anthropic(monkeypatch, tmp_path):
    _reset_settings_env(
        monkeypatch, tmp_path,
        AGENT_ANTHROPIC_API_KEY="sk-ant-fake",
        AGENT_ROUTER0_API_KEY="r0-fake",
    )
    from llm.client import resolve_provider_name
    assert resolve_provider_name() == "router0"


def test_explicit_router0_without_key_is_not_configured(monkeypatch, tmp_path):
    _reset_settings_env(monkeypatch, tmp_path, AGENT_LLM_PROVIDER="router0")
    from llm.client import llm_configured
    assert llm_configured() is False


def test_explicit_stub_always_wins(monkeypatch, tmp_path):
    # Key present, but explicit stub overrides auto-detect.
    _reset_settings_env(
        monkeypatch, tmp_path,
        AGENT_ROUTER0_API_KEY="r0-fake",
        AGENT_LLM_PROVIDER="stub",
    )
    from llm.client import _make_provider
    name, provider = _make_provider()
    assert name == "stub"
    assert provider.__class__.__name__ == "StubProvider"


def test_unknown_provider_raises(monkeypatch, tmp_path):
    _reset_settings_env(monkeypatch, tmp_path, AGENT_LLM_PROVIDER="bogus")
    from llm.client import _make_provider, llm_configured
    with pytest.raises(RuntimeError, match="Unknown LLM provider"):
        _make_provider()
    assert llm_configured() is False


# ---------------------------------------------------------------------------
# LLMClient.provider public attribute
# ---------------------------------------------------------------------------

def test_client_exposes_resolved_provider_name(monkeypatch, tmp_path):
    _reset_settings_env(monkeypatch, tmp_path, AGENT_LLM_PROVIDER="stub")
    from llm.client import LLMClient
    assert LLMClient().provider == "stub"


def test_client_call_model_routes_through_stub(monkeypatch, tmp_path):
    _reset_settings_env(monkeypatch, tmp_path, AGENT_LLM_PROVIDER="stub")
    from llm.client import LLMClient
    client = LLMClient()
    out = client.call_model("<node:clarify> Is this clear?")
    assert out == "proceed"


# ---------------------------------------------------------------------------
# Stub node-tag branches
# ---------------------------------------------------------------------------

@pytest.fixture
def stub():
    from llm.providers.stub import StubProvider
    return StubProvider()


def test_stub_constructor_tolerates_kwargs():
    from llm.providers.stub import StubProvider
    # Factory may pass api_key/model — must not error.
    StubProvider(api_key="anything", model="some-model")


def test_stub_finalize_returns_nonempty_summary(stub):
    out = stub.call_model("Synthesise the findings. <node:finalize>")
    assert isinstance(out, str)
    assert out.strip() != ""


def test_stub_plan_first_call_returns_describe_action(stub):
    # No Result:/Error: markers yet -> first call.
    prompt = "<node:plan>\nQuestion: what is the average price?\n"
    out = stub.call_model(prompt)
    assert out == "df.describe().to_string()"


def test_stub_plan_later_call_returns_final_answer(stub):
    # A Result: marker means at least one action ran -> wrap up.
    prompt = (
        "<node:plan>\nQuestion: what is the average price?\n"
        "Action: df.describe().to_string()\n"
        "Result: count 100 mean 42.0 ...\n"
    )
    out = stub.call_model(prompt)
    assert out.lower().startswith("final answer:")


def test_stub_plan_later_call_on_error_marker(stub):
    prompt = (
        "<node:plan>\nQuestion: what is the average price?\n"
        "Action: df.bogus()\n"
        "Error: AttributeError: no attribute bogus\n"
    )
    out = stub.call_model(prompt)
    assert out.lower().startswith("final answer:")


def test_stub_plan_first_and_later_differ_so_loop_terminates(stub):
    first = stub.call_model("<node:plan>\nQuestion: q\n")
    later = stub.call_model(
        "<node:plan>\nQuestion: q\nResult: something computed\n"
    )
    assert first != later


def test_stub_clarify_returns_proceed(stub):
    out = stub.call_model("<node:clarify> Should we ask for more detail?")
    assert out == "proceed"


def test_stub_suggest_returns_empty_array(stub):
    out = stub.call_model("<node:suggest> propose follow-ups")
    assert json.loads(out) == []


def test_stub_no_tag_returns_safe_default(stub):
    out = stub.call_model("just some prose with no node tag at all")
    assert out == "FINAL ANSWER: [stub] Unable to process"


def test_stub_branches_only_on_tag_not_prose(stub):
    # Prose mentions 'select' and 'plan' but the only injected tag is finalize.
    prose_prompt = (
        "Please select and plan and clarify the dataset. <node:finalize>"
    )
    finalize_only = stub.call_model("<node:finalize>")
    # The prose words must NOT change the branch — output equals the pure
    # finalize output (not the select JSON array, plan action, or 'proceed').
    assert stub.call_model(prose_prompt) == finalize_only
    assert finalize_only != "proceed"
    assert finalize_only != "df.describe().to_string()"


# ---------------------------------------------------------------------------
# Real token metering — complete() / LLMResponse
# ---------------------------------------------------------------------------

def test_stub_complete_returns_text_and_positive_usage(stub):
    # The stub has no real provider, so it reports a chars/4 estimate (>0), and
    # its text equals call_model's output for the same prompt.
    prompt = "<node:plan>\nQuestion: what is the average price?\n"
    system = "You are a data analyst."
    resp = stub.complete(prompt, system=system)
    assert resp.text == stub.call_model(prompt, system=system)
    assert resp.tokens_input > 0
    assert resp.tokens_output > 0
    # Input estimate accounts for both the prompt and the system instruction.
    assert resp.tokens_input >= max(1, len(prompt) // 4)


def test_client_complete_returns_llmresponse_in_stub_mode(monkeypatch, tmp_path):
    _reset_settings_env(monkeypatch, tmp_path, AGENT_LLM_PROVIDER="stub")
    from llm.client import LLMClient
    from llm.providers.base import LLMResponse
    resp = LLMClient().complete("<node:clarify> clear?")
    assert isinstance(resp, LLMResponse)
    assert resp.text == "proceed"
    assert resp.tokens_input > 0 and resp.tokens_output > 0


def test_client_complete_passes_provider_usage_through_unchanged(monkeypatch, tmp_path):
    """A provider's REAL token counts must propagate verbatim — not be re-estimated."""
    _reset_settings_env(monkeypatch, tmp_path, AGENT_LLM_PROVIDER="stub")
    from llm.client import LLMClient
    from llm.providers.base import LLMResponse

    class _FakeProvider:
        def complete(self, prompt, *, system=None):
            return LLMResponse("real answer", 1234, 56)

        def call_model(self, prompt, *, system=None):
            return self.complete(prompt, system=system).text

    client = LLMClient()
    client._provider = _FakeProvider()  # swap in a provider with known real usage
    resp = client.complete("anything")
    assert (resp.text, resp.tokens_input, resp.tokens_output) == ("real answer", 1234, 56)


# ---------------------------------------------------------------------------
# router0 provider — offline (faked httpx.post, monkeypatched time.sleep)
# ---------------------------------------------------------------------------

import httpx  # noqa: E402


def _ok_body(text="the answer", usage=None):
    body = {"choices": [{"message": {"role": "assistant", "content": text}}]}
    if usage is not None:
        body["usage"] = usage
    return body


@pytest.fixture
def router0(monkeypatch):
    """Returns (provider, calls, sleeps, script) — append httpx.Response objects to script."""
    from llm.providers.router0 import Router0Provider

    calls: list = []
    sleeps: list = []
    script: list = []

    def _fake_post(url, *, json, headers, timeout):
        calls.append({"url": url, "json": json, "headers": headers})
        return script.pop(0)

    monkeypatch.setattr("llm.providers.router0.httpx.post", _fake_post)
    monkeypatch.setattr("llm.providers.router0.time.sleep", sleeps.append)
    provider = Router0Provider(api_key="r0-fake", model="claude-haiku-5-5")
    return provider, calls, sleeps, script


def test_router0_sends_openai_compatible_request(router0):
    provider, calls, _, script = router0
    script.append(httpx.Response(200, json=_ok_body("hi")))
    assert provider.call_model("question", system="be brief") == "hi"
    call = calls[0]
    assert call["url"] == "https://api.router0.smalltech.in/v1/chat/completions"
    assert call["headers"]["Authorization"] == "Bearer r0-fake"
    assert call["json"]["model"] == "claude-haiku-5-5"
    assert call["json"]["messages"] == [
        {"role": "system", "content": "be brief"},
        {"role": "user", "content": "question"},
    ]


def test_router0_parses_usage(router0):
    provider, _, _, script = router0
    script.append(httpx.Response(200, json=_ok_body(usage={
        "prompt_tokens": 1200, "completion_tokens": 34,
    })))
    resp = provider.complete("q")
    assert (resp.tokens_input, resp.tokens_output, resp.tokens_cached) == (1200, 34, 0)


def test_router0_no_usage_reads_zero(router0):
    provider, _, _, script = router0
    script.append(httpx.Response(200, json=_ok_body()))
    resp = provider.complete("q")
    assert (resp.tokens_input, resp.tokens_output, resp.tokens_cached) == (0, 0, 0)


def test_router0_retries_429_honoring_retry_after(router0):
    provider, calls, sleeps, script = router0
    script.extend([
        httpx.Response(429, headers={"retry-after": "3"}, json={"error": "slow down"}),
        httpx.Response(503, json={"error": "busy"}),
        httpx.Response(200, json=_ok_body("recovered")),
    ])
    assert provider.call_model("q") == "recovered"
    assert len(calls) == 3
    assert sleeps == [3.0, 8.0]  # server hint, then the 2nd fallback delay


def test_router0_non_retryable_error_raises_immediately(router0):
    provider, calls, sleeps, script = router0
    script.append(httpx.Response(401, json={"error": "bad token"}))
    with pytest.raises(RuntimeError, match="HTTP 401") as excinfo:
        provider.complete("q")
    assert "r0-fake" not in str(excinfo.value)  # never leak the token
    assert len(calls) == 1 and sleeps == []


def test_router0_retries_exhausted_raises(router0):
    provider, calls, sleeps, script = router0
    script.extend(httpx.Response(429, json={}) for _ in range(4))
    with pytest.raises(RuntimeError, match="HTTP 429"):
        provider.complete("q")
    assert len(calls) == 4
    assert sleeps == [2.0, 8.0, 20.0]
