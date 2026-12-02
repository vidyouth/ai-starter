"""Application settings (ARCHITECTURE section 12). Every non-secret has a default."""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)

    # Secrets (come from the environment / backend/.env only)
    database_url: str = ""
    gemini_api_key: str = ""
    anthropic_api_key: str = ""
    openai_api_key: str = ""  # only for the stretch OpenAI provider
    database_url_test: str = ""  # enables db-marked integration tests

    # Non-secret defaults
    domain: str = "manufacturing"
    llm_provider: Literal["gemini", "anthropic", "openai"] = "gemini"
    llm_model: str = "gemini-3.8-flash"
    llm_model_cheap: str = "gemini-3.5-flash-lite"
    embedding_model: str = "gemini-embedding-001"
    embedding_dim: int = 1536
    demo_mode: bool = False
    llm_cache: Literal["off", "read_write", "read_only"] = "off"
    cors_origins: str = "http://localhost:5173"
    allow_fault_injection: bool = False
    log_level: str = "INFO"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
