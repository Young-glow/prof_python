"""Application settings read from environment variables and an optional .env file.

Every value has a safe development default, so the API starts without any
configuration. In production the values are passed to the process (or the
Docker container) as environment variables; secrets are never stored in the
source code, the README, the Dockerfile or Git.

Main variables:

* ``APP_ENV`` (or ``ENVIRONMENT``) - development | test | production
* ``DATABASE_URL`` (or the old ``EMPLOYEE_DB_URL``) - SQLAlchemy URL
* ``LOG_LEVEL`` - DEBUG | INFO | WARNING | ERROR | CRITICAL
* ``API_TOKEN`` - secret token required for write operations (mandatory in
  production)
"""

from __future__ import annotations

from typing import Literal

from pydantic import AliasChoices, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

Environment = Literal["development", "test", "production"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
MIN_TOKEN_LENGTH = 16


class Settings(BaseSettings):
    """Validated, immutable configuration of the API."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
        populate_by_name=True,
    )

    app_name: str = Field(default="Employee Manager API", validation_alias="APP_NAME")
    environment: Environment = Field(
        default="development", validation_alias=AliasChoices("APP_ENV", "ENVIRONMENT")
    )
    database_url: str = Field(
        default="sqlite:///employees.db",
        validation_alias=AliasChoices("DATABASE_URL", "EMPLOYEE_DB_URL"),
    )
    log_level: LogLevel = Field(default="INFO", validation_alias="LOG_LEVEL")
    api_token: SecretStr | None = Field(default=None, validation_alias="API_TOKEN")
    docs_enabled: bool = Field(default=True, validation_alias="DOCS_ENABLED")

    # base URL the batch endpoint uses to call /departments/{id}/statistics
    base_url: str = Field(
        default="http://127.0.0.1:8000", validation_alias="EMPLOYEE_API_BASE_URL"
    )
    request_timeout: float = Field(
        default=3.0, gt=0, validation_alias="EMPLOYEE_API_TIMEOUT"
    )
    batch_timeout: float = Field(
        default=10.0, gt=0, validation_alias="EMPLOYEE_API_BATCH_TIMEOUT"
    )
    retries: int = Field(default=3, ge=1, validation_alias="EMPLOYEE_API_RETRIES")
    backoff: float = Field(default=0.2, ge=0, validation_alias="EMPLOYEE_API_BACKOFF")
    concurrency: int = Field(
        default=3, ge=1, validation_alias="EMPLOYEE_API_CONCURRENCY"
    )
    # simulated latency of the statistics report (to make concurrency visible)
    stats_delay: float = Field(
        default=0.0, ge=0, validation_alias="EMPLOYEE_API_STATS_DELAY"
    )

    @field_validator("log_level", mode="before")
    @classmethod
    def upper_log_level(cls, value: object) -> object:
        return value.upper() if isinstance(value, str) else value

    @field_validator("api_token", mode="before")
    @classmethod
    def empty_token_is_none(cls, value: object) -> object:
        return None if value == "" else value

    @model_validator(mode="after")
    def check_production(self) -> Settings:
        """Production must not run without a strong secret token."""
        token = self.api_token.get_secret_value() if self.api_token else ""
        if self.environment == "production" and len(token) < MIN_TOKEN_LENGTH:
            raise ValueError(
                f"API_TOKEN of at least {MIN_TOKEN_LENGTH} characters is required "
                "when APP_ENV=production"
            )
        return self

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    def safe_summary(self) -> dict[str, str]:
        """Configuration for logs: the secret is masked, never printed."""
        return {
            "app_name": self.app_name,
            "environment": self.environment,
            "database_url": make_url(self.database_url).render_as_string(
                hide_password=True
            ),
            "log_level": self.log_level,
            "api_token": "set" if self.api_token else "not set",
        }
