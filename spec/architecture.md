# Architecture

---

## System Overview

A single-user, local web app. A Next.js single-page UI (served single-origin by FastAPI on port 8001) lets the user upload data files and ask plain-English questions. FastAPI routes handle uploads, dataset metadata, and analysis requests. An analysis request runs a LangGraph `StateGraph` ReAct loop: an LLM (Claude via the router0 gateway, through the project's `LLMClient`) reasons about the question, emits a pandas expression, the agent executes it in a sandboxed namespace, feeds the result back, and iterates until it produces a `FINAL ANSWER:`. Datasets, runs, sessions, and key/value settings persist in SQLite via SQLAlchemy 2.0 (Alembic-migrated). Uploaded files live on local disk as CSV + Parquet. With no LLM key set the LLM is cleanly disabled: the app boots, `/health` reports `llm_configured:false`, and LLM-backed endpoints return `503 llm_not_configured`. An offline stub provider exists for tests/dev but only engages when explicitly selected (`AGENT_LLM_PROVIDER=stub`).

This design **extends the existing skeleton in place** — the flat `src/` package (project name `agent`), the `AGENT_` env prefix, the `LLMClient`/provider pattern, the `ok()`/`api_error()` envelope, the LangGraph runner, the SQLAlchemy `Base`, and the Next.js `frontend/`. No package is renamed; no nested `src/data_analyst/` is created. Missing modules are ADDED alongside the existing ones.

## Component Map

```
[Next.js UI (frontend/, served single-origin on :8001 /app)]
        │  fetch (JSON / multipart)
        ▼
[FastAPI routers: upload · datasets · ask · sessions · runs · stats · memory · health]
        │                                   │
        ▼                                   ▼
[graph.runner.run_agent()]          [direct SQLAlchemy (no repository layer)]
        │                                   │
        ▼                                   ▼
[LangGraph StateGraph ReAct loop] ←──→ [SQLite via SQLAlchemy 2.0 + Alembic]
        │  setup → plan → execute → finalize
        ▼
[LLMClient → provider (router0 | anthropic | stub)] ←→ [router0 gateway (OpenAI-compatible) → Claude]
        │
        ▼
[pandas sandbox: df, pd, np, plt, sklearn, save_dataset(...), echart(...)]  ←→ [uploads/*.csv + *.parquet]
```

## Layers

| Layer | Responsibility |
|-------|----------------|
| **UI** (`frontend/`) | Two-tab SPA (Analyse + Database). Calls the REST API. Renders Markdown answers, charts, ER diagram. |
| **API** (`src/api/`) | FastAPI routers; `ok()`/`api_error()` envelope; single-origin static mount of the built Next.js app; lifespan `init_db()`. |
| **Agent** (`src/graph/`) | LangGraph ReAct `StateGraph`, nodes, edges, runner, sandbox (incl. the lazy catalog namespace), pre-flight clarification (C26), graph-adjacent one-shot LLM calls (suggestions/describe/compress). |
| **LLM** (`src/llm/`) | `LLMClient` + provider factory; uniform `call_model(prompt, *, system)` over router0 / anthropic / stub. |
| **Domain** (`src/domain/`) | Pydantic models per entity (request/response + read models). |
| **Storage** (`src/db/`) | SQLAlchemy 2.0 models extending `Base`; lazy engine/session singletons; `init_db()`. Alembic in `alembic/`. Files on disk in `uploads/`. |
| **Config** (`src/config/`) | Pydantic `BaseSettings`, `env_prefix="AGENT_"`, singleton `get_settings()`. |
| **Observability** (`src/observability/`) | structlog config + `get_logger()`. |
| **Connectors** (`src/connectors/`) | Pluggable `DatasetConnector` registry (C36, Phase 9) — a one-time snapshot-pull data-LOADING seam, not a new agent action. `parquet` (internal, wraps the existing upload store) and `postgresql` (external, BETA/flag-gated) are wired; the ReAct loop and sandbox are completely untouched by this layer. See `spec/capabilities/external-db-connectors.md`. |

## Data Flow

1. **Trigger:** the user uploads a file (`POST /upload`) → parsed by pandas, sha256-hashed, duplicate-checked, saved as CSV + Parquet, a `datasets` row created. **Alternate trigger (C36, Phase 9, BETA):** the user connects an external PostgreSQL database (`POST /connections/check` then `POST /connections/import`) → a chosen table is pulled ONCE via `psycopg2` + `pd.read_sql` into a DataFrame and registered through the SAME `datasets` row shape (`origin="connected"`), saved as CSV + Parquet exactly like an upload. From step 2 onward a connected dataset is indistinguishable from an uploaded one.
2. The user asks a question (`POST /ask`) → pre-flight clarification (C26, first turn only) may short-circuit with a clarifying question; otherwise the agent is handed a metadata-only catalog of ALL datasets and picks + lazily loads which it needs inside the graph.
3. A `query_runs` row is created (`status=running`), then `graph.runner.run_agent()` invokes the compiled `StateGraph`.
4. `setup` loads DataFrame(s) (Parquet preferred, CSV fallback; session-cached). `plan_action` calls the LLM (real LLM or stub) for the next pandas action or a `FINAL ANSWER:`. `execute_action` evals it in the sandbox, captures charts, appends to `action_history`, writes `iteration_count` to the DB for live polling, and loops. `finalize` / `force_finalize` produces the answer.
5. **Output:** `/ask` returns `{type:"answer", run_id, answer_markdown, answer_html, steps, iteration_count, tokens_*, suggested_questions, prompt_breakdown, ...}`; the run row is persisted `status=completed`. The UI renders the Markdown answer, charts, and steps inspector.

## External Dependencies

| Dependency | Purpose | Failure Mode |
|------------|---------|--------------|
| router0 gateway (`https://api.router0.smalltech.in/v1`, OpenAI-compatible chat completions over `httpx`) | LLM reasoning for the ReAct loop and graph-adjacent calls | Missing key → LLM disabled: `/health` `llm_configured:false`, red UI banner, `/ask`/clean/describe return `503 llm_not_configured`. 429/5xx → bounded retry honoring `Retry-After`. API/network error → node logs, routes recoverable errors back to `plan_action`; fatal → `handle_error` sets run `failed` with a clear message. |
| Anthropic API (`anthropic`) | Direct provider, still supported (not the production path) | Same envelope via `LLMClient`. |
| SQLite (local file) | Persist datasets/runs/sessions/settings | Connection/migration error surfaces at startup / request; never silently ignored. |
| Local disk (`uploads/`) | Store uploaded CSV + Parquet | Write failure on upload → `500` write fail; load failure in `setup` → `handle_error`. |
| PostgreSQL (`psycopg2`, C36, BETA, `AGENT_ENABLE_DB_CONNECTORS`) | One-time bounded snapshot pull of an external table into a dataset (`src/connectors/postgres.py`) | Connect/introspect/pull failure → `DatasetConnectionError` (credential-free) → API `400 connection_failed`; hard 8s wall-clock timeout on connect/introspect. Never a live query path — no runtime dependency once a table is imported. |

## Stack

> This project's concrete technology choices. Generic, every-project rules (model-naming, DB driver, dev port, test environment) live in `harness/patterns/tech-stack.md`; this section is only what **this** project picked. The package stays **`agent`** with a **flat `src/` layout** — no rename, no nested `src/data_analyst/`.

- **Language:** Python 3.12+ (backend) · TypeScript / React 19 (frontend).
- **Agent framework:** LangGraph `StateGraph` (ReAct loop). No LangChain.
- **LLM provider + model:** router0 (our OpenAI-compatible gateway) via `httpx`; default model `claude-haiku-5-5`, `claude-sonnet-5-5` selectable. Direct Anthropic provider retained. Offline stub only when explicitly selected.
- **Backend:** FastAPI + uvicorn, single-origin serving the built Next.js app on port 8001.
- **Database + ORM:** SQLite + SQLAlchemy 2.0 (declarative `Mapped`), Alembic migrations. SQLite is the **production** DB for this single-user local app.
- **Frontend:** Next.js 15 + React 19 (existing `frontend/`), static-exported to `frontend/out/` and mounted at `/app`. Key client libs: `react-markdown` + `remark-gfm` (client-side answer rendering), `echarts` (tree-shaken inline charts, ~0.64 MB).
- **Dependency management:** uv + `pyproject.toml` (Python) · pnpm (frontend).

| Key library | Version | Purpose |
|-------------|---------|---------|
| fastapi | ≥0.115 | HTTP API (already present) |
| uvicorn[standard] | ≥0.30 | ASGI server (already present) |
| langgraph | ≥0.1 | ReAct `StateGraph` (already present) |
| httpx | ≥0.27 | router0 provider HTTP client (already present) |
| anthropic | ≥0.28 | Direct Anthropic provider (already present) |
| sqlalchemy | ≥2.0 | ORM (already present) |
| alembic | ≥1.13 | Migrations (already present) |
| pydantic / pydantic-settings | ≥2.7 / ≥2.3 | Domain models + settings (already present) |
| structlog | ≥24.1 | Structured logging (already present) |
| **pandas** | ≥2.2 | DataFrame analysis in the sandbox (ADD) |
| **numpy** | ≥1.26 | Numerics (ADD) |
| **pyarrow** | ≥16 | Parquet read/write (ADD) |
| **openpyxl** | ≥3.1 | `.xlsx` ingest (ADD) |
| **xlrd** | ≥2.0 | `.xls` ingest (ADD) |
| **echarts** (frontend) | ≥6.1 | Inline charts rendered in the browser via tree-shaken `echarts/core`; the agent sandbox emits ECharts `option` JSON via `echart(...)` |
| **matplotlib** | ≥3.9 | Sandbox plotting (ADD) |
| **seaborn** | ≥0.13 | Sandbox plotting (ADD) |
| **scipy** | ≥1.13 | Stats in sandbox (ADD) |
| **scikit-learn** | ≥1.5 | ML in sandbox (ADD) |
| **statsmodels** | ≥0.14 | Stats models in sandbox (ADD) |
| **markdown-it-py** | ≥3.0 | Markdown → HTML for `answer_html` (ADD) |
| **tabulate** | ≥0.9 | Table rendering in answers (ADD) |
| **python-multipart** | ≥0.0.9 | FastAPI multipart upload parsing (ADD) |
| **psycopg2-binary** | ≥2.9 | PostgreSQL connector (C36) — introspection + snapshot pull only, no live query path (ADD, Phase 9) |

**Settings / env vars (prefix `AGENT_`):** `AGENT_ROUTER0_API_KEY` (the live key; default `""`), `AGENT_ROUTER0_BASE_URL` (default `https://api.router0.smalltech.in/v1`), `AGENT_MAX_ITERATIONS` (int, default `12`). `AGENT_LLM_PROVIDER` ∈ `router0 | anthropic | stub` (blank/`auto` ⇒ auto-detect from whichever key is set; no key ⇒ LLM not configured). `AGENT_LLM_MODEL` overrides the model (default `claude-haiku-5-5`). `AGENT_ANTHROPIC_API_KEY` keeps the direct `anthropic` provider supported. (`.env.example` documents these.) ADD `AGENT_ENABLE_DB_CONNECTORS` (bool, default `false`, Phase 9) — gates the entire `/connections/*` surface (C36); when `false` every route except `GET /connections/status` returns `403 connectors_disabled`.

**New `src/` modules (added in place):**

- `src/graph/`: `sandbox.py` (eval namespace + lazy catalog namespace + `save_dataset`), `preflight.py` (C26 clarification), `suggestions.py` (follow-up questions), `describe.py` (C30 notes), `compress.py` (C31 fact extraction), `derived.py` (derived-dataset registration / lineage / staleness), `memory.py` (global-memory block). `state.py`/`nodes.py`/`edges.py`/`agent.py`/`runner.py` are REWRITTEN in place for the ReAct loop.
- `src/llm/providers/`: `base.py` (provider protocol), `stub.py` (node-tag-branching offline provider, explicit opt-in only), `router0.py` (OpenAI-compatible chat completions over `httpx`), `anthropic.py`.
- `src/api/`: `upload.py`, `datasets.py`, `datasets_ops.py` (clean/describe/re-derive), `ask.py`, `sessions.py`, `stats.py`, `memory.py`, `settings.py` (`GET`/`PATCH /settings`), `connections.py` (NEW, Phase 9 — C36 connector routes); `health.py` + `runs.py` extended.
- `src/domain/`: `dataset.py`, `query_run.py`, `session.py`, `setting.py` (NEW); `run.py` kept.
- `src/config/`: `db_overrides.py` (NEW) — `get_runtime_model()` / `get_runtime_max_iterations()` read the `settings` table so a Settings-panel choice overrides the `.env` default; consumed by `LLMClient._make_provider()` and `runner.run_agent()`.
- `src/prompts/`: `plan_action.md`, `finalize.md`, `clarify.md`, `suggest.md`, `describe.md`, `compress.md`, `clean.md` (NEW). The boilerplate `transform.md` is removed when the ReAct graph replaces `transform_text`.
- `src/connectors/` (NEW, Phase 9): `base.py` (`DatasetConnector` ABC + registry `get_connector()`), `uri.py` (`DatasetURI` — `.raw()`/`.display()`), `parquet.py` (`ParquetConnector`, internal, wraps the existing upload store), `postgres.py` (`PostgresConnector` — `connection_check`/`discover_tables`/`discover_relationships`/`pull_table`, all via `psycopg2`). This is a data-LOADING seam only — no MCP server, no live query tool, no graph/agent involvement. See `spec/capabilities/external-db-connectors.md`.

**Avoid:** LangChain (LangGraph only); the repository pattern (use SQLAlchemy directly in routers/nodes per skeleton convention); Pydantic/dataclass for `AgentState` (use `TypedDict`); calling a provider SDK directly in a node (always go through `LLMClient`); a second top-level package or any rename of `agent`/`src/`; `duckdb` as a dependency (C36 uses native `psycopg2` + `pd.read_sql` only, no DuckDB `ATTACH`); an MCP server or live SQL `query` tool exposed to the agent (C36 is snapshot-import only — a connector never becomes a graph node or a new agent action).

## LLM Provider Design

`LLMClient` is the single path to any provider (no node calls an SDK directly). The factory `_make_provider()` is extended:

- `provider = settings.llm_provider`; if blank or `auto`, auto-detect: `router0_api_key` → `router0`; else `anthropic_api_key` → `anthropic`; else **none** (LLM not configured). Explicit `router0` | `anthropic` | `stub` select that provider; an explicitly selected provider whose key is missing is also "not configured". The stub is NEVER chosen implicitly.
- **Not configured ⇒ cleanly disabled:** constructing `LLMClient` raises `LLMNotConfiguredError("LLM not configured: set AGENT_ROUTER0_API_KEY")`. `/health` stays 200 and reports `provider:"none"`, `llm_configured:false`, `llm_error:<that message>`; `POST /ask`, `POST /datasets/{id}/clean`, `POST /datasets/{id}/describe` return `503 llm_not_configured` before doing any work. Fail-open helpers degrade (starter suggestions `[]`, memory compression `[]` facts, the upload notes job marks `auto_notes_status="failed"` immediately without retry/backoff).
- Each provider implements TWO methods (Protocol in `base.py`): `complete(prompt, *, system=None) -> LLMResponse` (text + REAL provider-reported `tokens_input`/`tokens_output`, `0` when the provider reports none) and `call_model(prompt, *, system=None) -> str` (the text-only wrapper over `complete`). The graph's `plan_action`/`force_finalize` use `complete()` for accurate token totals; the single-shot graph-adjacent helpers use `call_model`, except `generate_suggestions`/`generate_starter_questions`, which use `complete()` because their token usage is counted toward the run/display totals. `LLMResponse` is a `NamedTuple(text, tokens_input=0, tokens_output=0, tokens_cached=0)`. `LLMClient` also exposes the resolved `provider` name and `model` (so `/health`, `/stats/daily`, and the UI can show the stub / not-configured banner + active model).
- **Stub provider** branches **only on injected node tags** in the prompt (never on prose): `<node:finalize>` → canned best-effort summary; `<node:plan>` → 1st call returns `df.describe().to_string()`, later calls return a `FINAL ANSWER:` Markdown summary (iteration inferred from `Result:`/`Error:` markers so repeated calls differ); a `<node:plan>` tag missing → `FINAL ANSWER: [stub] Unable to process`. There is no `<node:select>` branch (dataset selection is agent-driven — Phase 6). See `spec/agent.md` for the exact tags and node behavior.
- **router0 provider:** `Router0Provider.complete()` POSTs `{AGENT_ROUTER0_BASE_URL}/chat/completions` with `Authorization: Bearer <AGENT_ROUTER0_API_KEY>` and `{model, messages:[system?, user]}`. Token usage comes from the OpenAI-style `usage` block (`prompt_tokens` → `tokens_input`, `completion_tokens` → `tokens_output`, `prompt_tokens_details.cached_tokens` → `tokens_cached`, absent → 0). It retries only 429 / 5xx a bounded number of times, honoring `Retry-After`; any other error fails fast. The key is never logged.
- **Model catalogue (bare IDs):** model ids are stored/consumed BARE (no provider prefix). The selectable set (Settings dropdown + the `_CONTEXT_LIMITS` table in `stats.py`) is **`claude-haiku-5-5` (default)** and `claude-sonnet-5-5`, both 1M-token context. Model resolution: Settings DB override → `AGENT_LLM_MODEL` → `claude-haiku-5-5`. An unknown model id falls back to a `128000` context limit.

## Single-Origin Serving

The built Next.js app is statically exported to `frontend/out/` (the root `agent.py --run` launcher builds it). `create_app()` already mounts it at `/app` when `frontend/out/` exists (`StaticFiles(..., html=True)`), so the UI is at `http://localhost:8001/app/`. The API runs at the root paths (`/health`, `/upload`, `/ask`, ...). Same origin → no CORS. The server starts API-only when `out/` is absent. Run command unchanged from the skeleton: **`python agent.py --run`** (runs migrations + frontend build + uvicorn on :8001). `src/__main__.py` (`uv run python -m src`) remains a lower-level entrypoint that starts uvicorn only.

## Testing Layout

Three test tiers under `tests/` (existing `conftest.py` fixtures are reused and extended):

- `tests/unit/` — **offline stub suite** (`AGENT_LLM_PROVIDER=stub` forced by `tests/unit/conftest.py`, in-memory SQLite via the autouse `_isolated_db` fixture, no network). Drives the stub provider; an ADDITIONAL guarantee, never the gate. New `db.models` models flow into `_isolated_db` automatically; `_reset_settings_singleton` keeps settings isolated.
- `tests/integration/` — **real-LLM** suite using `AGENT_ROUTER0_API_KEY` from `.env`. Exercises `/ask`, sessions, pre-flight, derived datasets, cleaning against the real LLM.
- `tests/e2e/` — **golden-path + live-server smoke** through `TestClient` (and a `curl` live-server check) against the real LLM; asserts response CONTENT.

**`conftest.py` `_require_llm_key`** skips real-key tests cleanly when neither `router0_api_key` nor `anthropic_api_key` is set. `tests/unit/conftest.py` forces `AGENT_LLM_PROVIDER=stub` (and clears provider keys) so the offline suite never depends on `.env`. The real-key gates are authoritative per `harness/rules/ai-agents.md` #6/#7; tests run against the production SQLite driver (isolated copy in unit tests is correct, not a substitute).

## Deployment Model

Local, single-process. One start command from the repo root: **`python agent.py --run`** (runs migrations, builds the frontend, starts uvicorn on `0.0.0.0:8001`). SQLite file at `AGENT_DATABASE_URL` (default `sqlite:///./data/agent.db`). Uploaded files under `uploads/`. No container or cloud required for local use. Migrations can also be applied directly with `uv run alembic upgrade head` from the repo root; the lower-level server entrypoint is `uv run python -m src`.

**Hosted deployment (Cloud Run).** `.github/workflows/deploy.yml` deploys every push to `main` to the Cloud Run service `data-analysis-agent` (project `ai-agent-boilerplate0`, `us-central1`) via `gcloud run deploy --source .`, signing in keylessly (Workload Identity Federation). The service runs as `data0-run@ai-agent-boilerplate0.iam.gserviceaccount.com`, with `AGENT_LLM_MODEL=claude-haiku-5-5`, `AGENT_DATABASE_URL=sqlite:////tmp/agent.db` and `AGENT_GIT_SHA`. `AGENT_ROUTER0_API_KEY` is mounted from the Secret Manager secret `data0-router0-api-key:latest` only when that secret has an enabled version; otherwise the service runs with the LLM disabled (see above). The previous provider's legacy key env var is actively removed from the service on deploy (`--remove-env-vars`, since `--update-env-vars` keeps old vars).
