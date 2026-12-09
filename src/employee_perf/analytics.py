"""Baseline implementation: payroll analytics written with plain Python loops.

These functions are the reference ("baseline") for every optimization of the
laboratory work: threads, processes, NumPy and caching must return the same
results, only faster.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import cache

from employee_perf.dataset import EmployeeRecord

ESV_RATE = 0.22  # single social contribution paid by the employer
MONTHLY_INDEXATION = 0.005  # +0.5 % salary indexation every month
ANNUAL_RAISE = 0.03  # +3 % raise at the end of each year
SENIORITY_STEP = 0.01  # +1 % bonus for every year of experience
SENIORITY_LIMIT = 25  # the bonus stops growing after 25 years
DEFAULT_MONTHS = 60  # 5-year forecast


@dataclass(frozen=True, slots=True)
class SalaryStatistics:
    """Salary statistics of a group of employees."""

    count: int
    average: float
    minimum: float
    maximum: float
    std: float
    payroll: float


@dataclass(frozen=True, slots=True)
class DepartmentSummary:
    """Statistics of one department."""

    department: str
    employees: int
    average_salary: float
    max_salary: float
    min_salary: float
    payroll: float


@dataclass(frozen=True, slots=True)
class PayrollReport:
    """Full payroll report: the operation that is profiled and optimized."""

    statistics: SalaryStatistics
    departments: dict[str, DepartmentSummary]
    top_paid: list[EmployeeRecord]
    forecast_total: float


EMPTY_STATISTICS = SalaryStatistics(0, 0.0, 0.0, 0.0, 0.0, 0.0)


def payroll_python(records: Iterable[EmployeeRecord]) -> float:
    """Total monthly payroll fund."""
    total = 0.0
    for record in records:
        total += record.salary
    return total


def salary_statistics_python(salaries: Sequence[float]) -> SalaryStatistics:
    """Average, minimum, maximum, standard deviation and payroll in two loops."""
    count = len(salaries)
    if count == 0:
        return EMPTY_STATISTICS
    total = 0.0
    minimum = maximum = salaries[0]
    for salary in salaries:
        total += salary
        minimum = min(minimum, salary)
        maximum = max(maximum, salary)
    average = total / count
    squares = 0.0
    for salary in salaries:
        squares += (salary - average) ** 2
    return SalaryStatistics(
        count=count,
        average=average,
        minimum=minimum,
        maximum=maximum,
        std=math.sqrt(squares / count),
        payroll=total,
    )


def department_statistics_python(
    records: Iterable[EmployeeRecord],
) -> dict[str, DepartmentSummary]:
    """Group employees by department and aggregate salaries (one pass)."""
    groups: dict[str, list[float]] = {}
    for record in records:
        groups.setdefault(record.department, []).append(record.salary)
    summaries: dict[str, DepartmentSummary] = {}
    for department in sorted(groups):
        salaries = groups[department]
        total = 0.0
        maximum = minimum = salaries[0]
        for salary in salaries:
            total += salary
            maximum = max(maximum, salary)
            minimum = min(minimum, salary)
        summaries[department] = DepartmentSummary(
            department=department,
            employees=len(salaries),
            average_salary=total / len(salaries),
            max_salary=maximum,
            min_salary=minimum,
            payroll=total,
        )
    return summaries


def rank_employees_python(
    records: Sequence[EmployeeRecord], top: int = 10
) -> list[EmployeeRecord]:
    """Rating: the best paid employees (ties are resolved by id)."""
    return sorted(records, key=lambda record: (-record.salary, record.id))[:top]


@cache
def indexation_factors(months: int) -> tuple[float, ...]:
    """Monthly growth factors of a salary; the same for every employee.

    ``@cache`` stores the tuple after the first call, so 100 000 forecasts do
    not rebuild it 100 000 times.
    """
    factors = []
    for month in range(months):
        factor = 1.0 + MONTHLY_INDEXATION
        if month % 12 == 11:
            factor *= 1.0 + ANNUAL_RAISE
        factors.append(factor)
    return tuple(factors)


def forecast_employee_cost(
    salary: float, years: int, months: int = DEFAULT_MONTHS
) -> float:
    """Employer cost of one employee for ``months`` months.

    Every month the salary is indexed, the seniority bonus is added and the
    22 % social contribution is charged. This is the CPU-bound part of the
    report: ``months`` floating-point iterations per employee.
    """
    factors = indexation_factors(months)
    current = salary
    seniority = years
    total = 0.0
    for month in range(months):
        current *= factors[month]
        if month % 12 == 11:
            seniority += 1
        bonus = min(seniority, SENIORITY_LIMIT) * SENIORITY_STEP
        total += current * (1.0 + bonus) * (1.0 + ESV_RATE)
    return total


def forecast_costs_python(
    salaries: Sequence[float], years: Sequence[int], months: int = DEFAULT_MONTHS
) -> list[float]:
    """Sequential forecast for every employee (baseline of the bottleneck)."""
    return [
        forecast_employee_cost(salary, experience, months)
        for salary, experience in zip(salaries, years, strict=True)
    ]


def build_payroll_report(
    records: Sequence[EmployeeRecord], months: int = DEFAULT_MONTHS, top: int = 10
) -> PayrollReport:
    """Baseline payroll report: statistics, departments, rating and forecast."""
    salaries = [record.salary for record in records]
    years = [record.years for record in records]
    forecast = forecast_costs_python(salaries, years, months)
    forecast_total = 0.0
    for value in forecast:
        forecast_total += value
    return PayrollReport(
        statistics=salary_statistics_python(salaries),
        departments=department_statistics_python(records),
        top_paid=rank_employees_python(records, top),
        forecast_total=forecast_total,
    )
