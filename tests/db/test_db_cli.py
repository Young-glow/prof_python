"""Integration tests: the employee-db command line application."""

from pathlib import Path

import pytest
from sqlalchemy import Engine

from employee_db.main import main

pytestmark = pytest.mark.integration


def test_database_without_tables(tmp_path: Path,
                                 capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--db", str(tmp_path / "empty.db"), "stats"]) == 1
    assert "alembic upgrade head" in capsys.readouterr().err


def test_demo_scenario(db_path: Path, engine: Engine,
                       capsys: pytest.CaptureFixture[str]) -> None:
    engine.dispose()
    assert main(["--db", str(db_path), "demo"]) == 0
    out = capsys.readouterr().out
    assert "departments=4, employees=8" in out
    assert "rejected: UNIQUE constraint failed: departments.name" in out
    assert "rejected: CHECK constraint failed: ck_employee_salary" in out
    assert "rejected: FOREIGN KEY constraint failed" in out
    assert "rolled back: Employee 999 not found" in out
    assert "Anna is still in: IT" in out
    assert "IT payroll after rollback:" in out


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (["list", "--department", "IT"], "Iryna Bondar"),
        (["list", "--sort", "salary", "--desc", "--limit", "1"], "Iryna Bondar"),
        (["stats"], "payroll=260 000.00"),
        (["dbapi", "Finance"], "f-string (unsafe) -> 5 rows leaked"),
        (["sql", "SELECT COUNT(*) AS n FROM employees"], "(1 rows)"),
    ],
    ids=["by-department", "top-salary", "stats", "dbapi", "sql"],
)
def test_commands(db_path: Path, seeded: dict[str, object], engine: Engine,
                  capsys: pytest.CaptureFixture[str], args: list[str],
                  expected: str) -> None:
    assert main(["--db", str(db_path), *args]) == 0
    assert expected in capsys.readouterr().out
