"""Threads and processes: threading, multiprocessing and concurrent.futures."""

from __future__ import annotations

import multiprocessing
import time
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import dataclass, field
from itertools import chain
from threading import Lock, Thread
from time import perf_counter

from employee_perf.analytics import DEFAULT_MONTHS, forecast_costs_python
from employee_perf.dataset import EmployeeRecord

Batch = tuple[list[float], list[int], int]


def split_batches(
    salaries: Sequence[float], years: Sequence[int], months: int, batches: int
) -> list[Batch]:
    """Split the data into ``batches`` nearly equal parts (batch processing)."""
    if len(salaries) != len(years):
        raise ValueError("salaries and years must have the same length")
    if batches < 1:
        raise ValueError("batches must be at least 1")
    size = max(1, -(-len(salaries) // batches))
    return [
        (
            list(salaries[start : start + size]),
            list(years[start : start + size]),
            months,
        )
        for start in range(0, len(salaries), size)
    ]


def forecast_batch(batch: Batch) -> list[float]:
    """Worker function: forecast of one batch (top-level so it can be pickled)."""
    salaries, years, months = batch
    return forecast_costs_python(salaries, years, months)


def _check_workers(workers: int) -> None:
    if workers < 1:
        raise ValueError("workers must be at least 1")


def forecast_threads(
    salaries: Sequence[float],
    years: Sequence[int],
    months: int = DEFAULT_MONTHS,
    workers: int = 4,
    batches_per_worker: int = 4,
) -> list[float]:
    """Forecast with ThreadPoolExecutor (all threads share one GIL)."""
    _check_workers(workers)
    batches = split_batches(salaries, years, months, workers * batches_per_worker)
    with ThreadPoolExecutor(max_workers=workers) as executor:
        return list(chain.from_iterable(executor.map(forecast_batch, batches)))


def forecast_processes(
    salaries: Sequence[float],
    years: Sequence[int],
    months: int = DEFAULT_MONTHS,
    workers: int = 4,
    batches_per_worker: int = 4,
) -> list[float]:
    """Forecast with ProcessPoolExecutor: every process has its own GIL.

    Batches are sent to the processes instead of single employees, so the
    serialization (pickle) overhead is paid per batch, not per employee.
    """
    _check_workers(workers)
    batches = split_batches(salaries, years, months, workers * batches_per_worker)
    with ProcessPoolExecutor(max_workers=workers) as executor:
        return list(chain.from_iterable(executor.map(forecast_batch, batches)))


# --- threading.Thread + Lock -------------------------------------------------


@dataclass
class DepartmentPayrollAccumulator:
    """Shared mutable state of several threads, protected by a Lock."""

    totals: dict[str, float] = field(default_factory=dict)
    processed: int = 0
    lock: Lock = field(default_factory=Lock)

    def merge(self, partial: dict[str, float], count: int) -> None:
        # critical section: read-modify-write of the shared dictionary
        with self.lock:
            for department, amount in partial.items():
                self.totals[department] = self.totals.get(department, 0.0) + amount
            self.processed += count


def _partial_payroll(records: Sequence[EmployeeRecord]) -> dict[str, float]:
    partial: dict[str, float] = {}
    for record in records:
        partial[record.department] = partial.get(record.department, 0.0) + record.salary
    return partial


def department_payroll_threads(
    records: Sequence[EmployeeRecord], workers: int = 4
) -> DepartmentPayrollAccumulator:
    """Payroll by department with explicit Thread objects, start() and join()."""
    _check_workers(workers)
    accumulator = DepartmentPayrollAccumulator()
    size = max(1, -(-len(records) // workers))

    def worker(part: Sequence[EmployeeRecord]) -> None:
        accumulator.merge(_partial_payroll(part), len(part))

    threads = [
        Thread(
            target=worker, args=(records[start : start + size],), name=f"payroll-{i}"
        )
        for i, start in enumerate(range(0, len(records), size))
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return accumulator


# --- multiprocessing.Process + Queue -----------------------------------------


def _process_worker(
    index: int,
    departments: list[str],
    salaries: list[float],
    queue: multiprocessing.Queue[tuple[int, dict[str, float]]],
) -> None:
    partial: dict[str, float] = {}
    for department, salary in zip(departments, salaries, strict=True):
        partial[department] = partial.get(department, 0.0) + salary
    queue.put((index, partial))


def department_payroll_processes(
    records: Sequence[EmployeeRecord], workers: int = 4
) -> dict[str, float]:
    """Payroll by department with explicit ``multiprocessing.Process`` objects.

    Each process gets its slice of the data, puts the partial result into a
    ``Queue`` and the parent process merges them.
    """
    _check_workers(workers)
    size = max(1, -(-len(records) // workers))
    queue: multiprocessing.Queue[tuple[int, dict[str, float]]] = multiprocessing.Queue()
    processes = []
    for index, start in enumerate(range(0, len(records), size)):
        part = records[start : start + size]
        process = multiprocessing.Process(
            target=_process_worker,
            args=(
                index,
                [record.department for record in part],
                [record.salary for record in part],
                queue,
            ),
        )
        processes.append(process)
        process.start()
    partials = [queue.get() for _ in processes]
    for process in processes:
        process.join()
    totals: dict[str, float] = {}
    for _, partial in sorted(partials):
        for department, amount in partial.items():
            totals[department] = totals.get(department, 0.0) + amount
    return totals


# --- race condition demo ---------------------------------------------------


@dataclass
class PayrollFund:
    """In-memory payroll fund changed by several threads at once."""

    total: float = 0.0
    lock: Lock = field(default_factory=Lock)

    def add_unsafe(self, amount: float) -> None:
        current = self.total  # read
        time.sleep(0)  # another thread may run here (e.g. logging, I/O)
        self.total = current + amount  # write: may overwrite another update

    def add_safe(self, amount: float) -> None:
        with self.lock:  # only one thread inside the critical section
            current = self.total
            time.sleep(0)
            self.total = current + amount


@dataclass(frozen=True, slots=True)
class RaceResult:
    """Result of concurrent salary raises."""

    safe: bool
    threads: int
    operations: int
    expected: float
    actual: float
    elapsed: float

    @property
    def lost_updates(self) -> int:
        amount = self.expected / (self.threads * self.operations)
        return round((self.expected - self.actual) / amount)


def run_raise_demo(
    threads: int = 8, operations: int = 1000, amount: float = 100.0, safe: bool = False
) -> RaceResult:
    """Several threads add salary raises to one shared payroll fund."""
    _check_workers(threads)
    fund = PayrollFund()
    add = fund.add_safe if safe else fund.add_unsafe

    def worker() -> None:
        for _ in range(operations):
            add(amount)

    workers = [Thread(target=worker) for _ in range(threads)]
    start = perf_counter()
    for thread in workers:
        thread.start()
    for thread in workers:
        thread.join()
    return RaceResult(
        safe=safe,
        threads=threads,
        operations=operations,
        expected=threads * operations * amount,
        actual=fund.total,
        elapsed=perf_counter() - start,
    )
