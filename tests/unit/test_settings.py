"""Settings + provider auto-detection — no LLM key required."""


def _env(monkeypatch, tmp_path, **keys):
    monkeypatch.setenv("AGENT_DATABASE_URL", f"sqlite:///{tmp_path}/t.db")
    for var in ("AGENT_ANTHROPIC_API_KEY", "AGENT_ROUTER0_API_KEY", "AGENT_LLM_PROVIDER"):
        monkeypatch.setenv(var, "")
    for var, value in keys.items():
        monkeypatch.setenv(var, value)
    import config.settings as m
    m._settings = None
    return m.get_settings()


def test_reads_anthropic_key(monkeypatch, tmp_path):
    s = _env(monkeypatch, tmp_path, AGENT_ANTHROPIC_API_KEY="sk-ant-fake")
    assert s.anthropic_api_key == "sk-ant-fake"
    assert s.router0_api_key == ""


def test_reads_router0_key(monkeypatch, tmp_path):
    s = _env(monkeypatch, tmp_path, AGENT_ROUTER0_API_KEY="r0-fake")
    assert s.router0_api_key == "r0-fake"


def test_router0_base_url_default_and_override(monkeypatch, tmp_path):
    monkeypatch.delenv("AGENT_ROUTER0_BASE_URL", raising=False)
    s = _env(monkeypatch, tmp_path)
    assert s.router0_base_url == "https://api.router0.smalltech.in/v1"
    s = _env(monkeypatch, tmp_path, AGENT_ROUTER0_BASE_URL="https://example.test/v1")
    assert s.router0_base_url == "https://example.test/v1"


def test_no_key_means_llm_not_configured(monkeypatch, tmp_path):
    """No key set -> LLM disabled, never a silent stub."""
    _env(monkeypatch, tmp_path)
    from llm.client import resolve_provider_name
    assert resolve_provider_name() == "none"


def test_explicit_provider_wins(monkeypatch, tmp_path):
    s = _env(
        monkeypatch, tmp_path,
        AGENT_ROUTER0_API_KEY="r0-fake",
        AGENT_LLM_PROVIDER="stub",
    )
    assert s.llm_provider == "stub"


def test_new_settings_defaults(monkeypatch, tmp_path):
    """router0_api_key and max_iterations have correct defaults."""
    monkeypatch.delenv("AGENT_MAX_ITERATIONS", raising=False)
    s = _env(monkeypatch, tmp_path)
    assert s.router0_api_key == ""
    assert s.max_iterations == 12
    assert isinstance(s.max_iterations, int)


def test_max_iterations_override_coerces_to_int(monkeypatch, tmp_path):
    s = _env(monkeypatch, tmp_path, AGENT_MAX_ITERATIONS="9")
    assert s.max_iterations == 9
    assert isinstance(s.max_iterations, int)
