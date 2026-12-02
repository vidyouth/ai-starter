"""Provider factory: picks the LLM implementation from LLM_PROVIDER."""

from app.ai.client import BaseLLM
from app.config import Settings, get_settings


class LLMConfigError(ValueError):
    """Raised at startup when LLM settings are unusable (clear message, no secrets)."""


def build_llm(settings: Settings | None = None, **kw) -> BaseLLM:
    s = settings or get_settings()
    # Imported lazily so an unused provider's SDK is never loaded.
    if s.llm_provider == "gemini":
        from app.ai.gemini import GeminiLLM

        return GeminiLLM.from_settings(s, **kw)
    if s.llm_provider == "anthropic":
        from app.ai.anthropic import AnthropicLLM

        return AnthropicLLM.from_settings(s, **kw)
    raise LLMConfigError(
        f"Unsupported LLM_PROVIDER={s.llm_provider!r}; expected 'gemini' or 'anthropic'"
    )


def build_embedder(settings: Settings | None = None, **kw):
    """Embedder from settings. Embeddings are Gemini-only regardless of LLM_PROVIDER."""
    from app.ai.embeddings import GeminiEmbedder

    return GeminiEmbedder.from_settings(settings or get_settings(), **kw)
