"""Baseline analytics and its NumPy version must give the same results."""

from __future__ import annotations

import statistics as stats
from pathlib import Path

import numpy as np
import pytest

from employee_perf.analytics import (
    EMPTY_STATISTICS,
    build_payroll_report,
    department_statistics_python,
    forecast_costs_python,
    forecast_employee_cost,
    indexation_factors,
    payroll_python,
    rank_employees_python,
    salary_statistics_python,
)
from employee_perf.dataset import (
    EmployeeRecord,
    generate_employees,
    read_csv,
    salaries_of,
    write_csv_parts,
    years_of,
)
from employee_perf.experiments import departments_close, reports_close, statistics_close
from employee_perf.vectorized import (
    build_payroll_report_numpy,
    department_statistics_numpy,
    forecast_costs_numpy,
    payroll_numpy,
    rank_employees_numpy,
    salary_statistics_numpy,
    to_arrays,
)


def test_generate_is_reproducible() -> None:
    assert generate_employees(50, seed=1) == generate_employees(50, seed=1)
    assert generate_employees(50, seed=1) != generate_employees(50, seed=2)
    assert generate_employees(0) == []
    with pytest.raises(ValueError):
        generate_employees(-1)


def test_generated_values_are_valid(records: list[EmployeeRecord]) -> None:
    assert [r.id for r in records] == list(range(1, len(records) + 1))
    assert all(15_000 <= r.salary <= 120_000 and 0 <= r.years <= 30 for r in records)


def test_csv_parts_round_trip(records: list[EmployeeRecord], tmp_path: Path) -> None:
    paths = write_csv_parts(records, tmp_path, parts=3)
    assert [p.name for p in paths] == [
        "employees_part_01.csv",
        "employees_part_02.csv",
        "employees_part_03.csv",
    ]
    loaded = [record for path in paths for record in read_csv(path)]
    assert loaded == records
    with pytest.raises(ValueError):
        write_csv_parts(records, tmp_path, parts=0)


def test_salary_statistics_known_values(team: list[EmployeeRecord]) -> None:
    salaries = salaries_of(team)
    result = salary_statistics_python(salaries)
    assert result.count == 6
    assert result.payroll == pytest.approx(328_000.0)
    assert result.average == pytest.approx(stats.fmean(salaries))
    assert (result.minimum, result.maximum) == (31_000.0, 68_000.0)
    assert result.std == pytest.approx(stats.pstdev(salaries))
    assert payroll_python(team) == payroll_numpy(salaries) == pytest.approx(328_000.0)


def test_empty_statistics() -> None:
    assert salary_statistics_python([]) == EMPTY_STATISTICS
    assert salary_statistics_numpy([]) == EMPTY_STATISTICS
    assert department_statistics_numpy(to_arrays([])) == {}


def test_numpy_statistics_match_python(records: list[EmployeeRecord]) -> None:
    python = salary_statistics_python(salaries_of(records))
    numpy = salary_statistics_numpy(salaries_of(records))
    assert numpy.average == pytest.approx(python.average)
    assert numpy.std == pytest.approx(python.std)
    assert statistics_close(python, numpy)


def test_department_statistics(team: list[EmployeeRecord]) -> None:
    python = department_statistics_python(team)
    assert list(python) == ["Finance", "HR", "IT"]
    it = python["IT"]
    assert (it.employees, it.payroll, it.max_salary, it.min_salary) == (
        3,
        181_000.0,
        68_000.0,
        52_000.0,
    )
    assert departments_close(python, department_statistics_numpy(to_arrays(team)))


def test_department_statistics_large(records: list[EmployeeRecord]) -> None:
    arrays = to_arrays(records)
    assert departments_close(
        department_statistics_python(records), department_statistics_numpy(arrays)
    )


def test_rating_ties_are_resolved_by_id(team: list[EmployeeRecord]) -> None:
    top = rank_employees_python(team, top=3)
    assert [r.id for r in top] == [2, 6, 3]
    assert rank_employees_numpy(to_arrays(team), top=3).tolist() == [2, 6, 3]


def test_rating_large(records: list[EmployeeRecord]) -> None:
    python = [r.id for r in rank_employees_python(records, top=25)]
    assert rank_employees_numpy(to_arrays(records), top=25).tolist() == python


def test_indexation_factors_are_cached() -> None:
    indexation_factors.cache_clear()
    first = indexation_factors(24)
    second = indexation_factors(24)
    assert first is second
    info = indexation_factors.cache_info()
    assert (info.hits, info.misses) == (1, 1)
    assert len(first) == 24
    assert first[0] == pytest.approx(1.005)
    assert first[11] == pytest.approx(1.005 * 1.03)


def test_forecast_one_month() -> None:
    assert forecast_employee_cost(10_000.0, 4, months=1) == pytest.approx(
        10_000.0 * 1.005 * 1.04 * 1.22
    )
    assert forecast_employee_cost(10_000.0, 4, months=0) == 0.0


def test_seniority_bonus_is_limited() -> None:
    capped = forecast_employee_cost(10_000.0, 25, months=12)
    assert forecast_employee_cost(10_000.0, 40, months=12) == pytest.approx(capped)
    assert forecast_employee_cost(10_000.0, 5, months=12) < capped


def test_numpy_forecast_matches_python(records: list[EmployeeRecord]) -> None:
    salaries, years = salaries_of(records), years_of(records)
    python = forecast_costs_python(salaries, years, months=36)
    numpy = forecast_costs_numpy(salaries, years, months=36)
    assert numpy.shape == (len(records),)
    np.testing.assert_allclose(numpy, python, rtol=1e-12)
    with pytest.raises(ValueError):
        forecast_costs_numpy([1.0, 2.0], [1])


def test_reports_are_equal(records: list[EmployeeRecord]) -> None:
    baseline = build_payroll_report(records, months=24)
    optimized = build_payroll_report_numpy(records, to_arrays(records), months=24)
    assert reports_close(baseline, optimized)
    assert baseline.top_paid == optimized.top_paid
    assert baseline.statistics.count == len(records)
