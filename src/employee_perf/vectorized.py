"""NumPy implementation: the same analytics written with vectorized operations."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from employee_perf.analytics import (
    DEFAULT_MONTHS,
    EMPTY_STATISTICS,
    ESV_RATE,
    SENIORITY_LIMIT,
    SENIORITY_STEP,
    DepartmentSummary,
    PayrollReport,
    SalaryStatistics,
    indexation_factors,
)
from employee_perf.dataset import EmployeeRecord

FloatArray = NDArray[np.float64]
IntArray = NDArray[np.int64]


@dataclass(frozen=True, slots=True)
class EmployeeArrays:
    """Columnar (structure of arrays) form of the dataset."""

    ids: IntArray
    salary: FloatArray
    years: IntArray
    department: IntArray  # department code: index in ``departments``
    departments: tuple[str, ...]


def to_arrays(records: Sequence[EmployeeRecord]) -> EmployeeArrays:
    """Convert a list of records into NumPy arrays (done once, reused)."""
    departments = tuple(sorted({record.department for record in records}))
    codes = {name: code for code, name in enumerate(departments)}
    return EmployeeArrays(
        ids=np.fromiter((r.id for r in records), dtype=np.int64, count=len(records)),
        salary=np.fromiter(
            (r.salary for r in records), dtype=np.float64, count=len(records)
        ),
        years=np.fromiter(
            (r.years for r in records), dtype=np.int64, count=len(records)
        ),
        department=np.fromiter(
            (codes[r.department] for r in records), dtype=np.int64, count=len(records)
        ),
        departments=departments,
    )


def salary_statistics_numpy(salaries: Sequence[float] | FloatArray) -> SalaryStatistics:
    """Average, minimum, maximum, std and payroll with NumPy reductions."""
    array = np.asarray(salaries, dtype=np.float64)
    if array.size == 0:
        return EMPTY_STATISTICS
    return SalaryStatistics(
        count=int(array.size),
        average=float(array.mean()),
        minimum=float(array.min()),
        maximum=float(array.max()),
        std=float(array.std()),
        payroll=float(array.sum()),
    )


def payroll_numpy(salaries: Sequence[float] | FloatArray) -> float:
    """Total payroll fund."""
    return float(np.asarray(salaries, dtype=np.float64).sum())


def department_statistics_numpy(arrays: EmployeeArrays) -> dict[str, DepartmentSummary]:
    """Group-by with ``bincount`` (count, sum) and ``reduceat`` (max, min)."""
    groups = len(arrays.departments)
    if groups == 0:
        return {}
    counts = np.bincount(arrays.department, minlength=groups)
    payroll = np.bincount(arrays.department, weights=arrays.salary, minlength=groups)
    order = np.argsort(arrays.department, kind="stable")
    sorted_salary = arrays.salary[order]
    starts = np.concatenate(([0], np.cumsum(counts)[:-1]))
    maximum = np.maximum.reduceat(sorted_salary, starts)
    minimum = np.minimum.reduceat(sorted_salary, starts)
    return {
        name: DepartmentSummary(
            department=name,
            employees=int(counts[code]),
            average_salary=float(payroll[code] / counts[code]),
            max_salary=float(maximum[code]),
            min_salary=float(minimum[code]),
            payroll=float(payroll[code]),
        )
        for code, name in enumerate(arrays.departments)
    }


def top_positions_numpy(arrays: EmployeeArrays, top: int = 10) -> IntArray:
    """Positions of the best paid employees; ties are resolved by id."""
    order: IntArray = np.lexsort((arrays.ids, -arrays.salary))
    return order[:top]


def rank_employees_numpy(arrays: EmployeeArrays, top: int = 10) -> IntArray:
    """Ids of the best paid employees (the same order as the baseline)."""
    return arrays.ids[top_positions_numpy(arrays, top)]


def forecast_costs_numpy(
    salaries: Sequence[float] | FloatArray,
    years: Sequence[int] | IntArray,
    months: int = DEFAULT_MONTHS,
) -> FloatArray:
    """Vectorized forecast: one loop over months, all employees at once."""
    current = np.array(salaries, dtype=np.float64)
    seniority = np.array(years, dtype=np.int64)
    if current.shape != seniority.shape:
        raise ValueError("salaries and years must have the same length")
    total = np.zeros_like(current)
    for month, factor in enumerate(indexation_factors(months)):
        current *= factor
        if month % 12 == 11:
            seniority += 1
        bonus = np.minimum(seniority, SENIORITY_LIMIT) * SENIORITY_STEP
        total += current * (1.0 + bonus) * (1.0 + ESV_RATE)
    return total


def build_payroll_report_numpy(
    records: Sequence[EmployeeRecord],
    arrays: EmployeeArrays,
    months: int = DEFAULT_MONTHS,
    top: int = 10,
) -> PayrollReport:
    """Optimized payroll report: the same result as the baseline report."""
    return PayrollReport(
        statistics=salary_statistics_numpy(arrays.salary),
        departments=department_statistics_numpy(arrays),
        top_paid=[records[int(i)] for i in top_positions_numpy(arrays, top)],
        forecast_total=float(
            forecast_costs_numpy(arrays.salary, arrays.years, months).sum()
        ),
    )
