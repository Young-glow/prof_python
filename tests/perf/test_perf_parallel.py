"""Threads, processes, synchronization and the race condition demo."""

from __future__ import annotations

import pytest

from employee_perf.analytics import department_statistics_python, forecast_costs_python
from employee_perf.dataset import EmployeeRecord, salaries_of, years_of
from employee_perf.parallel import (
    PayrollFund,
    department_payroll_processes,
    department_payroll_threads,
    forecast_batch,
    forecast_processes,
    forecast_threads,
    run_raise_demo,
    split_batches,
)


def test_split_batches_keeps_order() -> None:
    batches = split_batches([1.0, 2.0, 3.0, 4.0, 5.0], [1, 2, 3, 4, 5], 12, 2)
    assert batches == [([1.0, 2.0, 3.0], [1, 2, 3], 12), ([4.0, 5.0], [4, 5], 12)]
    assert split_batches([], [], 12, 4) == []
    assert forecast_batch(batches[1]) == forecast_costs_python([4.0, 5.0], [4, 5], 12)


@pytest.mark.parametrize(
    ("salaries", "years", "batches"),
    [([1.0], [1, 2], 2), ([1.0], [1], 0)],
    ids=["length-mismatch", "zero-batches"],
)
def test_split_batches_errors(
    salaries: list[float], years: list[int], batches: int
) -> None:
    with pytest.raises(ValueError):
        split_batches(salaries, years, 12, batches)


@pytest.mark.parametrize("workers", [1, 2, 3])
def test_thread_forecast_equals_sequential(
    records: list[EmployeeRecord], workers: int
) -> None:
    salaries, years = salaries_of(records), years_of(records)
    expected = forecast_costs_python(salaries, years, 24)
    assert forecast_threads(salaries, years, 24, workers) == expected


@pytest.mark.parametrize("workers", [1, 2])
def test_process_forecast_equals_sequential(
    records: list[EmployeeRecord], workers: int
) -> None:
    salaries, years = salaries_of(records), years_of(records)
    expected = forecast_costs_python(salaries, years, 24)
    assert forecast_processes(salaries, years, 24, workers) == expected


@pytest.mark.parametrize(
    "call",
    [
        lambda: forecast_threads([1.0], [1], 12, 0),
        lambda: forecast_processes([1.0], [1], 12, 0),
        lambda: department_payroll_threads([], 0),
        lambda: department_payroll_processes([], 0),
        lambda: run_raise_demo(threads=0),
    ],
    ids=["threads", "processes", "thread-objects", "process-objects", "race"],
)
def test_workers_must_be_positive(call: object) -> None:
    with pytest.raises(ValueError, match="workers"):
        call()  # type: ignore[operator]


def test_department_payroll_with_threads(records: list[EmployeeRecord]) -> None:
    expected = department_statistics_python(records)
    accumulator = department_payroll_threads(records, workers=4)
    assert accumulator.processed == len(records)
    assert accumulator.totals.keys() == expected.keys()
    for department, summary in expected.items():
        assert accumulator.totals[department] == pytest.approx(summary.payroll)


def test_department_payroll_with_processes(records: list[EmployeeRecord]) -> None:
    expected = department_statistics_python(records)
    totals = department_payroll_processes(records, workers=2)
    assert totals.keys() == expected.keys()
    for department, summary in expected.items():
        assert totals[department] == pytest.approx(summary.payroll)


def test_race_condition_loses_updates() -> None:
    result = run_raise_demo(threads=8, operations=300, safe=False)
    assert result.actual < result.expected
    assert result.lost_updates > 0


def test_lock_prevents_race_condition() -> None:
    result = run_raise_demo(threads=8, operations=300, safe=True)
    assert result.actual == result.expected == 8 * 300 * 100.0
    assert result.lost_updates == 0


def test_payroll_fund_single_thread() -> None:
    fund = PayrollFund()
    fund.add_safe(10.0)
    fund.add_unsafe(5.0)
    assert fund.total == 15.0
