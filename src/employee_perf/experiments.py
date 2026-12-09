"""Experiments of laboratory work 9: every optimization against the baseline."""

from __future__ import annotations

import math
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from functools import lru_cache, partial
from pathlib import Path
from time import perf_counter
from typing import Any

import numpy as np

from employee_perf.analytics import (
    DEFAULT_MONTHS,
    DepartmentSummary,
    PayrollReport,
    SalaryStatistics,
    build_payroll_report,
    department_statistics_python,
    forecast_costs_python,
    rank_employees_python,
    salary_statistics_python,
)
from employee_perf.benchmark import (
    BenchmarkResult,
    apply_speedups,
    measure,
    time_per_call,
)
from employee_perf.caching import EmployeeStore
from employee_perf.dataset import (
    DEPARTMENTS,
    EmployeeRecord,
    generate_employees,
    salaries_of,
    write_csv_parts,
    years_of,
)
from employee_perf.io_import import ImportProgress, import_sequential, import_threads
from employee_perf.parallel import forecast_processes, forecast_threads
from employee_perf.profiling import ProfileReport, measure_memory, profile_call
from employee_perf.vectorized import (
    build_payroll_report_numpy,
    department_statistics_numpy,
    forecast_costs_numpy,
    rank_employees_numpy,
    salary_statistics_numpy,
    to_arrays,
)

STATISTICS_SIZES: tuple[int, ...] = (10_000, 100_000, 1_000_000)
FORECAST_SIZES: tuple[int, ...] = (10_000, 100_000, 300_000)
WORKERS: tuple[int, ...] = (1, 2, 4, 8)
REL_TOLERANCE = 1e-9

Log = Callable[[str], None]


class VerificationError(AssertionError):
    """An optimized implementation returned a different result."""


def verify(condition: bool, message: str) -> None:
    if not condition:
        raise VerificationError(message)


def _silent(_: str) -> None:
    return None


@lru_cache(maxsize=4)
def dataset(size: int) -> tuple[EmployeeRecord, ...]:
    """The same generated dataset is reused by every experiment of one size."""
    return tuple(generate_employees(size))


def statistics_close(a: SalaryStatistics, b: SalaryStatistics) -> bool:
    """Floating-point results are compared with a tolerance, not with ==."""
    return a.count == b.count and all(
        math.isclose(getattr(a, name), getattr(b, name), rel_tol=REL_TOLERANCE)
        for name in ("average", "minimum", "maximum", "std", "payroll")
    )


def departments_close(
    a: dict[str, DepartmentSummary], b: dict[str, DepartmentSummary]
) -> bool:
    return a.keys() == b.keys() and all(
        a[k].employees == b[k].employees
        and a[k].max_salary == b[k].max_salary
        and a[k].min_salary == b[k].min_salary
        and math.isclose(a[k].payroll, b[k].payroll, rel_tol=REL_TOLERANCE)
        and math.isclose(
            a[k].average_salary, b[k].average_salary, rel_tol=REL_TOLERANCE
        )
        for k in a
    )


def reports_close(a: PayrollReport, b: PayrollReport) -> bool:
    return (
        statistics_close(a.statistics, b.statistics)
        and departments_close(a.departments, b.departments)
        and a.top_paid == b.top_paid
        and math.isclose(a.forecast_total, b.forecast_total, rel_tol=REL_TOLERANCE)
    )


def _peak(function: Callable[..., Any], *args: Any) -> float:
    _, report = measure_memory(function, *args)
    return report.peak_mb


# --- profiling ---------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ProfilingResult:
    size: int
    baseline: ProfileReport
    optimized: ProfileReport


def run_profiling(
    size: int = 100_000, months: int = DEFAULT_MONTHS, output: Path | None = None
) -> ProfilingResult:
    """cProfile of the payroll report before and after the optimization."""
    records = list(dataset(size))
    baseline_result, baseline = profile_call(
        build_payroll_report, records, months, output=output
    )
    arrays = to_arrays(records)
    optimized_result, optimized = profile_call(
        build_payroll_report_numpy, records, arrays, months
    )
    verify(
        reports_close(baseline_result, optimized_result),
        "NumPy report differs from the baseline report",
    )
    return ProfilingResult(size, baseline, optimized)


# --- memory --------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MemoryRow:
    name: str
    current_mb: float
    peak_mb: float
    top_line: str


