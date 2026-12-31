"""Environment-based application configuration using Pydantic Settings."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from functools import lru_cache
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

AppEnvironment = Literal["development", "staging", "production", "test"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
DataSourceMode = Literal["synthetic", "imported", "manual", "verified"]
_POSTGRES_SCHEMES = frozenset({"postgresql+psycopg", "postgresql"})
_SQLITE_SCHEMES = frozenset({"sqlite", "sqlite+pysqlite"})
_ALLOWED_DB_SCHEMES = _POSTGRES_SCHEMES | _SQLITE_SCHEMES
_DEFAULT_DATASET_AS_OF = datetime(2026, 12, 30, 0, 0, 0, tzinfo=timezone.utc)
_WEAK_SECRET_FRAGMENTS = ("replace-with-", "placeholder", "changeme", "secret-key")


def normalize_database_url(raw_url: str) -> str:
    """Normalize supported PostgreSQL URLs to the installed Psycopg 3 driver.

    Rewrites only the scheme prefix so percent-encoded credentials (e.g. ``p%40ss``)
    are preserved byte-for-byte without decoding or re-encoding.
    """
    cleaned = raw_url.strip()
    if not cleaned:
        return ""
    scheme_sep = cleaned.find("://")
    if scheme_sep == -1:
        return cleaned
    scheme = cleaned[:scheme_sep].lower()
    if scheme == "postgresql":
        return f"postgresql+psycopg{cleaned[scheme_sep:]}"
    return cleaned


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
        hide_input_in_errors=True,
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
    jwt_issuer: str = Field(default="spendwise-ai", min_length=1, max_length=128)
    jwt_audience: str = Field(default="spendwise-ai-api", min_length=1, max_length=128)
    jwt_access_token_expire_minutes: int = Field(default=30, ge=5, le=1440)
    jwt_refresh_token_expire_days: int = Field(default=7, ge=1, le=30)
    auth_rate_limit_per_minute: int = Field(default=20, ge=1, le=1000)
    auth_max_failed_login_attempts: int = Field(default=5, ge=1, le=50)
    auth_lockout_minutes: int = Field(default=15, ge=1, le=1440)
    compute_rate_limit_per_minute: int = Field(default=30, ge=1, le=1000)

    # Database (masked via SecretStr because URL embeds credentials)
    database_url: SecretStr = Field(default_factory=lambda: SecretStr(""))
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=5, ge=0, le=50)
    db_pool_timeout_seconds: int = Field(default=5, ge=1, le=60)
    db_connect_timeout_seconds: int = Field(default=3, ge=1, le=30)
    db_statement_timeout_ms: int = Field(default=15000, ge=0, le=300000)
    db_lock_timeout_ms: int = Field(default=5000, ge=0, le=60000)
    db_pool_recycle_seconds: int = Field(default=1800, ge=60)
    db_echo: bool = False

    # Dataset / synthetic seed configuration
    data_source_mode: DataSourceMode = "synthetic"
    random_seed: int = Field(default=42, ge=0, le=2**32 - 1)
    seed_version: str = Field(default="v1.0.0", min_length=1, max_length=32)
    dataset_as_of: datetime = Field(default=_DEFAULT_DATASET_AS_OF)

    # AI Agents & LLM provider configuration (mock-first, bounded timeouts/retries)
    llm_provider: str = Field(default="mock", min_length=1, max_length=32)
    llm_model: str = Field(default="", max_length=128)
    llm_api_key: SecretStr = Field(default_factory=lambda: SecretStr(""))
    llm_base_url: str = Field(default="", max_length=256)
    llm_timeout_seconds: float = Field(default=2.0, gt=0.0, le=60.0)
    llm_max_retries: int = Field(default=1, ge=0, le=3)
    llm_temperature: float = Field(default=0.1, ge=0.0, le=2.0)
    llm_enable_fallback: bool = True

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

    @field_validator("data_source_mode", mode="before")
    @classmethod
    def _normalize_data_source_mode(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("llm_provider", mode="before")
    @classmethod
    def _normalize_llm_provider(cls, value: Any) -> Any:
        if isinstance(value, str):
            cleaned = value.strip().lower()
            return cleaned or "mock"
        return value

    @field_validator("seed_version", mode="before")
    @classmethod
    def _normalize_seed_version(cls, value: Any) -> Any:
        if isinstance(value, str):
            cleaned = value.strip()
            if not cleaned:
                raise ValueError("SEED_VERSION must be non-empty.")
            return cleaned
        return value

    @field_validator("dataset_as_of", mode="after")
    @classmethod
    def _normalize_dataset_as_of(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("DATASET_AS_OF must include a timezone offset (e.g. 'Z').")
        return value.astimezone(timezone.utc)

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

    @field_validator("database_url", mode="after")
    @classmethod
    def _validate_database_url(cls, value: SecretStr) -> SecretStr:
        """Validate and normalize DATABASE_URL without exposing credentials in errors."""
        raw_db_url = value.get_secret_value().strip()
        if not raw_db_url:
            return value
        normalized_url = normalize_database_url(raw_db_url)
        parsed = urlsplit(normalized_url)
        scheme = parsed.scheme.lower()
        if scheme not in _ALLOWED_DB_SCHEMES:
            raise ValueError(
                "DATABASE_URL must use a supported scheme "
                "(postgresql+psycopg, postgresql, sqlite)."
            )
        if scheme in _POSTGRES_SCHEMES:
            if not parsed.hostname:
                raise ValueError("DATABASE_URL is missing a database host.")
            if not parsed.path or parsed.path == "/":
                raise ValueError("DATABASE_URL is missing a database name.")
            try:
                _ = parsed.port
            except ValueError as exc:
                raise ValueError("DATABASE_URL contains an invalid port.") from exc
        return SecretStr(normalized_url)

    @model_validator(mode="after")
    def _validate_security_constraints(self) -> "Settings":
        strict_env = self.app_env in {"production", "staging"}
        if strict_env:
            if self.app_debug:
                raise ValueError(f"APP_DEBUG must be false when APP_ENV is '{self.app_env}'.")
            if not self.api_auth_enabled:
                raise ValueError(f"API_AUTH_ENABLED must be true when APP_ENV is '{self.app_env}'.")
            secret = self.app_secret_key.get_secret_value().strip()
            if len(secret) < 32 or any(frag in secret.lower() for frag in _WEAK_SECRET_FRAGMENTS):
                raise ValueError(
                    f"APP_SECRET_KEY must be at least 32 characters and non-placeholder in {self.app_env}."
                )
            if "*" in self.cors_origins:
                raise ValueError(f"Wildcard CORS_ORIGINS '*' is not allowed in {self.app_env}.")

        raw_db_url = self.database_url.get_secret_value().strip()
        if raw_db_url and strict_env:
            if urlsplit(raw_db_url).scheme.lower() in _SQLITE_SCHEMES:
                raise ValueError(
                    f"SQLite DATABASE_URL is not allowed when APP_ENV is '{self.app_env}'."
                )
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
            "database_configured": bool(self.database_url.get_secret_value().strip()),
            "data_source_mode": self.data_source_mode,
            "random_seed": self.random_seed,
            "seed_version": self.seed_version,
            "dataset_as_of": self.dataset_as_of.isoformat(),
            "llm_provider": self.llm_provider,
            "llm_api_key_configured": bool(self.llm_api_key.get_secret_value().strip()),
            "llm_timeout_seconds": self.llm_timeout_seconds,
            "llm_max_retries": self.llm_max_retries,
            "llm_enable_fallback": self.llm_enable_fallback,
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached application ``Settings`` instance."""
    return Settings()
