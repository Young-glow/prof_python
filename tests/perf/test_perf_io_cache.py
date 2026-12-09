"""I/O-bound import with threads and caching with invalidation."""

from __future__ import annotations

from pathlib import Path
from time import perf_counter

import pytest

from employee_perf.caching import EmployeeStore
from employee_perf.dataset import EmployeeRecord, write_csv_parts
from employee_perf.io_import import ImportProgress, import_sequential, import_threads


@pytest.fixture()
def sources(records: list[EmployeeRecord], tmp_path: Path) -> list[Path]:
    return write_csv_parts(records, tmp_path, parts=8)


def test_import_keeps_all_records_in_order(
    records: list[EmployeeRecord], sources: list[Path]
) -> None:
    progress = ImportProgress()
    assert import_sequential(sources) == records
    assert import_threads(sources, workers=4, progress=progress) == records
    assert (progress.files, progress.rows) == (8, len(records))


def test_threads_speed_up_waiting_for_io(sources: list[Path]) -> None:
    start = perf_counter()
    import_sequential(sources, latency=0.05)
    sequential = perf_counter() - start
    start = perf_counter()
    import_threads(sources, latency=0.05, workers=8)
    threaded = perf_counter() - start
    assert sequential >= 0.4
    assert threaded < sequential / 2


def test_import_workers_must_be_positive(sources: list[Path]) -> None:
    with pytest.raises(ValueError):
        import_threads(sources, workers=0)


@pytest.fixture()
def store(team: list[EmployeeRecord]) -> EmployeeStore:
    return EmployeeStore(team)


def test_cache_hit_and_miss(store: EmployeeStore) -> None:
    first = store.department_statistics("IT")
    second = store.department_statistics("IT")
    assert first is second
    assert store.cache_info() == (1, 1, 1, 128)
    assert first == store.department_statistics_uncached("IT")
    assert (first.employees, first.payroll) == (3, 181_000.0)
    store.clear_cache()
    assert store.cache_info() == (0, 0, 0, 128)


def test_salary_change_invalidates_cache(store: EmployeeStore) -> None:
    before = store.department_statistics("IT")
    record = store.change_salary(1, 90_000.0)
    after = store.department_statistics("IT")
    assert record.salary == 90_000.0
    assert store.version == 1
    assert before.max_salary == 68_000.0
    assert after.max_salary == 90_000.0
    assert after.payroll == before.payroll + 38_000.0
    assert store.cache_info()[1] == 2  # recalculated: a new miss


def test_transfer_add_and_remove_invalidate_cache(store: EmployeeStore) -> None:
    assert store.department_statistics("Finance").employees == 2
    store.transfer(2, "Finance")
    assert store.department_statistics("Finance").employees == 3
    assert store.department_statistics("IT").employees == 2
    store.add(EmployeeRecord(7, "Taras Moroz", "Engineer", "IT", 40_000.0, 1))
    assert store.department_statistics("IT").employees == 3
    store.remove(7)
    assert store.department_statistics("IT").employees == 2
    assert store.version == 3
    assert len(store) == 6


@pytest.mark.parametrize(
    ("action", "error"),
    [
        (lambda s: s.get(99), KeyError),
        (lambda s: s.change_salary(1, -1.0), ValueError),
        (lambda s: s.transfer(99, "IT"), KeyError),
        (lambda s: s.remove(99), KeyError),
        (
            lambda s: s.add(EmployeeRecord(1, "Copy", "Developer", "IT", 1.0, 1)),
            ValueError,
        ),
        (lambda s: s.department_statistics("Legal"), KeyError),
    ],
    ids=[
        "get",
        "negative-salary",
        "transfer",
        "remove",
        "duplicate",
        "empty-department",
    ],
)
def test_store_errors(
    store: EmployeeStore, action: object, error: type[Exception]
) -> None:
    with pytest.raises(error):
        action(store)  # type: ignore[operator]
    assert store.version == 0