def run_memory(size: int = 100_000, months: int = DEFAULT_MONTHS) -> list[MemoryRow]:
    """tracemalloc: memory of the dataset forms and of both forecasts."""
    records, generated = measure_memory(generate_employees, size)
    salaries, salary_list = measure_memory(salaries_of, records)
    years = years_of(records)
    arrays, array_report = measure_memory(to_arrays, records)
    _, python_forecast = measure_memory(forecast_costs_python, salaries, years, months)
    _, numpy_forecast = measure_memory(
        forecast_costs_numpy, arrays.salary, arrays.years, months
    )
    rows = [
        ("list[EmployeeRecord]", generated),
        ("list[float] salaries", salary_list),
        ("NumPy arrays (4 columns)", array_report),
        ("forecast: Python list", python_forecast),
        ("forecast: NumPy array", numpy_forecast),
    ]
    return [
        MemoryRow(name, r.current_mb, r.peak_mb, r.top_lines[0] if r.top_lines else "")
        for name, r in rows
    ]


# --- statistics: Python loops vs NumPy ---------------------------------------


def run_statistics(
    sizes: Sequence[int] = STATISTICS_SIZES, repeats: int = 5, log: Log = _silent
) -> list[BenchmarkResult]:
    """Salary statistics, department statistics and rating: loops vs NumPy."""
    results: list[BenchmarkResult] = []
    for size in sizes:
        records = list(dataset(size))
        salaries = salaries_of(records)
        arrays = to_arrays(records)
        operations: list[
            tuple[str, Callable[[], Any], Callable[[], Any], Callable[[Any, Any], bool]]
        ] = [
            (
                "salary statistics",
                partial(salary_statistics_python, salaries),
                partial(salary_statistics_numpy, arrays.salary),
                statistics_close,
            ),
            (
                "department statistics",
                partial(department_statistics_python, records),
                partial(department_statistics_numpy, arrays),
                departments_close,
            ),
            (
                "rating (top 10)",
                partial(rank_employees_python, records),
                partial(rank_employees_numpy, arrays),
                lambda a, b: [r.id for r in a] == [int(i) for i in b],
            ),
        ]
        for name, python_fn, numpy_fn, same in operations:
            python_runs, python_value = measure(python_fn, repeats=repeats)
            numpy_runs, numpy_value = measure(numpy_fn, repeats=repeats)
            verify(same(python_value, numpy_value), f"{name}: NumPy result differs")
            results.append(
                BenchmarkResult(
                    name, "Python loops", size, 1, python_runs, _peak(python_fn)
                )
            )
            results.append(
                BenchmarkResult(name, "NumPy", size, None, numpy_runs, _peak(numpy_fn))
            )
            log(f"  {name:<22} {size:>9,}  checked")
    apply_speedups(results, "Python loops")
    return results


# --- forecast: Sequential vs threads vs processes vs NumPy --------------------


def run_forecast(
    sizes: Sequence[int] = FORECAST_SIZES,
    repeats: int = 5,
    workers: int = 4,
    months: int = DEFAULT_MONTHS,
    memory_limit: int = 100_000,
    log: Log = _silent,
) -> list[BenchmarkResult]:
    """The bottleneck (payroll forecast) implemented in four ways."""
    results: list[BenchmarkResult] = []
    for size in sizes:
        records = dataset(size)
        salaries = salaries_of(records)
        years = years_of(records)
        methods: list[tuple[str, int | None, Callable[[], Any]]] = [
            ("Sequential", 1, partial(forecast_costs_python, salaries, years, months)),
            (
                "ThreadPoolExecutor",
                workers,
                partial(forecast_threads, salaries, years, months, workers),
            ),
            (
                "ProcessPoolExecutor",
                workers,
                partial(forecast_processes, salaries, years, months, workers),
            ),
            ("NumPy", None, partial(forecast_costs_numpy, salaries, years, months)),
        ]
        baseline: list[float] | None = None
        for method, method_workers, function in methods:
            runs, value = measure(function, repeats=repeats)
            if baseline is None:
                baseline = value
            elif method == "NumPy":
                verify(
                    bool(np.allclose(value, baseline, rtol=REL_TOLERANCE, atol=0.0)),
                    "NumPy forecast differs",
                )
            else:
                verify(value == baseline, f"{method} forecast differs")
            peak = _peak(function) if size <= memory_limit else None
            results.append(
                BenchmarkResult("forecast", method, size, method_workers, runs, peak)
            )
            log(
                f"  {method:<20} {size:>9,}  mean {sum(runs) / len(runs):.4f} s  checked"
            )
    apply_speedups(results, "Sequential")
    return results


