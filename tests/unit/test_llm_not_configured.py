"""No router0 key in production = LLM cleanly DISABLED, never fake answers.

Offline. With no provider configured (no key, no explicit stub) the app still
boots, `/health` is 200 and reports `llm_configured=false`, the LLM-backed
endpoints return 503 `llm_not_configured`, and the fail-open features degrade
without retries or canned output.
"""
import io

import pytest

_MSG = "LLM not configured: set AGENT_ROUTER0_API_KEY"
_CSV = "region,sales\nnorth,10\nsouth,20\n"


@pytest.fixture(autouse=True)
def _no_llm(monkeypatch):
    # Override tests/unit/conftest.py's explicit stub: production default.
    monkeypatch.setenv("AGENT_LLM_PROVIDER", "")
    monkeypatch.setenv("AGENT_ROUTER0_API_KEY", "")
    monkeypatch.setenv("AGENT_ANTHROPIC_API_KEY", "")
    import config.settings as m
    m._settings = None


@pytest.fixture
def uploaded(api_client, monkeypatch):
    # Don't fire the async notes thread from the upload in this test.
    monkeypatch.setattr("api.upload.trigger_describe_async", lambda _id: None)
    files = {"file": ("sales.csv", io.BytesIO(_CSV.encode()), "text/csv")}
    r = api_client.post("/upload", files=files)
    assert r.status_code == 200, r.text
    return r.json()["data"]["dataset_id"]


def test_health_reports_llm_not_configured(api_client):
    r = api_client.get("/health")
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["status"] == "ok"
    assert data["provider"] == "none"
    assert data["model"] == ""
    assert data["llm_configured"] is False
    assert data["llm_error"] == _MSG


def _assert_503(r):
    assert r.status_code == 503, r.text
    assert r.json()["detail"] == {"code": "llm_not_configured", "message": _MSG}


def test_ask_returns_503(api_client, uploaded):
    _assert_503(api_client.post("/ask", json={"question": "total sales?"}))


def test_clean_returns_503(api_client, uploaded):
    _assert_503(
        api_client.post(f"/datasets/{uploaded}/clean", json={"instruction": "drop nulls"})
    )


def test_describe_returns_503(api_client, uploaded):
    _assert_503(api_client.post(f"/datasets/{uploaded}/describe"))


def test_starters_degrade_to_empty(api_client, uploaded):
    r = api_client.get("/suggestions/starters")
    assert r.status_code == 200
    assert r.json()["data"]["questions"] == []


def test_upload_notes_fail_fast_without_retry(api_client, uploaded, monkeypatch):
    import graph.describe as describe
    from db.models import DatasetRow
    from db.session import create_db_session

    sleeps: list = []
    monkeypatch.setattr(describe.time, "sleep", sleeps.append)
    assert describe.generate_dataset_notes(uploaded) == ""
    assert sleeps == []  # not-configured is not transient: no backoff
    with create_db_session() as s:
        assert s.get(DatasetRow, uploaded).auto_notes_status == "failed"


def test_non_llm_endpoints_still_work(api_client, uploaded):
    assert api_client.get("/datasets").status_code == 200
    assert api_client.get("/stats/daily").status_code == 200
    assert api_client.get("/settings").status_code == 200
