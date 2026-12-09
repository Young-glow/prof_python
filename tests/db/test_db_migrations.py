"""Integration tests: Alembic migrations upgrade / downgrade on a test database."""

import sqlite3
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.util.exc import CommandError
from sqlalchemy import inspect

from employee_db.database import make_engine

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def alembic_config(db_path: Path) -> Config:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    config.attributes["configure_logger"] = False
    return config


def columns(db_path: Path, table: str) -> list[str]:
    engine = make_engine(f"sqlite:///{db_path.as_posix()}")
    try:
        return [c["name"] for c in inspect(engine).get_columns(table)]
    finally:
        engine.dispose()


def test_upgrade_and_downgrade(alembic_config: Config, db_path: Path,
                               monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EMPLOYEE_DB_URL", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    command.upgrade(alembic_config, "0001")
    assert "hire_date" not in columns(db_path, "employees")

    command.upgrade(alembic_config, "head")
    assert columns(db_path, "employees")[-1] == "hire_date"
    command.check(alembic_config)  # ORM models and migrations are in sync

    with sqlite3.connect(db_path) as connection:  # constraints survived ALTER TABLE
        connection.execute("INSERT INTO departments (name) VALUES ('IT')")
        with pytest.raises(sqlite3.IntegrityError, match="ck_employee_salary"):
            connection.execute(
                "INSERT INTO employees (name, position, salary, department_id) "
                "VALUES ('A', 'B', -1, 1)")
    connection.close()

    command.downgrade(alembic_config, "-1")
    assert "hire_date" not in columns(db_path, "employees")
    command.downgrade(alembic_config, "base")
    engine = make_engine(f"sqlite:///{db_path.as_posix()}")
    assert inspect(engine).get_table_names() == ["alembic_version"]
    engine.dispose()


def test_unknown_revision(alembic_config: Config) -> None:
    with pytest.raises(CommandError):
        command.upgrade(alembic_config, "9999")