def run_workers(
    size: int = 300_000,
    workers: Sequence[int] = WORKERS,
    repeats: int = 3,
    months: int = DEFAULT_MONTHS,
    log: Log = _silent,
) -> list[BenchmarkResult]:
    """Scaling: 1, 2, 4, 8 workers for threads and processes."""
    records = dataset(size)
    salaries = salaries_of(records)
    years = years_of(records)
    runs, baseline = measure(
        forecast_costs_python, salaries, years, months, repeats=repeats
    )
    results = [BenchmarkResult("workers", "Sequential", size, 1, runs)]
    log(f"  Sequential            mean {sum(runs) / len(runs):.4f} s")
    for count in workers:
        for method, function in (
            ("ThreadPoolExecutor", forecast_threads),
            ("ProcessPoolExecutor", forecast_processes),
        ):
            runs, value = measure(
                function, salaries, years, months, count, repeats=repeats
            )
            verify(value == baseline, f"{method}({count}) forecast differs")
            results.append(BenchmarkResult("workers", method, size, count, runs))
            log(f"  {method:<20} {count} workers  mean {sum(runs) / len(runs):.4f} s")
    apply_speedups(results, "Sequential")
    return results


# --- I/O-bound import ----------------------------------------------------------


def run_io(
    size: int = 100_000,
    parts: int = 16,
    latencies: Sequence[float] = (0.0, 0.05),
    workers: int = 8,
    repeats: int = 5,
    directory: Path | None = None,
    log: Log = _silent,
) -> list[BenchmarkResult]:
    """Import of ``parts`` CSV files: sequentially and with ThreadPoolExecutor."""
    records = list(dataset(size))
    with tempfile.TemporaryDirectory() as temporary:
        root = directory or Path(temporary)
        paths = write_csv_parts(records, root, parts)
        results: list[BenchmarkResult] = []
        for latency in latencies:
            experiment = f"import, latency {latency * 1000:.0f} ms/file"
            seq_runs, seq_value = measure(
                import_sequential, paths, latency, repeats=repeats
            )
            progress = ImportProgress()
            thr_runs, thr_value = measure(
                import_threads, paths, latency, workers, progress, repeats=repeats
            )
            verify(seq_value == records, "sequential import lost records")
            verify(thr_value == records, "parallel import lost records")
            verify(progress.rows == size * repeats, "progress counter is wrong")
            results.append(
                BenchmarkResult(experiment, "Sequential I/O", size, 1, seq_runs)
            )
            results.append(
                BenchmarkResult(
                    experiment, "ThreadPoolExecutor", size, workers, thr_runs
                )
            )
            log(f"  {experiment}: checked {len(paths)} files, {progress.rows:,} rows")
    apply_speedups(results, "Sequential I/O")
    return results


# --- caching -----------------------------------------------------------------


@dataclass(slots=True)
class CacheDemo:
    results: list[BenchmarkResult]
    lines: list[str] = field(default_factory=list)


