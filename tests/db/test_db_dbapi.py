"""Integration tests: plain sqlite3 (DB-API) with parameterized queries."""

from pathlib import Path

import pytest

from employee_db import dbapi
from employee_db.models import Department

pytestmark = pytest.mark.integration


def test_parameterized_search(db_path: Path, seeded: dict[str, Department]) -> None:
    rows = dbapi.find_employees_by_department(db_path, "IT")
    assert rows == [
        (2, "Iryna Bondar", "Team Lead", 68000),
        (3, "Dmytro Savchenko", "DevOps Engineer", 61000),
        (1, "Anna Koval", "Python Developer", 52000),
    ]
    assert dbapi.find_employees_by_department(db_path, "HR") == []


def test_sql_injection_is_harmless_only_with_parameters(
    db_path: Path, seeded: dict[str, Department]
) -> None:
    attack = "IT' OR '1'='1"
    assert dbapi.find_employees_by_department(db_path, attack) == []
    assert len(dbapi.find_employees_unsafe(db_path, attack)) == 5  # leaks all rows


def test_run_select_is_read_only(db_path: Path, seeded: dict[str, Department]) -> None:
    columns, rows = dbapi.run_select(
        db_path, "SELECT name FROM departments ORDER BY name"
    )
    assert columns == ["name"] and rows == [("Finance",), ("HR",), ("IT",)]
    with pytest.raises(ValueError, match="Only SELECT"):
        dbapi.run_select(db_path, "DELETE FROM employees")
