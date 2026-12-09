"""Command line interface of laboratory work 9.

Examples::

    python -m employee_perf.main info
    python -m employee_perf.main profile --size 100000
    python -m employee_perf.main forecast --sizes 10000 100000 --repeats 5
    python -m employee_perf.main all
"""

from __future__ import annotations

import argparse
import os
import platform
import sys
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from employee_perf import __version__
from employee_perf.analytics import DEFAULT_MONTHS
from employee_perf.benchmark import BenchmarkResult, format_table, load_csv, save_csv
from employee_perf.experiments import (
    FORECAST_SIZES,
    STATISTICS_SIZES,
    WORKERS,
    dataset,
    plot_results,
    run_cache,
    run_forecast,
    run_io,
    run_memory,
    run_profiling,
    run_statistics,
    run_workers,
)
from employee_perf.parallel import (
    department_payroll_processes,
    department_payroll_threads,
    run_raise_demo,
)

RESULTS = Path("benchmarks") / "results"


def _log(message: str) -> None:
    print(message, flush=True)


def _title(text: str) -> None:
    print(f"\n=== {text} ===", flush=True)


def _report(
    results: list[BenchmarkResult], csv_name: str, args: argparse.Namespace
) -> None:
    experiments = list(dict.fromkeys(result.experiment for result in results))
    for experiment in experiments:
        print(f"\n[{experiment}]")
        print(format_table([r for r in results if r.experiment == experiment]))
    path = save_csv(results, args.results / csv_name)
    print(f"\nsaved: {path}")


def cmd_info(args: argparse.Namespace) -> int:
    _title("Environment")
    print(
        f"Python      : {platform.python_version()} ({platform.python_implementation()})"
    )
    print(f"OS          : {platform.system()} {platform.release()}")
    print(f"CPU         : {platform.processor() or platform.machine()}")
    print(f"CPU count   : {os.cpu_count()}")
    print(f"NumPy       : {np.__version__}")
    print(f"employee_perf {__version__}")
    return 0


def cmd_profile(args: argparse.Namespace) -> int:
    _title(f"cProfile of the payroll report, {args.size:,} employees")
    output = args.results / "payroll_report.prof"
    result = run_profiling(args.size, args.months, output)
    print("BEFORE (baseline, Python loops):")
    print(result.baseline.text.rstrip())
    bottleneck = result.baseline.bottleneck(ignore=("{built-in",))
    print(
        f"\nbottleneck: {bottleneck.function}  ncalls={bottleneck.ncalls:,} "
        f"tottime={bottleneck.tottime:.3f} s cumtime={bottleneck.cumtime:.3f} s "
        f"-> {result.baseline.share(bottleneck):.1%} of {result.baseline.total_time:.3f} s"
    )
    print("\nAFTER (NumPy report, same result):")
    print(result.optimized.text.rstrip())
    print(
        f"\nreport time: {result.baseline.total_time:.3f} s -> "
        f"{result.optimized.total_time:.3f} s, results are equal"
    )
    print(f"profile saved: {output}")
    return 0


def cmd_memory(args: argparse.Namespace) -> int:
    _title(f"tracemalloc, {args.size:,} employees")
    print(f"{'Object / operation':<26}{'Current, MB':>12}{'Peak, MB':>10}")
    rows = run_memory(args.size, args.months)
    for row in rows:
        print(f"{row.name:<26}{row.current_mb:>12.2f}{row.peak_mb:>10.2f}")
    print("\nlargest allocation of each step:")
    for row in rows:
        print(
            f"  {row.name}: {Path(row.top_line.split(':')[0]).name}:{':'.join(row.top_line.split(':')[1:])}"
        )
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    _title("Python loops vs NumPy")
    _report(run_statistics(args.sizes, args.repeats, _log), "statistics.csv", args)
    return 0


def cmd_forecast(args: argparse.Namespace) -> int:
    _title(f"Payroll forecast ({args.months} months): bottleneck optimizations")
    results = run_forecast(
        args.sizes, args.repeats, args.workers, args.months, log=_log
    )
    _report(results, "forecast.csv", args)
    return 0


