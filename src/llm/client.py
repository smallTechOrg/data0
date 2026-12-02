from config.settings import get_settings
from llm.providers.base import LLMResponse

#: Shown by /health, the 503 from LLM-backed endpoints, and the UI banner.
LLM_NOT_CONFIGURED_MESSAGE = "LLM not configured: set AGENT_ROUTER0_API_KEY"

#: Provider name reported when no LLM is configured (LLM features disabled).
NOT_CONFIGURED = "none"

_SUPPORTED = ("router0", "anthropic", "stub")


class LLMNotConfiguredError(RuntimeError):
    """Raised when an LLM call is attempted with no provider configured."""

    def __init__(self) -> None:
        super().__init__(LLM_NOT_CONFIGURED_MESSAGE)


def resolve_provider_name() -> str:
    """Resolve the provider to use.

    Explicit `AGENT_LLM_PROVIDER` (router0 | anthropic | stub) wins. Blank or
    `auto` auto-detects from whichever key is set: router0 -> anthropic. With no
    key the LLM is NOT configured (`"none"`) — the offline stub is never chosen
    implicitly, so production can't silently serve canned answers. An explicit
    router0/anthropic without its key is also `"none"`.
    """
    s = get_settings()
    provider = (s.llm_provider or "").strip().lower()

    if provider in ("", "auto"):
        if s.router0_api_key:
            return "router0"
        if s.anthropic_api_key:
            return "anthropic"
        return NOT_CONFIGURED
    if provider == "router0":
        return "router0" if s.router0_api_key else NOT_CONFIGURED
    if provider == "anthropic":
        return "anthropic" if s.anthropic_api_key else NOT_CONFIGURED
    if provider == "stub":
        return "stub"
    raise RuntimeError(
        f"Unknown LLM provider: {provider!r}. Supported: {', '.join(_SUPPORTED)}."
    )


def llm_configured() -> bool:
    """True when an LLM provider is usable (never raises)."""
    try:
        return resolve_provider_name() != NOT_CONFIGURED
    except Exception:
        return False


def _make_provider():
    s = get_settings()
    provider = resolve_provider_name()
    if provider == NOT_CONFIGURED:
        raise LLMNotConfiguredError()

    # The model the user picked in Settings (persisted in the DB) takes
    # precedence over the env default. Read fresh each time so a saved change
    # takes effect on the next call (clients are constructed per-call). Blank ->
    # the provider falls back to its own DEFAULT_MODEL.
    from config.db_overrides import get_runtime_model
    model = get_runtime_model() or s.llm_model

    if provider == "router0":
        from llm.providers.router0 import Router0Provider
        return provider, Router0Provider(
            api_key=s.router0_api_key, model=model, base_url=s.router0_base_url
        )
    if provider == "anthropic":
        from llm.providers.anthropic import AnthropicProvider
        return provider, AnthropicProvider(api_key=s.anthropic_api_key, model=model)
    from llm.providers.stub import StubProvider
    return provider, StubProvider(model=model)


class LLMClient:
    """The single entry point for every LLM call.

    Raises `LLMNotConfiguredError` on construction when no provider is
    configured; LLM-backed routes check `llm_configured()` up front and return
    a 503 instead.
    """

    def __init__(self) -> None:
        self._provider_name, self._provider = _make_provider()

    @property
    def provider(self) -> str:
        """The resolved provider name ('router0', 'anthropic' or 'stub')."""
        return self._provider_name

    @property
    def model(self) -> str:
        """The model id the active provider will ACTUALLY call — resolved from
        settings, else the provider's own DEFAULT_MODEL. Single source of truth
        for the UI so the displayed model can never drift from what runs."""
        return getattr(self._provider, "_model", "") or ""

    def complete(self, prompt: str, *, system: str | None = None) -> LLMResponse:
        """Return the model's reply + REAL token usage (provider-reported)."""
        return self._provider.complete(prompt, system=system)

    def call_model(self, prompt: str, *, system: str | None = None) -> str:
        return self._provider.call_model(prompt, system=system)
