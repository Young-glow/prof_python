"""Plain Python DB-API (sqlite3) access without the ORM."""

from __future__ import annotations

import sqlite3
from pathlib import Path

Row = tuple[int, str, str, float]

FIND_BY_DEPARTMENT_SQL = """
    SELECT employees.id, employees.name, employees.position, employees.salary
    FROM employees
    JOIN departments ON employees.department_id = departments.id
    WHERE departments.name = ?
    ORDER BY employees.salary DESC
"""


def find_employees_by_department(database_path: Path, department: str) -> list[Row]:
    """Parameterized query: the value is passed separately, never formatted in."""
    with sqlite3.connect(database_path) as connection:
        cursor = connection.cursor()
        cursor.execute(FIND_BY_DEPARTMENT_SQL, (department,))
        rows: list[Row] = cursor.fetchall()
        cursor.close()
    connection.close()
    return rows


def find_employees_unsafe(database_path: Path, department: str) -> list[Row]:
    """ANTI-PATTERN for the SQL injection demonstration only. Do not use."""
    query = FIND_BY_DEPARTMENT_SQL.replace("?", f"'{department}'")
    with sqlite3.connect(database_path) as connection:
        rows: list[Row] = connection.execute(query).fetchall()
    connection.close()
    return rows


def run_select(
    database_path: Path, sql: str
) -> tuple[list[str], list[tuple[object, ...]]]:
    """Execute one read-only SELECT and return column names and rows."""
    if not sql.lstrip().lower().startswith(("select", "with", "pragma")):
        raise ValueError("Only SELECT / WITH / PRAGMA statements are allowed")
    uri = f"file:{Path(database_path).as_posix()}?mode=ro"
    with sqlite3.connect(uri, uri=True) as connection:
        cursor = connection.execute(sql)
        columns = [description[0] for description in cursor.description or ()]
        rows = cursor.fetchall()
    connection.close()
    return columns, rows
