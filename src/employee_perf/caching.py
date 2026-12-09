"""Caching of department statistics with invalidation after data changes."""

from __future__ import annotations

import dataclasses
from collections.abc import Iterable
from functools import _lru_cache_wrapper, lru_cache

from employee_perf.analytics import DepartmentSummary
from employee_perf.dataset import EmployeeRecord


class EmployeeStore:
    """In-memory employee registry with cached department statistics.

    The cache key is ``(department, version)``. Every change of the data
    (new employee, salary change, transfer, dismissal) increments ``version``,
    so the next request uses a new key and the statistics are recalculated;
    stale entries can never be returned and are evicted by the LRU policy.
    """

    def __init__(self, records: Iterable[EmployeeRecord], maxsize: int = 128) -> None:
        self._records: dict[int, EmployeeRecord] = {r.id: r for r in records}
        self._version = 0
        self._cached: _lru_cache_wrapper[DepartmentSummary] = lru_cache(
            maxsize=maxsize
        )(self._calculate)

    @property
    def version(self) -> int:
        return self._version

    def __len__(self) -> int:
        return len(self._records)

    def get(self, employee_id: int) -> EmployeeRecord:
        try:
            return self._records[employee_id]
        except KeyError:
            raise KeyError(f"Employee {employee_id} not found") from None

    def _calculate(self, department: str, version: int) -> DepartmentSummary:
        """Expensive part: full scan of all employees (``version`` is only a key)."""
        del version
        total = 0.0
        count = 0
        maximum = float("-inf")
        minimum = float("inf")
        for record in self._records.values():
            if record.department == department:
                total += record.salary
                count += 1
                maximum = max(maximum, record.salary)
                minimum = min(minimum, record.salary)
        if count == 0:
            raise KeyError(f"Department {department!r} has no employees")
        return DepartmentSummary(
            department, count, total / count, maximum, minimum, total
        )

    def department_statistics(self, department: str) -> DepartmentSummary:
        """Cached statistics of a department."""
        return self._cached(department, self._version)

    def department_statistics_uncached(self, department: str) -> DepartmentSummary:
        """The same statistics calculated every time (for comparison)."""
        return self._calculate(department, self._version)

    def cache_info(self) -> tuple[int, int, int, int | None]:
        """(hits, misses, currsize, maxsize) of the statistics cache."""
        info = self._cached.cache_info()
        return info.hits, info.misses, info.currsize, info.maxsize

    def clear_cache(self) -> None:
        self._cached.cache_clear()

    def _invalidate(self) -> None:
        self._version += 1

    def add(self, record: EmployeeRecord) -> None:
        if record.id in self._records:
            raise ValueError(f"Employee {record.id} already exists")
        self._records[record.id] = record
        self._invalidate()

    def change_salary(self, employee_id: int, salary: float) -> EmployeeRecord:
        if salary < 0:
            raise ValueError("salary must not be negative")
        record = dataclasses.replace(self.get(employee_id), salary=salary)
        self._records[employee_id] = record
        self._invalidate()
        return record

    def transfer(self, employee_id: int, department: str) -> EmployeeRecord:
        record = dataclasses.replace(self.get(employee_id), department=department)
        self._records[employee_id] = record
        self._invalidate()
        return record

    def remove(self, employee_id: int) -> None:
        self.get(employee_id)
        del self._records[employee_id]
        self._invalidate()
