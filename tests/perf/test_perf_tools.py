"""Benchmark framework, cProfile and tracemalloc helpers."""

from __future__ import annotations

import csv
import tracemalloc
from pathlib import Path

import pytest

from employee_perf.analytics import build_payroll_report
from employee_perf.benchmark import (
    BenchmarkResult,
    apply_speedups,
    format_seconds,
    format_table,
    load_csv,
    measure,
    save_csv,
    speedup,
    time_per_call,
)
from employee_perf.dataset import EmployeeRecord
from employee_perf.profiling import ProfileReport, measure_memory, profile_call


def test_measure_repeats_and_warmup() -> None:
    calls: list[int] = []
    times, result = measure(lambda: calls.append(1) or len(calls), repeats=3, warmup=2)
    assert len(times) == 3 and all(t >= 0 for t in times)
    assert result == 5 and len(calls) == 5
    with pytest.raises(ValueError):
        measure(lambda: None, repeats=0)


def test_time_per_call() -> None:
    assert 0 < time_per_call(lambda: sum(range(100)), number=50) < 0.01
    with pytest.raises(ValueError):
        time_per_call(lambda: None, number=0)


def test_format_seconds() -> None:
    assert format_seconds(1.23456) == "1.2346"
    assert format_seconds(0.0000123) == "1.23e-05"


def test_speedup() -> None:
    assert speedup(8.0, 2.0) == 4.0
    assert speedup(1.0, 2.0) == 0.5
    with pytest.raises(ValueError):
        speedup(1.0, 0.0)


def _results() -> list[BenchmarkResult]:
    return [
        BenchmarkResult("forecast", "Sequential", 100, 1, [4.0, 4.2, 3.8]),
        BenchmarkResult("forecast", "Processes", 100, 4, [1.0, 1.0, 1.0], peak_mb=1.5),
        BenchmarkResult("forecast", "Threads", 200, 4, [3.0]),
    ]


def test_result_statistics_and_speedups() -> None:
    results = _results()
    assert results[0].mean == pytest.approx(4.0)
    assert results[0].median == pytest.approx(4.0)
    assert results[0].stdev == pytest.approx(0.2)
    assert results[2].stdev == 0.0
    apply_speedups(results, "Sequential")
    assert results[0].speedup == pytest.approx(1.0)
    assert results[1].speedup == pytest.approx(4.0)
    assert results[2].speedup == 1.0  # no baseline for 200 rows


def test_csv_and_table(tmp_path: Path) -> None:
    results = _results()
    apply_speedups(results, "Sequential")
    path = save_csv(results, tmp_path / "out" / "forecast.csv")
    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    assert [row["method"] for row in rows] == ["Sequential", "Processes", "Threads"]
    assert rows[1]["speedup"] == "4.00" and rows[1]["peak_mb"] == "1.50"
    assert rows[0]["peak_mb"] == "" and rows[0]["runs"].count(" ") == 2
    loaded = load_csv(path)
    assert [(r.method, r.workers, r.runs, r.peak_mb) for r in loaded] == [
        (r.method, r.workers, r.runs, r.peak_mb) for r in results
    ]
    assert loaded[1].speedup == pytest.approx(4.0)
    table = format_table(results)
    assert "Run 3" in table and "4.00x" in table and "Peak, MB" in table
    assert "Run" not in format_table(results, show_runs=False)
    assert "Peak" not in format_table(results[2:])


def test_profile_finds_forecast_bottleneck(
    records: list[EmployeeRecord], tmp_path: Path
) -> None:
    output = tmp_path / "report.prof"
    report_value, report = profile_call(
        build_payroll_report, records, 24, output=output
    )
    assert output.exists()
    assert report_value.statistics.count == len(records)
    bottleneck = report.bottleneck(ignore=("{built-in",))
    assert "forecast_employee_cost" in bottleneck.function
    assert bottleneck.ncalls == len(records)
    assert 0.5 < report.share(bottleneck) <= 1.0
    assert bottleneck.percall == pytest.approx(bottleneck.tottime / len(records))
    assert "ncalls" in report.text and "cumtime" in report.text


def test_empty_profile_report() -> None:
    report = ProfileReport(0.0, [], "")
    with pytest.raises(ValueError):
        report.bottleneck()


def test_measure_memory() -> None:
    value, report = measure_memory(lambda: [float(i) for i in range(100_000)])
    assert len(value) == 100_000
    assert report.peak_mb >= report.current_mb > 2.0
    assert report.top_lines and "test_perf_tools.py" in report.top_lines[0]
    assert not tracemalloc.is_tracing()


def test_measure_memory_keeps_running_trace() -> None:
    tracemalloc.start()
    try:
        measure_memory(lambda: list(range(1000)))
        assert tracemalloc.is_tracing()
    finally:
        tracemalloc.stop()
