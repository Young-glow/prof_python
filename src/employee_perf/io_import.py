"""I/O-bound experiment: import of employees from several CSV sources."""

from __future__ import annotations

import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from itertools import chain
from pathlib import Path
from threading import Lock

from employee_perf.dataset import EmployeeRecord, read_csv


@dataclass
class ImportProgress:
    """Counter of imported files and rows shared by the import threads."""

    files: int = 0
    rows: int = 0
    lock: Lock = field(default_factory=Lock)

    def add(self, rows: int) -> None:
        with self.lock:
            self.files += 1
            self.rows += rows


def load_source(
    path: Path, latency: float = 0.0, progress: ImportProgress | None = None
) -> list[EmployeeRecord]:
    """Read one source; ``latency`` imitates a network/remote storage delay."""
    if latency > 0:
        time.sleep(latency)  # waiting for I/O releases the GIL
    records = read_csv(path)
    if progress is not None:
        progress.add(len(records))
    return records


def import_sequential(
    paths: Sequence[Path], latency: float = 0.0, progress: ImportProgress | None = None
) -> list[EmployeeRecord]:
    """Read the sources one after another."""
    return list(chain.from_iterable(load_source(p, latency, progress) for p in paths))


def import_threads(
    paths: Sequence[Path],
    latency: float = 0.0,
    workers: int = 8,
    progress: ImportProgress | None = None,
) -> list[EmployeeRecord]:
    """Read the sources with ThreadPoolExecutor; the order of files is kept."""
    if workers < 1:
        raise ValueError("workers must be at least 1")
    with ThreadPoolExecutor(max_workers=workers) as executor:
        parts = executor.map(lambda path: load_source(path, latency, progress), paths)
        return list(chain.from_iterable(parts))
