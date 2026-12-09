"""Fixtures of the performance tests (laboratory work 9)."""

from __future__ import annotations

import pytest

from employee_perf.dataset import EmployeeRecord, generate_employees


@pytest.fixture(scope="session")
def records() -> list[EmployeeRecord]:
    """A small but varied dataset: fast enough for unit tests."""
    return generate_employees(2_000, seed=7)


@pytest.fixture()
def team() -> list[EmployeeRecord]:
    """Hand-made dataset with known statistics."""
    return [
        EmployeeRecord(1, "Anna Kovalenko", "Developer", "IT", 52_000.0, 3),
        EmployeeRecord(2, "Iryna Bondar", "Team Lead", "IT", 68_000.0, 9),
        EmployeeRecord(3, "Dmytro Savchenko", "Engineer", "IT", 61_000.0, 5),
        EmployeeRecord(4, "Oleh Shevchenko", "Accountant", "Finance", 31_000.0, 2),
        EmployeeRecord(5, "Kateryna Melnyk", "Analyst", "Finance", 48_000.0, 30),
        EmployeeRecord(6, "Olena Kravets", "Recruiter", "HR", 68_000.0, 0),
    ]
