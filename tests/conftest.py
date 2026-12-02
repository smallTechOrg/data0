import pytest


@pytest.fixture(autouse=True)
def _reset_settings_singleton():
    import config.settings as m
    m._settings = None
    yield
    m._settings = None


@pytest.fixture(autouse=True)
def _reset_node_registries():
    """Clear the process-global node registries between every test.

    `src/graph/nodes.py` keeps module-level dicts (`_dataframes`, `_derived_created`,
    `_session_cache`) that persist across tests in the same process. Left uncleared
    they leak state between tests (e.g. a stale session cache making notes-upload
    stub tests fail intermittently). Clearing in both setup and teardown makes
    `uv run pytest tests/unit/` deterministic regardless of test order.
    """
    import graph.nodes as nodes_module

    for registry in (
        nodes_module._dataframes,
        nodes_module._derived_created,
        nodes_module._session_cache,
    ):
        registry.clear()
    yield
    for registry in (
        nodes_module._dataframes,
        nodes_module._derived_created,
        nodes_module._session_cache,
    ):
        registry.clear()


@pytest.fixture(autouse=True)
def _isolated_db(tmp_path, monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from db.models import Base
    import db.session as session_module

    engine = create_engine(f"sqlite:///{tmp_path}/test.db")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    monkeypatch.setattr(session_module, "_engine", engine)
    monkeypatch.setattr(session_module, "_SessionLocal", factory)
    monkeypatch.setattr(session_module, "init_db", lambda: None)
    yield engine
    engine.dispose()


@pytest.fixture
def _require_llm_key():
    """Skip unless a real LLM is configured — router0 (or Anthropic direct).

    The offline stub never counts: real-key suites skip cleanly without a key.
    """
    from llm.client import resolve_provider_name
    try:
        provider = resolve_provider_name()
    except RuntimeError:
        provider = "none"
    if provider not in ("router0", "anthropic"):
        pytest.skip(
            "No real LLM configured — set AGENT_ROUTER0_API_KEY in .env "
            "(or AGENT_ANTHROPIC_API_KEY)"
        )


@pytest.fixture
def api_client(_isolated_db):
    """FastAPI test client with isolated DB."""
    from fastapi.testclient import TestClient
    from api import app
    with TestClient(app) as client:
        yield client
