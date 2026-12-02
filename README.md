# Data Analysis Agent

Upload a data file, ask questions in plain English, get explainable answers with inline charts.

A single-user, local web app: drop in a CSV / TSV / TXT / JSON / Excel file and ask plain-English questions about it. A **LangGraph ReAct loop** (Claude via **router0** + **pandas**) reasons step by step — emitting pandas expressions, executing them in a sandbox, and iterating — then returns an explainable **Markdown** answer with **inline Plotly charts**. Built on the spec-driven harness in this repo: FastAPI + LangGraph + SQLite, served single-origin on port 8001.

---

## What It Does

- **Upload data** — CSV, TSV, TXT, JSON, and Excel (`.xlsx` / `.xls`). Files are parsed with pandas, deduplicated by content hash, and stored on disk as CSV + Parquet. Multi-tab Excel workbooks open a sheet picker, and each chosen sheet imports as its own dataset.
- **Ask in plain English** — a LangGraph `StateGraph` ReAct loop (plan → execute → finalize) reasons over your data with an LLM (Claude via router0), runs pandas in a sandbox, and returns a Markdown answer plus a **Steps inspector** showing every action it took.
- **Inline charts** — Plotly figures the agent produces during analysis render inline in the answer.
- **Multi-turn sessions** — ask follow-ups in the same session; resume, rename, and manage past sessions; 2–3 suggested follow-up questions per answer.
- **Derived datasets** — the agent can save intermediate results as new datasets, with lineage and staleness tracking (re-derive on demand).
- **Natural-language cleaning** — describe a cleanup in plain English; preview the generated pandas (before/after counts) before applying it.
- **On-demand notes** — generate plain-language context notes for any dataset.
- **Database tab** — an ER diagram (SVG) of your data universe with inferred foreign-key edges, per-table schema, lineage, and a data preview.
- **LLM disabled without a key** — with no `AGENT_ROUTER0_API_KEY` the app still boots and serves uploads, browsing and the Database tab; `/health` reports the LLM as not configured, a red banner says so, and LLM-backed endpoints (`/ask`, clean, describe) return `503 llm_not_configured`.
- **Offline stub mode (dev/tests only)** — set `AGENT_LLM_PROVIDER=stub` to run fully offline with canned answers (yellow banner). It never engages implicitly.

---

## Stack

- **Backend:** FastAPI + uvicorn, single-origin serving the built Next.js app on port **8001**.
- **Agent:** LangGraph `StateGraph` ReAct loop (no LangChain) over a pandas sandbox.
- **LLM:** every call goes through **router0**, our OpenAI-compatible gateway (`POST {AGENT_ROUTER0_BASE_URL}/chat/completions`, default base `https://api.router0.smalltech.in/v1`, Bearer `AGENT_ROUTER0_API_KEY`), called with `httpx`. Default model **`claude-haiku-5-5`**; `claude-sonnet-5-5` is selectable in Settings. The direct Anthropic provider is still supported; an explicit offline stub (`AGENT_LLM_PROVIDER=stub`) exists for tests/dev.
- **Database:** SQLite via SQLAlchemy 2.0 + Alembic. SQLite is the **production** DB for this single-user local app.
- **Frontend:** Next.js 15 + React 19 (TypeScript), static-exported to `frontend/out/` and mounted at `/app`.
- **Dependency management:** `uv` + `pyproject.toml` (Python) · `pnpm` (frontend).

The package stays `agent` with a flat `src/` layout; all env vars use the `AGENT_` prefix.

---

## Quick Start

From the repo root:

```bash
# 1. Configure — copy the template and set your router0 key
cp .env.example .env
# edit .env: set AGENT_ROUTER0_API_KEY=<your key>
#   (without a key the LLM is disabled; set AGENT_LLM_PROVIDER=stub to run offline with canned answers)

# 2. Install Python dependencies
uv sync

# 3. Run — applies migrations, builds the frontend, serves on :8001
python agent.py --run
```

Then open the UI:

| URL | What |
|-----|------|
| `http://localhost:8001/app/` | **Data Analysis Agent UI** (Analyse + Database tabs) |
| `http://localhost:8001/health` | API health check (reports the active provider and whether the LLM is configured) |
| `http://localhost:8001/docs` | Interactive API docs (Swagger) |

`python agent.py` (no flag) verifies your tools, `.env`, dependencies, and tests without starting the server.

---

## Database

Migrations are applied automatically by `python agent.py --run`. To apply or verify them directly from the repo root:

```bash
uv run alembic upgrade head     # apply all migrations
uv run alembic current          # show the current revision (verify tables exist)
```

The SQLite file lives at `AGENT_DATABASE_URL` (default `sqlite:///./data/agent.db`); uploaded files live under `uploads/`.

---

## Tests

Three tiers under `tests/`. The unit suite runs fully offline; the integration and e2e suites exercise the **real LLM via router0** using `AGENT_ROUTER0_API_KEY` from `.env` (they skip cleanly when no key is set).

```bash
# Offline stub suite — no API key needed (forces AGENT_LLM_PROVIDER=stub; in-memory SQLite, no network)
uv run pytest tests/unit/ -q

# Real-LLM suite — requires AGENT_ROUTER0_API_KEY in .env (skips without it)
uv run pytest tests/integration/ tests/e2e/ -q
```

The real-key gates are authoritative: a stubbed pass does not count. Tests run against the production SQLite driver (the unit suite uses an isolated SQLite copy, which is correct — not a substitute).

---

## Repo Layout

```
src/                ← the agent (FastAPI + LangGraph + SQLite, LLM via router0)
  api/              ← FastAPI routers (upload · upload/sheets · datasets · ask · sessions · runs · stats · memory · health)
  config/           ← Pydantic BaseSettings (AGENT_ env prefix)
  db/               ← SQLAlchemy 2.0 models + session
  domain/           ← Pydantic request/response + read models
  graph/            ← LangGraph ReAct StateGraph: nodes, edges, runner, sandbox, pre-flight, derived, …
  llm/              ← LLMClient + providers/ (router0, anthropic, stub)
  prompts/          ← prompt templates (.md)
  observability/    ← structlog config
frontend/           ← Next.js static export (served single-origin by FastAPI at /app)
tests/
  unit/             ← offline stub suite (no API key)
  integration/      ← real-LLM suite (key in .env)
  e2e/              ← golden-path + live-server smoke (real LLM)
spec/               ← roadmap, architecture, capabilities/, data, api, ui, agent
harness/            ← engineering rules + patterns the build follows
alembic/            ← migrations  ·  alembic.ini
agent.py            ← verify setup (default); --run to migrate + build + serve on :8001
.env.example
```

---

## How This Was Built

This product was built spec-first using the harness in this repo. The spec under `spec/` is the source of truth: it defines the roadmap, architecture, agent graph, data model, API contract, and UI. The build ran phase by phase, each phase the smallest user-testable increment, gated against the real LLM key.

To extend it, the same workflow applies (open in Claude Code):

| Skill / command | Purpose |
|-----------------|---------|
| `/zero-shot-build [idea]` | Add a new capability, spec-first, phase by phase. |
| `/zero-shot-fix [target]` | Diagnose + fix a bug, error, failing test, or spec/code drift, then verify. |
| `/zero-shot-sync [scope]` | Reconcile spec ↔ code so they match (spec wins), then verify. |

Engineering rules and patterns live in `harness/`; mandatory AI-session rules are in `harness/rules/ai-agents.md`.
