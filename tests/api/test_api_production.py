"""Production configuration: settings, secrets, /health and logging (lab 10)."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from employee_api import __version__
from employee_api.api import create_app
from employee_api.config import Settings
from employee_api.logging_config import JsonFormatter, configure_logging
from employee_api.main import _headers as cli_headers
from employee_api.main import main as cli_main

TOKEN = "test-token-0123456789abcdef"
NEW_EMPLOYEE = {
    "name": "Olena Kravets",
    "position": "Recruiter",
    "salary": 30_000,
    "department_id": 3,
}
ENV_NAMES = (
    "APP_ENV",
    "ENVIRONMENT",
    "DATABASE_URL",
    "EMPLOYEE_DB_URL",
    "LOG_LEVEL",
    "API_TOKEN",
    "APP_NAME",
    "DOCS_ENABLED",
)


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def test_defaults_without_configuration(clean_env: pytest.MonkeyPatch) -> None:
    settings = Settings(_env_file=None)
    assert settings.environment == "development"
    assert settings.database_url == "sqlite:///employees.db"
    assert settings.log_level == "INFO"
    assert settings.api_token is None
    assert not settings.is_production


def test_environment_variables(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("APP_ENV", "production")
    clean_env.setenv("DATABASE_URL", "sqlite:////app/data/employees.db")
    clean_env.setenv("LOG_LEVEL", "debug")
    clean_env.setenv("API_TOKEN", TOKEN)
    clean_env.setenv("EMPLOYEE_API_RETRIES", "5")
    settings = Settings(_env_file=None)
    assert settings.is_production
    assert settings.database_url == "sqlite:////app/data/employees.db"
    assert settings.log_level == "DEBUG"
    assert settings.retries == 5
    assert settings.api_token is not None
    assert settings.api_token.get_secret_value() == TOKEN


def test_alternative_names(clean_env: pytest.MonkeyPatch) -> None:
    clean_env.setenv("ENVIRONMENT", "test")
    clean_env.setenv("EMPLOYEE_DB_URL", "sqlite:///old.db")
    settings = Settings(_env_file=None)
    assert (settings.environment, settings.database_url) == ("test", "sqlite:///old.db")


def test_env_file(clean_env: pytest.MonkeyPatch, tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "APP_NAME=Staff API\nLOG_LEVEL=WARNING\nAPI_TOKEN=\n", encoding="utf-8"
    )
    settings = Settings(_env_file=env_file)
    assert settings.app_name == "Staff API"
    assert settings.log_level == "WARNING"
    assert settings.api_token is None  # empty value means "not set"
    clean_env.setenv("LOG_LEVEL", "ERROR")  # real environment wins over .env
    assert Settings(_env_file=env_file).log_level == "ERROR"


@pytest.mark.parametrize(
    "values",
    [
        {"APP_ENV": "staging"},
        {"LOG_LEVEL": "VERBOSE"},
        {"EMPLOYEE_API_TIMEOUT": "0"},
        {"APP_ENV": "production"},
        {"APP_ENV": "production", "API_TOKEN": "short"},
    ],
    ids=[
        "unknown-env",
        "bad-level",
        "zero-timeout",
        "prod-no-token",
        "prod-weak-token",
    ],
)
def test_invalid_configuration(
    clean_env: pytest.MonkeyPatch, values: dict[str, str]
) -> None:
    for name, value in values.items():
        clean_env.setenv(name, value)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_secret_is_never_printed(clean_env: pytest.MonkeyPatch) -> None:
    settings = Settings(_env_file=None, api_token=TOKEN)
    assert TOKEN not in repr(settings)
    assert TOKEN not in str(settings.model_dump())
    assert settings.safe_summary()["api_token"] == "set"
    assert settings.safe_summary()["database_url"] == "sqlite:///employees.db"
    with_password = Settings(
        _env_file=None, database_url="postgresql://staff:p4ssw0rd@db:5432/employees"
    )
    assert "p4ssw0rd" not in str(with_password.safe_summary())
    assert with_password.safe_summary()["database_url"].endswith("@db:5432/employees")


def test_config_command(
    clean_env: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    clean_env.chdir(tmp_path)  # no .env file here
    assert cli_main(["config"]) == 0
    out = capsys.readouterr().out
    assert "environment  = development" in out and "api_token    = not set" in out
    clean_env.setenv("APP_ENV", "production")
    assert cli_main(["config"]) == 2
    assert "API_TOKEN of at least 16 characters" in capsys.readouterr().out
    clean_env.setenv("API_TOKEN", TOKEN)
    assert cli_main(["config"]) == 0
    out = capsys.readouterr().out
    assert "api_token    = set" in out and TOKEN not in out


def test_demo_client_sends_token(clean_env: pytest.MonkeyPatch) -> None:
    assert cli_headers() == {}
    clean_env.setenv("API_TOKEN", TOKEN)
    assert cli_headers() == {"X-API-Token": TOKEN}


def test_health(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "version": __version__,
        "environment": "test",
        "database": "ok",
    }


def test_health_reports_database_failure(client: TestClient) -> None:
    client.app.state.engine.dispose()  # type: ignore[attr-defined]
    client.app.state.engine = _BrokenEngine()  # type: ignore[attr-defined]
    response = client.get("/health")
    assert response.status_code == 503
    assert response.json()["status"] == "error"
    assert response.json()["database"] == "unavailable"


class _BrokenEngine:
    def connect(self) -> None:
        raise OSError("database file is not reachable")

    def dispose(self) -> None:
        return None


@pytest.fixture
def secured(settings: Settings) -> Settings:
    return settings.model_copy(
        update={"api_token": Settings(_env_file=None, api_token=TOKEN).api_token}
    )


def test_write_operations_require_token(secured: Settings) -> None:
    with TestClient(create_app(secured)) as client:
        assert client.post("/departments", json={"name": "Legal"}).status_code == 401
        wrong = client.post(
            "/departments",
            json={"name": "Legal"},
            headers={"X-API-Token": "wrong-token"},
        )
        assert wrong.status_code == 401
        assert wrong.headers["WWW-Authenticate"] == "X-API-Token"
        created = client.post(
            "/departments", json={"name": "Legal"}, headers={"X-API-Token": TOKEN}
        )
        assert created.status_code == 201
        employee = client.post(
            "/employees",
            json={**NEW_EMPLOYEE, "department_id": created.json()["id"]},
            headers={"X-API-Token": TOKEN},
        )
        assert employee.status_code == 201
        employee_id = employee.json()["id"]
        assert (
            client.patch(f"/employees/{employee_id}", json={"salary": 1}).status_code
            == 401
        )
        assert client.delete(f"/employees/{employee_id}").status_code == 401
        assert (
            client.post(
                "/employees/transfer", json={"employee_ids": [1], "department_id": 1}
            ).status_code
            == 401
        )
        # reading does not need the token
        assert client.get("/employees").status_code == 200
        assert client.get("/health").status_code == 200


def test_docs_can_be_disabled(settings: Settings) -> None:
    hidden = settings.model_copy(update={"docs_enabled": False})
    with TestClient(create_app(hidden)) as client:
        assert client.get("/docs").status_code == 404
        assert client.get("/openapi.json").status_code == 404
        assert client.get("/health").status_code == 200


def test_openapi_documents_service_endpoints(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    assert schema["info"]["version"] == __version__
    assert "/health" in schema["paths"]
    assert "401" in schema["paths"]["/employees"]["post"]["responses"]


def test_requests_are_logged(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO, logger="employee_api"):
        client.get("/employees/1")
    assert any("GET /employees/1 -> 200" in message for message in caplog.messages)


def test_json_formatter() -> None:
    record = logging.LogRecord(
        "employee_api", logging.WARNING, __file__, 1, "salary %s", (100,), None
    )
    data = json.loads(JsonFormatter().format(record))
    assert data["level"] == "WARNING"
    assert data["logger"] == "employee_api"
    assert data["message"] == "salary 100"
    try:
        raise ValueError("boom")
    except ValueError:
        import sys

        record.exc_info = sys.exc_info()
    assert "ValueError: boom" in json.loads(JsonFormatter().format(record))["exception"]


def test_configure_logging() -> None:
    root = logging.getLogger()
    saved_handlers, saved_level = root.handlers[:], root.level
    try:
        configure_logging("warning", json_format=True)
        assert root.level == logging.WARNING
        assert isinstance(root.handlers[0].formatter, JsonFormatter)
        configure_logging("DEBUG")
        assert root.level == logging.DEBUG
        assert not isinstance(root.handlers[0].formatter, JsonFormatter)
        assert len(root.handlers) == 1
    finally:
        root.handlers[:] = saved_handlers
        root.setLevel(saved_level)


def test_development_app_configures_logging(settings: Settings) -> None:
    root = logging.getLogger()
    saved_handlers, saved_level = root.handlers[:], root.level
    try:
        development = settings.model_copy(
            update={"environment": "development", "log_level": "WARNING"}
        )
        with TestClient(create_app(development)) as client:
            assert client.get("/health").json()["environment"] == "development"
        assert root.level == logging.WARNING
    finally:
        root.handlers[:] = saved_handlers
        root.setLevel(saved_level)