def run_cache(size: int = 100_000, repeats: int = 5) -> CacheDemo:
    """No cache vs cold cache vs warm cache and invalidation after changes."""
    store = EmployeeStore(dataset(size))
    departments = DEPARTMENTS

    def all_uncached() -> list[DepartmentSummary]:
        return [store.department_statistics_uncached(d) for d in departments]

    def all_cached() -> list[DepartmentSummary]:
        return [store.department_statistics(d) for d in departments]

    no_cache, expected = measure(all_uncached, repeats=repeats)
    cold: list[float] = []
    for _ in range(repeats):
        store.clear_cache()
        start = perf_counter()
        value = all_cached()
        cold.append(perf_counter() - start)
    verify(value == expected, "cold cache returned different statistics")
    warm, value = measure(all_cached, repeats=repeats)
    verify(value == expected, "warm cache returned different statistics")
    results = [
        BenchmarkResult("cache", "No cache", size, None, no_cache),
        BenchmarkResult("cache", "Cold cache (miss)", size, None, cold),
        BenchmarkResult("cache", "Warm cache (hit)", size, None, warm),
    ]
    apply_speedups(results, "No cache")
    hits, misses, current, maxsize = store.cache_info()
    lines = [
        f"cache_info: hits={hits} misses={misses} currsize={current} maxsize={maxsize}"
    ]
    cached_call = time_per_call(lambda: store.department_statistics("IT"), 10_000)
    uncached_call = time_per_call(
        lambda: store.department_statistics_uncached("IT"), 20
    )
    lines.append(
        f"timeit, one department: cached {cached_call * 1e6:.2f} us, "
        f"uncached {uncached_call * 1e3:.2f} ms "
        f"({uncached_call / cached_call:,.0f}x)"
    )

    # invalidation: change a salary and transfer an employee
    store.clear_cache()
    before = store.department_statistics("IT")
    store.department_statistics("IT")
    employee = next(r for r in store_records(store) if r.department == "IT")
    lines.append(
        f"IT before: employees={before.employees} max={before.max_salary:,.2f} "
        f"payroll={before.payroll:,.2f} (version {store.version})"
    )
    store.change_salary(employee.id, 150_000.0)
    after_raise = store.department_statistics("IT")
    verify(after_raise == store.department_statistics_uncached("IT"), "stale cache")
    lines.append(
        f"change_salary({employee.id}, 150000) -> version {store.version}: "
        f"max={after_raise.max_salary:,.2f} payroll={after_raise.payroll:,.2f}"
    )
    store.transfer(employee.id, "Finance")
    after_transfer = store.department_statistics("IT")
    verify(after_transfer == store.department_statistics_uncached("IT"), "stale cache")
    lines.append(
        f"transfer({employee.id}, Finance) -> version {store.version}: "
        f"employees={after_transfer.employees} max={after_transfer.max_salary:,.2f}"
    )
    hits, misses, current, maxsize = store.cache_info()
    lines.append(
        f"cache_info: hits={hits} misses={misses} currsize={current} maxsize={maxsize}"
    )
    return CacheDemo(results, lines)


def store_records(store: EmployeeStore) -> list[EmployeeRecord]:
    """Employees of the store in id order."""
    return [store.get(employee_id) for employee_id in range(1, len(store) + 1)]


# --- charts ------------------------------------------------------------------


def plot_results(
    forecast: Sequence[BenchmarkResult],
    workers: Sequence[BenchmarkResult],
    directory: Path,
) -> list[Path]:
    """Execution time and speedup charts (matplotlib, saved as PNG)."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    directory.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    if forecast:
        sizes = sorted({r.dataset for r in forecast})
        methods = list(dict.fromkeys(r.method for r in forecast))
        figure, axis = plt.subplots(figsize=(8, 4.5))
        width = 0.8 / len(methods)
        for index, method in enumerate(methods):
            means = [
                next(r.mean for r in forecast if r.method == method and r.dataset == s)
                for s in sizes
            ]
            positions = [i + index * width for i in range(len(sizes))]
            axis.bar(positions, means, width, label=method)
        axis.set_xticks([i + width * (len(methods) - 1) / 2 for i in range(len(sizes))])
        axis.set_xticklabels([f"{s:,}" for s in sizes])
        axis.set_yscale("log")
        axis.set_xlabel("Employees")
        axis.set_ylabel("Mean time, s (log scale)")
        axis.set_title("Payroll forecast: execution time")
        axis.legend()
        axis.grid(axis="y", alpha=0.3)
        figure.tight_layout()
        path = directory / "execution_time.png"
        figure.savefig(path, dpi=130)
        plt.close(figure)
        paths.append(path)
    if workers:
        figure, axis = plt.subplots(figsize=(8, 4.5))
        for method, marker in (
            ("ThreadPoolExecutor", "o"),
            ("ProcessPoolExecutor", "s"),
        ):
            rows = sorted(
                (r for r in workers if r.method == method), key=lambda r: r.workers or 0
            )
            axis.plot(
                [r.workers or 0 for r in rows],
                [r.speedup for r in rows],
                marker=marker,
                label=method,
            )
        counts = sorted({r.workers or 0 for r in workers if r.method != "Sequential"})
        axis.plot(counts, counts, linestyle="--", color="grey", label="ideal")
        axis.axhline(1.0, color="black", linewidth=0.8)
        axis.set_xticks(counts)
        axis.set_xlabel("Workers")
        axis.set_ylabel("Speedup vs sequential")
        axis.set_title(f"Payroll forecast, {workers[0].dataset:,} employees: speedup")
        axis.legend()
        axis.grid(alpha=0.3)
        figure.tight_layout()
        path = directory / "speedup_workers.png"
        figure.savefig(path, dpi=130)
        plt.close(figure)
        paths.append(path)
    return paths
