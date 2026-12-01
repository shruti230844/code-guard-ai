"""LLM provider switch (LangChain chat models) with optional fallback provider."""

from __future__ import annotations

from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel

from backend.config import Settings, get_settings

_override: BaseChatModel | None = None


def _build(provider: str, settings: Settings) -> BaseChatModel:
    if provider == "ollama":
        from langchain_ollama import ChatOllama

        return ChatOllama(
            base_url=settings.ollama_base_url,
            model=settings.ollama_model,
            temperature=settings.llm_temperature,
            num_predict=settings.llm_max_tokens,
            num_ctx=settings.ollama_num_ctx,
            keep_alive=settings.ollama_keep_alive,
            client_kwargs={"timeout": settings.llm_timeout_seconds},
        )
    if provider == "openai_compatible":
        from langchain_openai import ChatOpenAI

        if not settings.openai_api_key:
            raise ValueError("OPENAI_API_KEY is required for LLM_PROVIDER=openai_compatible")
        return ChatOpenAI(
            base_url=settings.openai_base_url,
            api_key=settings.openai_api_key,
            model=settings.openai_model,
            temperature=settings.llm_temperature,
            max_tokens=settings.llm_max_tokens,
            timeout=settings.llm_timeout_seconds,
            max_retries=1,
            streaming=True,
        )
    raise ValueError(f"Unknown LLM provider: {provider}")


def provider_label(provider: str, settings: Settings) -> str:
    """Label stored with each answer, e.g. 'ollama/llama3.2:1b' or 'api.openai.com/gpt-4.1-mini'."""
    if provider == "ollama":
        return f"ollama/{settings.ollama_model}"
    return f"{settings.openai_base_url.split('//')[-1].split('/')[0]}/{settings.openai_model}"


def model_name(settings: Settings | None = None) -> str:
    """The configured primary model. Use the "model" field of an answer for the one that answered."""
    settings = settings or get_settings()
    if _override is not None:
        return getattr(_override, "model_name", None) or type(_override).__name__
    return provider_label(settings.llm_provider, settings)


def chat_model_candidates() -> list[tuple[str, Any]]:
    """(label, model) pairs to try in order: the primary, then the fallback provider if configured.

    Answer generation walks this list itself (instead of `with_fallbacks`) so it can record
    which model actually produced each answer.
    """
    if _override is not None:
        return [(model_name(), _override)]
    settings = get_settings()
    candidates = [(provider_label(settings.llm_provider, settings), _build(settings.llm_provider, settings))]
    fallback = settings.llm_fallback_provider
    if fallback and fallback != settings.llm_provider:
        try:
            candidates.append((provider_label(fallback, settings), _build(fallback, settings)))
        except ValueError:
            pass
    return candidates


def get_chat_model() -> Any:
    """Primary model, wrapped with the fallback provider when configured."""
    if _override is not None:
        return _override
    settings = get_settings()
    primary = _build(settings.llm_provider, settings)
    fallback = settings.llm_fallback_provider
    if fallback and fallback != settings.llm_provider:
        try:
            return primary.with_fallbacks([_build(fallback, settings)])
        except ValueError:
            return primary
    return primary


def set_chat_model(model: BaseChatModel | None) -> None:
    """Inject a model (tests, benchmarks)."""
    global _override
    _override = model


def langfuse_callbacks() -> list[Any]:
    """Optional Langfuse tracing; returns [] when not configured or not installed."""
    settings = get_settings()
    if not (settings.langfuse_public_key and settings.langfuse_secret_key):
        return []
    try:  # pragma: no cover - optional dependency
        from langfuse.langchain import CallbackHandler

        return [CallbackHandler()]
    except Exception:
        return []
