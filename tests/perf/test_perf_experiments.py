"""Experiments and command line interface on small datasets."""

from __future__ import annotations

from pathlib import Path

import pytest

from employee_perf.experiments import (
    VerificationError,
    run_cache,
    run_forecast,
    run_io,
    run_memory,
    run_profiling,
    run_statistics,
    run_workers,
    verify,
)
from employee_perf.main import main


def test_verify() -> None:
    verify(True, "ok")
    with pytest.raises(VerificationError, match="differs"):
        verify(False, "result differs")


def test_statistics_experiment() -> None:
    logged: list[str] = []
    results = run_statistics((500, 1_000), repeats=2, log=logged.append)
    assert len(results) == 12 and len(logged) == 6
    assert {r.method for r in results} == {"Python loops", "NumPy"}
    assert all(len(r.runs) == 2 and r.peak_mb is not None for r in results)
    assert all(r.speedup == 1.0 for r in results if r.method == "Python loops")


def test_forecast_experiment() -> None:
    results = run_forecast(
        (300, 600), repeats=1, workers=2, months=12, memory_limit=300
    )
    assert [r.method for r in results[:4]] == [
        "Sequential",
        "ThreadPoolExecutor",
        "ProcessPoolExecutor",
        "NumPy",
    ]
    assert [r.peak_mb is None for r in results] == [False] * 4 + [True] * 4
    assert results[2].workers == 2 and results[3].workers is None


def test_workers_experiment() -> None:
    results = run_workers(400, (1, 2), repeats=1, months=12)
    assert [(r.method, r.workers) for r in results] == [
        ("Sequential", 1),
        ("ThreadPoolExecutor", 1),
        ("ProcessPoolExecutor", 1),
        ("ThreadPoolExecutor", 2),
        ("ProcessPoolExecutor", 2),
    ]


def test_io_experiment(tmp_path: Path) -> None:
    results = run_io(
        800, parts=4, latencies=(0.0, 0.01), workers=4, repeats=2, directory=tmp_path
    )
    assert len(results) == 4
    assert len(list(tmp_path.glob("*.csv"))) == 4
    assert results[3].speedup > 1.5  # waiting for I/O overlaps in threads


def test_cache_experiment() -> None:
    demo = run_cache(3_000, repeats=2)
    methods = [r.method for r in demo.results]
    assert methods == ["No cache", "Cold cache (miss)", "Warm cache (hit)"]
    assert demo.results[2].speedup > 10
    assert demo.lines[0].startswith("cache_info: hits=")
    assert demo.lines[1].startswith("timeit, one department: cached")
    assert "version 1" in demo.lines[3] and "version 2" in demo.lines[4]


def test_memory_and_profiling() -> None:
    rows = run_memory(2_000, months=12)
    assert next(row.name for row in rows) == "list[EmployeeRecord]"
    by_name = {row.name: row for row in rows}
    assert (
        by_name["NumPy arrays (4 columns)"].current_mb
        < by_name["list[EmployeeRecord]"].current_mb
    )
    profiling = run_profiling(2_000, months=12)
    assert profiling.optimized.total_time < profiling.baseline.total_time


def test_plot_results(tmp_path: Path) -> None:
    pytest.importorskip("matplotlib")
    from employee_perf.experiments import plot_results

    forecast = run_forecast((200, 400), repeats=1, workers=2, months=6)
    workers = run_workers(200, (1, 2), repeats=1, months=6)
    paths = plot_results(forecast, workers, tmp_path)
    assert [p.name for p in paths] == ["execution_time.png", "speedup_workers.png"]
    assert all(p.stat().st_size > 1000 for p in paths)
    assert plot_results([], [], tmp_path) == []


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        (["info"], "CPU count"),
        (["profile", "--size", "1500", "--months", "12"], "bottleneck: analytics.py"),
        (["memory", "--size", "1500"], "list[EmployeeRecord]"),
        (["stats", "--sizes", "800", "--repeats", "1"], "[department statistics]"),
        (["forecast", "--sizes", "500", "--repeats", "1", "--workers", "2"], "NumPy"),
        (
            ["workers", "--size", "500", "--workers", "1", "2", "--repeats", "1"],
            "optimal:",
        ),
        (
            ["io", "--size", "400", "--parts", "2", "--latency", "0", "--repeats", "1"],
            "Sequential I/O",
        ),
        (["cache", "--size", "1000", "--repeats", "1"], "cache_info"),
        (["race", "--operations", "100"], "with Lock"),
        (["threads", "--size", "1000", "--workers", "2"], "TOTAL"),
    ],
    ids=[
        "info",
        "profile",
        "memory",
        "stats",
        "forecast",
        "workers",
        "io",
        "cache",
        "race",
        "threads",
    ],
)
def test_cli_commands(
    argv: list[str], expected: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--results", str(tmp_path), *argv]) == 0
    assert expected in capsys.readouterr().out


def test_cli_plot(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    pytest.importorskip("matplotlib")
    assert main(["--results", str(tmp_path), "plot"]) == 1
    assert "no results" in capsys.readouterr().out
    argv = ["--results", str(tmp_path)]
    main([*argv, "forecast", "--sizes", "300", "--repeats", "1", "--workers", "2"])
    main([*argv, "workers", "--size", "300", "--workers", "1", "2", "--repeats", "1"])
    assert main([*argv, "plot"]) == 0
    assert capsys.readouterr().out.count("chart saved") == 2


@pytest.mark.slow
def test_cli_all_quick(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    pytest.importorskip("matplotlib")
    assert main(["--results", str(tmp_path), "all", "--quick"]) == 0
    out = capsys.readouterr().out
    assert "chart saved" in out
    names = {p.name for p in tmp_path.iterdir()}
    assert {
        "statistics.csv",
        "forecast.csv",
        "workers.csv",
        "io_import.csv",
        "cache.csv",
    } <= names
    assert {"execution_time.png", "speedup_workers.png", "payroll_report.prof"} <= names
