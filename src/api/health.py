from fastapi import APIRouter

from api._common import ok
from config.settings import get_settings

router = APIRouter()


def _llm_status() -> dict:
    """Resolve the active LLM provider + model for the UI.

    Never 500s `/health`: with no provider configured (or any init issue) it
    reports `provider="none"`, `llm_configured=false` and the reason.
    """
    from llm.client import LLM_NOT_CONFIGURED_MESSAGE, NOT_CONFIGURED, LLMClient

    try:
        client = LLMClient()
        return {
            "provider": client.provider,
            "model": client.model,
            "llm_configured": True,
            "llm_error": None,
        }
    except Exception as exc:  # noqa: BLE001 — health must stay 200
        from llm.client import LLMNotConfiguredError

        message = (
            LLM_NOT_CONFIGURED_MESSAGE
            if isinstance(exc, LLMNotConfiguredError)
            else f"LLM unavailable: {exc}"
        )
        return {
            "provider": NOT_CONFIGURED,
            "model": "",
            "llm_configured": False,
            "llm_error": message,
        }


@router.get("/health")
def health() -> dict:
    version = get_settings().git_sha[:7]
    return ok({"status": "ok", **_llm_status(), "version": version})