def cmd_workers(args: argparse.Namespace) -> int:
    _title(f"Workers scaling, {args.size:,} employees, CPU count {os.cpu_count()}")
    results = run_workers(args.size, args.workers, args.repeats, args.months, _log)
    _report(results, "workers.csv", args)
    best = max(
        (r for r in results if r.method != "Sequential"), key=lambda r: r.speedup
    )
    print(f"optimal: {best.method} with {best.workers} workers ({best.speedup:.2f}x)")
    return 0


def cmd_io(args: argparse.Namespace) -> int:
    _title(f"I/O-bound import of {args.parts} CSV files")
    results = run_io(
        args.size, args.parts, args.latency, args.workers, args.repeats, log=_log
    )
    _report(results, "io_import.csv", args)
    return 0


def cmd_cache(args: argparse.Namespace) -> int:
    _title(f"lru_cache of department statistics, {args.size:,} employees")
    demo = run_cache(args.size, args.repeats)
    print(format_table(demo.results))
    print()
    for line in demo.lines:
        print(line)
    save_csv(demo.results, args.results / "cache.csv")
    return 0


def cmd_race(args: argparse.Namespace) -> int:
    _title("Race condition: concurrent raises of one payroll fund")
    for safe in (False, True):
        result = run_raise_demo(args.threads, args.operations, 100.0, safe)
        name = "with Lock   " if safe else "without Lock"
        print(
            f"{name}: expected {result.expected:,.2f}  actual {result.actual:,.2f}  "
            f"lost updates {result.lost_updates:,}  time {result.elapsed:.3f} s"
        )
    return 0


def cmd_threads(args: argparse.Namespace) -> int:
    _title("threading.Thread and multiprocessing.Process")
    records = list(dataset(args.size))
    accumulator = department_payroll_threads(records, args.workers)
    by_processes = department_payroll_processes(records, args.workers)
    print(f"Thread x{args.workers}: processed {accumulator.processed:,} employees")
    print(f"{'Department':<12}{'Threads':>18}{'Processes':>18}")
    for department in sorted(accumulator.totals):
        print(
            f"{department:<12}{accumulator.totals[department]:>18,.2f}"
            f"{by_processes[department]:>18,.2f}"
        )
    total_threads = sum(accumulator.totals.values())
    total_processes = sum(by_processes.values())
    print(f"{'TOTAL':<12}{total_threads:>18,.2f}{total_processes:>18,.2f}")
    return 0


def cmd_plot(args: argparse.Namespace) -> int:
    _title("Charts from benchmark results")
    forecast_csv = args.results / "forecast.csv"
    workers_csv = args.results / "workers.csv"
    forecast = load_csv(forecast_csv) if forecast_csv.exists() else []
    workers = load_csv(workers_csv) if workers_csv.exists() else []
    if not forecast and not workers:
        print(f"no results in {args.results}: run 'forecast' and 'workers' first")
        return 1
    for path in plot_results(forecast, workers, args.results):
        print(f"chart saved: {path}")
    return 0


