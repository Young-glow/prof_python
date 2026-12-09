"""Fixtures of the API tests: application with a separate test database."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from datetime import date
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from fastapi.testclient import TestClient

from employee_api.api import create_app
from employee_api.config import Settings
from employee_db.models import Employee
from employee_db.repositories import DepartmentRepository, EmployeeRepository

SEED = [
    ("Anna Koval", "Python Developer", "IT", 52_000),
    ("Iryna Bondar", "Team Lead", "IT", 68_000),
    ("Dmytro Savchenko", "DevOps Engineer", "IT", 61_000),
    ("Oleh Melnyk", "Accountant", "Finance", 31_000),
    ("Kateryna Moroz", "Financial Analyst", "Finance", 48_000),
]


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        environment="test",
        api_token=None,
        database_url=f"sqlite:///{(tmp_path / 'api.db').as_posix()}",
        base_url="http://test",
        request_timeout=1.0,
        batch_timeout=5.0,
        retries=2,
        backoff=0.01,
        concurrency=2,
        stats_delay=0.0,
    )


def seed(app: FastAPI) -> None:
    """IT (1): 3 employees, Finance (2): 2, HR (3): empty."""
    with app.state.session_factory() as session:
        departments = DepartmentRepository(session)
        employees = EmployeeRepository(session)
        ids = {name: departments.add(name).id for name in ("IT", "Finance", "HR")}
        for name, position, dep, salary in SEED:
            employees.add(
                Employee(
                    name=name,
                    position=position,
                    salary=salary,
                    department_id=ids[dep],
                    hire_date=date(2024, 1, 15),
                )
            )


@pytest.fixture
def app(settings: Settings) -> FastAPI:
    application = create_app(settings)
    # the batch endpoint calls the same application in-process (no real network)
    application.state.http_client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application), base_url="http://test"
    )
    return application


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as test_client:  # runs lifespan startup/shutdown
        seed(app)
        yield test_client


@pytest_asyncio.fixture
async def async_client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with app.router.lifespan_context(app):
        seed(app)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            yield client
