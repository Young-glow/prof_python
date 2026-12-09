"""Fixtures of the persistence tests: a separate test SQLite database."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from employee_db.database import make_engine, make_session_factory
from employee_db.models import Base, Department, Employee
from employee_db.repositories import DepartmentRepository, EmployeeRepository
from employee_db.services import EmployeeService

pytestmark = pytest.mark.integration


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    """Test database file: never the real employees.db of the project."""
    return tmp_path / "test_employees.db"


@pytest.fixture
def engine(db_path: Path) -> Iterator[Engine]:
    engine = make_engine(f"sqlite:///{db_path.as_posix()}")
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    with make_session_factory(engine)() as session:
        yield session


@pytest.fixture
def departments(session: Session) -> DepartmentRepository:
    return DepartmentRepository(session)


@pytest.fixture
def employees(session: Session) -> EmployeeRepository:
    return EmployeeRepository(session)


@pytest.fixture
def service(session: Session) -> EmployeeService:
    return EmployeeService(session)


@pytest.fixture
def seeded(
    departments: DepartmentRepository, employees: EmployeeRepository
) -> dict[str, Department]:
    """IT (3 people), Finance (2), HR (empty); payroll 260 000."""
    deps = {name: departments.add(name) for name in ("IT", "Finance", "HR")}
    rows = [
        ("Anna Koval", "Python Developer", "IT", 52_000),
        ("Iryna Bondar", "Team Lead", "IT", 68_000),
        ("Dmytro Savchenko", "DevOps Engineer", "IT", 61_000),
        ("Oleh Melnyk", "Accountant", "Finance", 31_000),
        ("Kateryna Moroz", "Financial Analyst", "Finance", 48_000),
    ]
    for name, position, dep, salary in rows:
        employees.add(
            Employee(
                name=name,
                position=position,
                salary=salary,
                department_id=deps[dep].id,
                hire_date=date(2024, 1, 15),
            )
        )
    return deps