def cmd_all(args: argparse.Namespace) -> int:
    quick = args.quick
    common = {"results": args.results, "months": DEFAULT_MONTHS}
    cmd_info(args)
    cmd_profile(argparse.Namespace(size=10_000 if quick else 100_000, **common))
    cmd_memory(argparse.Namespace(size=10_000 if quick else 100_000, **common))
    cmd_stats(
        argparse.Namespace(
            sizes=(1_000, 10_000) if quick else STATISTICS_SIZES,
            repeats=2 if quick else 5,
            **common,
        )
    )
    forecast_args = argparse.Namespace(
        sizes=(1_000, 5_000) if quick else FORECAST_SIZES,
        repeats=2 if quick else 5,
        workers=2 if quick else 4,
        **common,
    )
    forecast = run_forecast(
        forecast_args.sizes, forecast_args.repeats, forecast_args.workers, log=_log
    )
    _title("Payroll forecast: bottleneck optimizations")
    _report(forecast, "forecast.csv", forecast_args)
    workers = run_workers(
        5_000 if quick else 300_000,
        (1, 2) if quick else WORKERS,
        1 if quick else 3,
        log=_log,
    )
    _title("Workers scaling")
    _report(workers, "workers.csv", args)
    cmd_io(
        argparse.Namespace(
            size=2_000 if quick else 100_000,
            parts=4 if quick else 16,
            latency=(0.0, 0.01) if quick else (0.0, 0.05),
            workers=4 if quick else 8,
            repeats=2 if quick else 5,
            **common,
        )
    )
    cmd_cache(argparse.Namespace(size=5_000 if quick else 100_000, repeats=3, **common))
    cmd_race(argparse.Namespace(threads=8, operations=200 if quick else 1000, **common))
    for path in plot_results(forecast, workers, args.results):
        print(f"chart saved: {path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="employee-perf",
        description="Profiling and optimization of employee payroll analytics",
    )
    parser.add_argument("--results", type=Path, default=RESULTS, help="CSV/PNG folder")
    sub = parser.add_subparsers(dest="command", required=True)

    def command(name: str, help_text: str) -> argparse.ArgumentParser:
        child = sub.add_parser(name, help=help_text)
        child.add_argument("--months", type=int, default=DEFAULT_MONTHS)
        return child

    command("info", "Python, OS, CPU count and NumPy version").set_defaults(
        func=cmd_info
    )
    child = command("profile", "cProfile before and after optimization")
    child.add_argument("--size", type=int, default=100_000)
    child.set_defaults(func=cmd_profile)
    child = command("memory", "tracemalloc of lists and NumPy arrays")
    child.add_argument("--size", type=int, default=100_000)
    child.set_defaults(func=cmd_memory)
    child = command("stats", "statistics: Python loops vs NumPy")
    child.add_argument("--sizes", type=int, nargs="+", default=list(STATISTICS_SIZES))
    child.add_argument("--repeats", type=int, default=5)
    child.set_defaults(func=cmd_stats)
    child = command("forecast", "forecast: sequential, threads, processes, NumPy")
    child.add_argument("--sizes", type=int, nargs="+", default=list(FORECAST_SIZES))
    child.add_argument("--repeats", type=int, default=5)
    child.add_argument("--workers", type=int, default=4)
    child.set_defaults(func=cmd_forecast)
    child = command("workers", "1, 2, 4, 8 workers: threads vs processes")
    child.add_argument("--size", type=int, default=300_000)
    child.add_argument("--workers", type=int, nargs="+", default=list(WORKERS))
    child.add_argument("--repeats", type=int, default=3)
    child.set_defaults(func=cmd_workers)
    child = command("io", "I/O-bound import: sequential vs ThreadPoolExecutor")
    child.add_argument("--size", type=int, default=100_000)
    child.add_argument("--parts", type=int, default=16)
    child.add_argument("--latency", type=float, nargs="+", default=[0.0, 0.05])
    child.add_argument("--workers", type=int, default=8)
    child.add_argument("--repeats", type=int, default=5)
    child.set_defaults(func=cmd_io)
    child = command("cache", "lru_cache and cache invalidation")
    child.add_argument("--size", type=int, default=100_000)
    child.add_argument("--repeats", type=int, default=5)
    child.set_defaults(func=cmd_cache)
    child = command("race", "race condition and Lock")
    child.add_argument("--threads", type=int, default=8)
    child.add_argument("--operations", type=int, default=1000)
    child.set_defaults(func=cmd_race)
    child = command("threads", "Thread + Lock and multiprocessing.Process + Queue")
    child.add_argument("--size", type=int, default=100_000)
    child.add_argument("--workers", type=int, default=4)
    child.set_defaults(func=cmd_threads)
    command("plot", "charts from forecast.csv and workers.csv").set_defaults(
        func=cmd_plot
    )
    child = command("all", "run every experiment, save CSV and charts")
    child.add_argument("--quick", action="store_true", help="small sizes (smoke test)")
    child.set_defaults(func=cmd_all)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    code: int = args.func(args)
    return code


if __name__ == "__main__":
    sys.exit(main())
