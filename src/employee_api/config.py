"""API settings: configurable timeout, retry count, concurrency (env variables)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env_float(name: str, default: float) -> float:
    return float(os.environ.get(name, default))


def _env_int(name: str, default: int) -> int:
    return int(os.environ.get(name, default))


@dataclass(frozen=True, slots=True)
class Settings:
    database_url: str = field(
        default_factory=lambda: os.environ.get(
            "EMPLOYEE_DB_URL", "sqlite:///employees.db"
        )
    )
    # base URL the batch endpoint uses to call /departments/{id}/statistics
    base_url: str = field(
        default_factory=lambda: os.environ.get(
            "EMPLOYEE_API_BASE_URL", "http://127.0.0.1:8000"
        )
    )
    request_timeout: float = field(
        default_factory=lambda: _env_float("EMPLOYEE_API_TIMEOUT", 3.0)
    )
    batch_timeout: float = field(
        default_factory=lambda: _env_float("EMPLOYEE_API_BATCH_TIMEOUT", 10.0)
    )
    retries: int = field(default_factory=lambda: _env_int("EMPLOYEE_API_RETRIES", 3))
    backoff: float = field(
        default_factory=lambda: _env_float("EMPLOYEE_API_BACKOFF", 0.2)
    )
    concurrency: int = field(
        default_factory=lambda: _env_int("EMPLOYEE_API_CONCURRENCY", 3)
    )
    # simulated latency of the statistics report (to make concurrency visible)
    stats_delay: float = field(
        default_factory=lambda: _env_float("EMPLOYEE_API_STATS_DELAY", 0.0)
    )
