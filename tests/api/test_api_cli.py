"""CLI of the API: the client demos run against the app in-process."""

from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from employee_api import main as cli

pytestmark = pytest.mark.integration


@pytest.fixture
def in_process(
    app: FastAPI, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every httpx.AsyncClient created by the CLI talks to the test app."""
    client.post("/departments", json={"name": "Sales"})
    real_client = httpx.AsyncClient

    def factory(**kwargs: Any) -> httpx.AsyncClient:
        kwargs["transport"] = httpx.ASGITransport(app=app)
        return real_client(**kwargs)

    monkeypatch.setattr(cli.httpx, "AsyncClient", factory)


def test_crud_demo(in_process: None, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["demo", "--base-url", "http://test"]) == 0
    out = capsys.readouterr().out
    for line in (
        "POST /employees",
        "-> 201 Created",
        "PATCH /employees/6",
        "DELETE /employees/6",
        "-> 204 No Content",
        "-> 404 Not Found",
        "-> 422 Unprocessable Entity",
    ):
        assert line in out


def test_async_demo(in_process: None, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["async-demo", "--base-url", "http://test"]) == 0
    out = capsys.readouterr().out
    assert "Task + gather, Semaphore(2)" in out
    assert "failed 999: /departments/999/statistics -> 404" in out
    assert "server batch: 4 departments" in out


def test_server_not_running(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["demo", "--base-url", "http://127.0.0.1:9"]) == 1
    assert "Cannot connect" in capsys.readouterr().err


def test_serve_starts_uvicorn(monkeypatch: pytest.MonkeyPatch) -> None:
    import uvicorn

    started: dict[str, Any] = {}
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: started.update(app=app, **kw))
    assert cli.main(["serve", "--port", "8001"]) == 0
    assert started == {"app": "employee_api.api:app", "host": "127.0.0.1", "port": 8001}
