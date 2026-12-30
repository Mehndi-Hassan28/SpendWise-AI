"""Environment-based application configuration using Pydantic Settings."""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Annotated, Any, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

AppEnvironment = Literal["development", "staging", "production", "test"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


class Settings(BaseSettings):
    """Validated runtime settings loaded from environment variables and optional `.env` files.

    Sensitive fields use ``SecretStr`` to prevent accidental disclosure in logs,
    representations, or tracebacks.
    """

    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        frozen=True,
    )

    # Application metadata
    app_name: str = Field(default="SpendWise-AI", min_length=1, max_length=100)
    service_name: str = Field(default="spendwise-ai-backend", min_length=1, max_length=100)
    app_version: str = Field(default="0.1.0", min_length=1, max_length=32)
    app_env: AppEnvironment = "development"
    app_debug: bool = False
    log_level: LogLevel = "INFO"
    api_v1_prefix: str = "/api/v1"

    # Server runtime
    backend_host: str = "0.0.0.0"
    backend_port: int = Field(default=8000, ge=1, le=65535)
    backend_workers: int = Field(default=1, ge=1, le=32)

    # Security (secrets masked via SecretStr)
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3000"]
    )
    app_secret_key: SecretStr = Field(default_factory=lambda: SecretStr(""))
    api_auth_enabled: bool = False
    api_access_key: SecretStr = Field(default_factory=lambda: SecretStr(""))

    @field_validator("app_env", mode="before")
    @classmethod
    def _normalize_app_env(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("log_level", mode="before")
    @classmethod
    def _normalize_log_level(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @field_validator("api_v1_prefix", mode="before")
    @classmethod
    def _normalize_api_prefix(cls, value: Any) -> str:
        if not isinstance(value, str):
            raise ValueError("API_V1_PREFIX must be a string.")
        prefix = value.strip().rstrip("/")
        if not prefix or not prefix.startswith("/"):
            raise ValueError("API_V1_PREFIX must start with '/' and be non-empty.")
        return prefix

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_cors_origins(cls, value: Any) -> list[str]:
        """Support comma-separated strings, JSON arrays, or Python lists."""
        if value is None or value == "":
            return []
        if isinstance(value, str):
            raw = value.strip()
            if raw.startswith("["):
                parsed = json.loads(raw)
                if not isinstance(parsed, list):
                    raise ValueError("CORS_ORIGINS JSON value must be a list of strings.")
                return [str(item).strip() for item in parsed if str(item).strip()]
            return [item.strip() for item in raw.split(",") if item.strip()]
        if isinstance(value, (list, tuple, set)):
            return [str(item).strip() for item in value if str(item).strip()]
        raise ValueError("CORS_ORIGINS must be a comma-separated string or list of strings.")

    @model_validator(mode="after")
    def _validate_security_constraints(self) -> "Settings":
        if self.app_env == "production" and self.app_debug:
            raise ValueError("APP_DEBUG must be false when APP_ENV is 'production'.")
        if self.api_auth_enabled and not self.api_access_key.get_secret_value().strip():
            raise ValueError("API_ACCESS_KEY must be set when API_AUTH_ENABLED is true.")
        return self

    @property
    def is_production(self) -> bool:
        """Return True when running in production mode."""
        return self.app_env == "production"

    def safe_summary(self) -> dict[str, Any]:
        """Return non-sensitive configuration metadata suitable for structured logs."""
        return {
            "app_name": self.app_name,
            "service_name": self.service_name,
            "app_version": self.app_version,
            "app_env": self.app_env,
            "log_level": self.log_level,
            "api_v1_prefix": self.api_v1_prefix,
            "cors_origins_count": len(self.cors_origins),
            "api_auth_enabled": self.api_auth_enabled,
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached application ``Settings`` instance."""
    return Settings()
