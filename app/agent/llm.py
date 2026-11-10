"""Chat model factory: the provider is chosen in .env (LLM_PROVIDER), so no code changes are needed to switch."""
from functools import lru_cache

from langchain_core.language_models.chat_models import BaseChatModel

from app.core.config import settings


@lru_cache(maxsize=1)
def get_chat_model() -> BaseChatModel:
    provider = (settings.LLM_PROVIDER or "groq").strip().lower()

    if provider == "groq":
        from langchain_groq import ChatGroq

        if not settings.GROQ_API_KEY:
            raise RuntimeError("GROQ_API_KEY is not set in .env")
        return ChatGroq(
            model=settings.LLM_MODEL,
            api_key=settings.GROQ_API_KEY,
            temperature=0.3,
            max_retries=2,
            timeout=12,  # fail fast on a stalled connection and retry
        )

    if provider == "openai":
        from langchain_openai import ChatOpenAI

        if not settings.OPENAI_API_KEY:
            raise RuntimeError("OPENAI_API_KEY is not set in .env")
        return ChatOpenAI(
            model=settings.LLM_MODEL,
            api_key=settings.OPENAI_API_KEY,
            temperature=0.3,
            max_retries=2,
            timeout=12,  # fail fast on a stalled connection and retry
        )

    raise RuntimeError(f"Unknown LLM_PROVIDER '{provider}'. Use 'groq' or 'openai'.")
