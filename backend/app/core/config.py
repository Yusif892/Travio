"""Application configuration loaded from environment variables.

The backend is intentionally runnable with no configuration: database-backed
features are optional, and Groq is only used when a key is present.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache

from dotenv import load_dotenv


def _bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _csv(name: str) -> tuple[str, ...]:
    value = os.getenv(name, "")
    return tuple(part.strip() for part in value.split(",") if part.strip())


@dataclass(frozen=True)
class Settings:
    app_env: str = "development"
    log_level: str = "INFO"
    database_url: str | None = None
    test_database_url: str | None = None
    groq_api_key: str | None = None
    groq_model: str = "llama-3.1-8b-instant"
    tavily_api_key: str | None = None
    aviationstack_api_key: str | None = None
    travio_api_key: str | None = None
    require_auth: bool = False
    cors_origins: tuple[str, ...] = field(default_factory=tuple)

    @property
    def database_configured(self) -> bool:
        return bool(self.database_url)

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv()
        return cls(
            app_env=os.getenv("APP_ENV", "development").strip() or "development",
            log_level=os.getenv("LOG_LEVEL", "INFO").strip().upper() or "INFO",
            database_url=os.getenv("DATABASE_URL", "").strip() or None,
            test_database_url=os.getenv("TEST_DATABASE_URL", "").strip() or None,
            groq_api_key=os.getenv("GROQ_API_KEY", "").strip() or None,
            groq_model=os.getenv("GROQ_MODEL", "llama-3.1-8b-instant").strip()
            or "llama-3.1-8b-instant",
            tavily_api_key=os.getenv("TAVILY_API_KEY", "").strip() or None,
            aviationstack_api_key=os.getenv("AVIATIONSTACK_API_KEY", "").strip() or None,
            travio_api_key=os.getenv("TRAVIO_API_KEY", "").strip() or None,
            require_auth=_bool("TRAVIO_REQUIRE_AUTH"),
            cors_origins=_csv("CORS_ORIGINS"),
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings.from_env()


def reset_settings() -> None:
    """Clear the cached settings (used by tests after monkeypatching env)."""
    get_settings.cache_clear()
