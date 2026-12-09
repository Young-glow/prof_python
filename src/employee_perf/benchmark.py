"""Small benchmark framework: repeated measurements, speedup, CSV and tables."""

from __future__ import annotations

import csv
import statistics
import timeit
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from time import perf_counter
from typing import Any

CSV_COLUMNS: tuple[str, ...] = (
    "experiment",
    "method",
    "dataset",
    "workers",
    "runs",
    "mean_s",
    "median_s",
    "stdev_s",
    "peak_mb",
    "speedup",
)


@dataclass(slots=True)
class BenchmarkResult:
    """Repeated measurements of one implementation on one dataset."""

    experiment: str
    method: str
    dataset: int
    workers: int | None
    runs: list[float]
    peak_mb: float | None = None
    speedup: float = 1.0
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def mean(self) -> float:
        return statistics.fmean(self.runs)

    @property
    def median(self) -> float:
        return statistics.median(self.runs)

    @property
    def stdev(self) -> float:
        return statistics.stdev(self.runs) if len(self.runs) > 1 else 0.0


def measure(
    function: Callable[..., Any], *args: Any, repeats: int = 5, warmup: int = 0
) -> tuple[list[float], Any]:
    """Run ``function`` ``repeats`` times with ``perf_counter``.

    Returns every run time and the result of the last run (to check it).
    """
    if repeats < 1:
        raise ValueError("repeats must be at least 1")
    for _ in range(warmup):
        function(*args)
    times: list[float] = []
    result: Any = None
    for _ in range(repeats):
        start = perf_counter()
        result = function(*args)
        times.append(perf_counter() - start)
    return times, result


def time_per_call(function: Callable[[], Any], number: int = 1000) -> float:
    """Average time of one call of a small function measured with ``timeit``."""
    if number < 1:
        raise ValueError("number must be at least 1")
    return timeit.timeit(function, number=number) / number


def speedup(baseline: float, optimized: float) -> float:
    """Speedup = baseline time / optimized time."""
    if baseline <= 0 or optimized <= 0:
        raise ValueError("times must be positive")
    return baseline / optimized


def apply_speedups(results: Sequence[BenchmarkResult], baseline_method: str) -> None:
    """Fill ``speedup`` of every result relative to the baseline of its group.

    A group is (experiment, dataset): every method is compared with the
    baseline measured on the same data.
    """
    baselines = {
        (result.experiment, result.dataset): result.mean
        for result in results
        if result.method == baseline_method
    }
    for result in results:
        base = baselines.get((result.experiment, result.dataset))
        if base is not None:
            result.speedup = speedup(base, result.mean)


def save_csv(results: Iterable[BenchmarkResult], path: Path) -> Path:
    """Save the results table to CSV (one row per method and dataset)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(CSV_COLUMNS)
        for result in results:
            writer.writerow(
                (
                    result.experiment,
                    result.method,
                    result.dataset,
                    "" if result.workers is None else result.workers,
                    " ".join(f"{run:.6f}" for run in result.runs),
                    f"{result.mean:.6f}",
                    f"{result.median:.6f}",
                    f"{result.stdev:.6f}",
                    "" if result.peak_mb is None else f"{result.peak_mb:.2f}",
                    f"{result.speedup:.2f}",
                )
            )
    return path


def load_csv(path: Path) -> list[BenchmarkResult]:
    """Read a table written by :func:`save_csv` (for charts and reports)."""
    with path.open(encoding="utf-8", newline="") as file:
        return [
            BenchmarkResult(
                experiment=row["experiment"],
                method=row["method"],
                dataset=int(row["dataset"]),
                workers=int(row["workers"]) if row["workers"] else None,
                runs=[float(run) for run in row["runs"].split()],
                peak_mb=float(row["peak_mb"]) if row["peak_mb"] else None,
                speedup=float(row["speedup"]),
            )
            for row in csv.DictReader(file)
        ]


def format_seconds(value: float) -> str:
    """4 decimals for normal times, scientific notation for microseconds."""
    return f"{value:.4f}" if value >= 0.001 else f"{value:.2e}"


def format_table(results: Sequence[BenchmarkResult], show_runs: bool = True) -> str:
    """Text table: dataset, method, workers, runs, mean, peak memory, speedup."""
    max_runs = max((len(result.runs) for result in results), default=0)
    show_peak = any(result.peak_mb is not None for result in results)
    header = f"{'Dataset':>9}  {'Method':<24}{'Workers':>7}"
    if show_runs:
        header += "".join(f"{'Run ' + str(i + 1):>10}" for i in range(max_runs))
    header += f"{'Mean, s':>10}"
    if show_peak:
        header += f"{'Peak, MB':>10}"
    header += f"{'Speedup':>11}"
    lines = [header, "-" * len(header)]
    for result in results:
        workers = "-" if result.workers is None else str(result.workers)
        line = f"{result.dataset:>9,}  {result.method:<24}{workers:>7}"
        if show_runs:
            line += "".join(f"{format_seconds(run):>10}" for run in result.runs)
            line += " " * 10 * (max_runs - len(result.runs))
        line += f"{format_seconds(result.mean):>10}"
        if show_peak:
            peak = "-" if result.peak_mb is None else f"{result.peak_mb:.2f}"
            line += f"{peak:>10}"
        line += f"{result.speedup:>10,.2f}x"
        lines.append(line)
    return "\n".join(lines)
