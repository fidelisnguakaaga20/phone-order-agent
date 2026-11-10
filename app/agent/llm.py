"""
Chat model factory. The provider is chosen in .env (LLM_PROVIDER), so no code changes are needed to switch.

get_chat_models() returns the main model plus fallbacks (LLM_FALLBACK_MODELS). If the main model fails
(e.g. a free-tier rate limit), the agent automatically retries the same step on the next model.
"""
from functools import lru_cache

from langchain_core.language_models.chat_models import BaseChatModel

from app.core.config import settings


def _groq(model: str) -> BaseChatModel:
    from langchain_groq import ChatGroq

    kwargs = {}
    if "gpt-oss" in model:
        kwargs["reasoning_effort"] = "low"   # fewer hidden reasoning tokens -> faster, cheaper
    return ChatGroq(
        model=model,
        api_key=settings.GROQ_API_KEY,
        temperature=0.3,
        max_tokens=600,
        max_retries=1,      # fail over to the next model quickly instead of waiting on a rate limit
        timeout=12,         # fail fast on a stalled connection
        **kwargs,
    )


def _openai(model: str) -> BaseChatModel:
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(
        model=model,
        api_key=settings.OPENAI_API_KEY,
        temperature=0.3,
        max_tokens=600,
        max_retries=2,
        timeout=12,
    )


@lru_cache(maxsize=1)
def get_chat_models() -> list[BaseChatModel]:
    provider = (settings.LLM_PROVIDER or "groq").strip().lower()
    names = [settings.LLM_MODEL] + [m.strip() for m in (settings.LLM_FALLBACK_MODELS or "").split(",") if m.strip()]

    if provider == "groq":
        if not settings.GROQ_API_KEY:
            raise RuntimeError("GROQ_API_KEY is not set in .env")
        return [_groq(n) for n in names]
    if provider == "openai":
        if not settings.OPENAI_API_KEY:
            raise RuntimeError("OPENAI_API_KEY is not set in .env")
        return [_openai(n) for n in names]
    raise RuntimeError(f"Unknown LLM_PROVIDER '{provider}'. Use 'groq' or 'openai'.")
