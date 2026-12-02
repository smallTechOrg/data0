import pytest


@pytest.fixture(autouse=True)
def _offline_stub_provider(monkeypatch):
    """The unit suite is the offline stub suite: select the stub EXPLICITLY.

    The stub is never auto-selected (no key = LLM disabled), so the unit suite
    opts in here. Real keys from a developer's `.env` are blanked (an env var
    beats the dotenv file) so no unit test can reach the network. Tests that
    exercise resolution / the not-configured path override these per test.
    """
    monkeypatch.setenv("AGENT_LLM_PROVIDER", "stub")
    monkeypatch.setenv("AGENT_ROUTER0_API_KEY", "")
    monkeypatch.setenv("AGENT_ANTHROPIC_API_KEY", "")
