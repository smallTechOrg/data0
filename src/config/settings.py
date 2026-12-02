from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="AGENT_",
        env_file=".env",
        case_sensitive=False,
        extra="ignore",
    )

    database_url: str = Field(...)
    log_level: str = Field(default="INFO")

    # LLM provider — blank/auto picks router0 when its key is set (else
    # anthropic). No key -> LLM disabled (never a silent stub). `stub` is the
    # offline test/dev provider and must be selected explicitly.
    llm_provider: str = Field(default="")   # auto | router0 | anthropic | stub
    llm_model: str = Field(default="")      # provider default (claude-haiku-5-5) when blank

    # router0 — the OpenAI-compatible gateway every production LLM call goes through.
    router0_api_key: str = Field(default="")
    router0_base_url: str = Field(default="https://api.router0.smalltech.in/v1")

    # Anthropic (optional direct provider; router0 is the production path).
    anthropic_api_key: str = Field(default="")

    # ReAct loop cap — max plan/execute iterations per run. 12 gives heavy
    # multi-step tasks (e.g. merge -> aggregate -> encode -> scale -> fit a model
    # -> summarise) room to finish in one turn; simple questions still stop early.
    # Tunable per-instance via Settings (the `max_iterations` DB override).
    max_iterations: int = Field(default=12)

    # C36 (Phase 9) — External database connectors (PostgreSQL, BETA). When
    # false (default), every `/connections/*` route except `GET
    # /connections/status` returns 403 `connectors_disabled`.
    enable_db_connectors: bool = Field(default=False)

    # Deploy version marker — set to the git SHA by CI (.github/workflows/deploy.yml)
    # so the running build is identifiable from /health. Empty in local dev.
    git_sha: str = Field(default="")


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings
