# Capability: LLM provider via router0 (C21)

## What It Does
Routes every LLM call through one `LLMClient`. The production path is **router0**, our OpenAI-compatible gateway (Claude models). The direct Anthropic provider is retained, and a node-tag-branching offline stub exists for tests/dev only. With no provider configured, the LLM is cleanly disabled rather than faked.

## Inputs
| Input | Type | Source | Required |
|-------|------|--------|----------|
| prompt (+ injected node tag) | string | nodes/helpers | yes |
| `AGENT_ROUTER0_API_KEY` | secret | `.env` / Secret Manager (`data0-router0-api-key`) | for LLM features |
| `AGENT_ROUTER0_BASE_URL` | URL | `.env` | no (default `https://api.router0.smalltech.in/v1`) |
| `AGENT_LLM_PROVIDER` | `router0\|anthropic\|stub\|auto\|""` | `.env` | no |
| `AGENT_LLM_MODEL` / Settings `llm_model` | bare model id | `.env` / `settings` table | no (default `claude-haiku-5-5`) |

## Outputs
| Output | Type | Destination |
|--------|------|-------------|
| completion + token usage (`LLMResponse`) | text, `tokens_input`, `tokens_output`, `tokens_cached` | caller |
| resolved provider / model / configured flag | strings, bool | `/health` (drives the header badge and the UI banners) |

## External Calls
| System | Operation | On Failure |
|--------|-----------|------------|
| router0 `POST {base}/chat/completions` (Bearer key, `{model, messages}`) | `complete` / `call_model` | 429 / 5xx → bounded retry honoring `Retry-After`; other errors surface as recoverable/fatal per node |
| Anthropic Messages API (direct provider) | `complete` / `call_model` | surfaced as recoverable/fatal per node |
| stub (explicit `AGENT_LLM_PROVIDER=stub` only) | canned per node tag | never fails |

## Business Rules
- Resolution: explicit `AGENT_LLM_PROVIDER` ∈ `router0|anthropic|stub` wins; blank/`auto` → router0 key → `router0`; else Anthropic key → `anthropic`; else **not configured**. The stub is never selected implicitly.
- **Not configured ⇒ disabled, not faked:** `LLMClient()` raises `LLMNotConfiguredError("LLM not configured: set AGENT_ROUTER0_API_KEY")`. `/health` stays 200 with `provider:"none"`, `llm_configured:false`, `llm_error`. `POST /ask`, `POST /datasets/{id}/clean`, `POST /datasets/{id}/describe` → `503 llm_not_configured`. Fail-open helpers degrade (starters `[]`, memory facts `[]`, upload notes job → `failed` immediately, no retries).
- Model: Settings DB override → `AGENT_LLM_MODEL` → `claude-haiku-5-5`. Selectable: `claude-haiku-5-5` (default), `claude-sonnet-5-5`.
- Token usage from the OpenAI-style `usage` block: `prompt_tokens`, `completion_tokens`, and `prompt_tokens_details.cached_tokens` (→ `tokens_cached`, absent → 0).
- Stub branches ONLY on injected node tags (`<node:plan>`/`<node:finalize>`/`<node:clarify>`/…), never on prose. Tag→output table in `spec/agent.md`.
- No node calls a provider directly — always via `LLMClient`. The API key is never logged or returned.

## Success Criteria
- [ ] With `AGENT_ROUTER0_API_KEY` set, `/health` reports `provider:"router0"`, `llm_configured:true`, the active model, and real answers are produced.
- [ ] With no key and no explicit provider, `/health` is 200 with `provider:"none"`, `llm_configured:false`; the red "LLM not configured" banner shows; `/ask` returns `503 llm_not_configured`.
- [ ] With `AGENT_LLM_PROVIDER=stub`, `/health` reports `provider:"stub"`, the yellow banner shows, and stub answers branch correctly by node tag.
- [ ] A router0 response carrying `usage.prompt_tokens_details.cached_tokens=N` yields `LLMResponse.tokens_cached == N`.
