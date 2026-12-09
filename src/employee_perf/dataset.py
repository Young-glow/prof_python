"""Synthetic employee dataset used for the performance experiments.

The domain is the same as in laboratory work 1: an employee has a name,
a position, a department and a salary. ``years`` (work experience) is used by
the payroll forecast.
"""

from __future__ import annotations

import csv
import random
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

DEPARTMENTS: tuple[str, ...] = (
    "IT",
    "Finance",
    "HR",
    "Sales",
    "Marketing",
    "Logistics",
    "Support",
    "Legal",
    "Security",
    "Production",
    "Research",
    "Procurement",
)

POSITIONS: tuple[str, ...] = (
    "Junior Developer",
    "Developer",
    "Senior Developer",
    "Team Lead",
    "Accountant",
    "Analyst",
    "Manager",
    "Recruiter",
    "Engineer",
    "Specialist",
    "Consultant",
    "Director",
)

FIRST_NAMES: tuple[str, ...] = (
    "Anna",
    "Oleh",
    "Iryna",
    "Dmytro",
    "Kateryna",
    "Andrii",
    "Olena",
    "Taras",
    "Sofiia",
    "Maksym",
    "Yuliia",
    "Bohdan",
)

LAST_NAMES: tuple[str, ...] = (
    "Kovalenko",
    "Shevchenko",
    "Bondar",
    "Savchenko",
    "Melnyk",
    "Tkachenko",
    "Kravets",
    "Moroz",
    "Lysenko",
    "Hnatiuk",
    "Boiko",
    "Marchenko",
)

CSV_FIELDS: tuple[str, ...] = (
    "id",
    "name",
    "position",
    "department",
    "salary",
    "years",
)


@dataclass(frozen=True, slots=True)
class EmployeeRecord:
    """One employee of the large dataset."""

    id: int
    name: str
    position: str
    department: str
    salary: float
    years: int


def generate_employees(count: int, seed: int = 42) -> list[EmployeeRecord]:
    """Create ``count`` reproducible employees (same ``seed`` -> same data)."""
    if count < 0:
        raise ValueError("count must not be negative")
    rng = random.Random(seed)
    records: list[EmployeeRecord] = []
    for index in range(1, count + 1):
        department = rng.choice(DEPARTMENTS)
        records.append(
            EmployeeRecord(
                id=index,
                name=f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}",
                position=rng.choice(POSITIONS),
                department=department,
                salary=round(rng.uniform(15_000.0, 120_000.0), 2),
                years=rng.randint(0, 30),
            )
        )
    return records


def salaries_of(records: Iterable[EmployeeRecord]) -> list[float]:
    """Salary column of the dataset."""
    return [record.salary for record in records]


def years_of(records: Iterable[EmployeeRecord]) -> list[int]:
    """Experience column of the dataset."""
    return [record.years for record in records]


def write_csv(records: Iterable[EmployeeRecord], path: Path) -> Path:
    """Write employees to one CSV file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(CSV_FIELDS)
        for record in records:
            writer.writerow(
                (
                    record.id,
                    record.name,
                    record.position,
                    record.department,
                    f"{record.salary:.2f}",
                    record.years,
                )
            )
    return path


def write_csv_parts(
    records: Sequence[EmployeeRecord], directory: Path, parts: int
) -> list[Path]:
    """Split the dataset into ``parts`` CSV files (sources for parallel import)."""
    if parts < 1:
        raise ValueError("parts must be at least 1")
    size = -(-len(records) // parts) if records else 0
    return [
        write_csv(
            records[index * size : (index + 1) * size],
            directory / f"employees_part_{index + 1:02d}.csv",
        )
        for index in range(parts)
    ]


def read_csv(path: Path) -> list[EmployeeRecord]:
    """Read employees written by :func:`write_csv`."""
    with path.open(encoding="utf-8", newline="") as file:
        return [
            EmployeeRecord(
                id=int(row["id"]),
                name=row["name"],
                position=row["position"],
                department=row["department"],
                salary=float(row["salary"]),
                years=int(row["years"]),
            )
            for row in csv.DictReader(file)
        ]
