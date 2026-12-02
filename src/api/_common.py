from typing import Any

from fastapi import HTTPException


def ok(data: Any) -> dict:
    return {"data": data, "error": None}


def api_error(code: str, message: str, status_code: int = 400) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail={"code": code, "message": message},
    )


def require_llm() -> None:
    """FastAPI dependency for LLM-backed routes: 503 when no LLM is configured.

    The app stays up without a router0 key; only the features that need the
    model are disabled, with a clear message instead of fake answers.
    """
    from llm.client import LLM_NOT_CONFIGURED_MESSAGE, llm_configured

    if not llm_configured():
        raise api_error("llm_not_configured", LLM_NOT_CONFIGURED_MESSAGE, 503)
