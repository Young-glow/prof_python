"""Time profiling with cProfile and memory profiling with tracemalloc."""

from __future__ import annotations

import cProfile
import io
import pstats
import tracemalloc
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from typing import Any

MB = 1024 * 1024

RawStats = dict[tuple[str, int, str], tuple[int, int, float, float, Any]]


@dataclass(frozen=True, slots=True)
class ProfileEntry:
    """One row of the cProfile table."""

    function: str
    ncalls: int
    tottime: float
    cumtime: float

    @property
    def percall(self) -> float:
        return self.tottime / self.ncalls if self.ncalls else 0.0


@dataclass(frozen=True, slots=True)
class ProfileReport:
    """Result of profiling one call."""

    total_time: float
    entries: list[ProfileEntry]
    text: str

    def bottleneck(self, ignore: tuple[str, ...] = ()) -> ProfileEntry:
        """Function with the largest own time (tottime) - the bottleneck."""
        candidates = [
            entry
            for entry in self.entries
            if not any(name in entry.function for name in ignore)
        ]
        if not candidates:
            raise ValueError("profile has no entries")
        return max(candidates, key=lambda entry: entry.tottime)

    def share(self, entry: ProfileEntry) -> float:
        """Part of the whole run spent inside ``entry`` (by cumtime)."""
        return entry.cumtime / self.total_time if self.total_time else 0.0


@dataclass(frozen=True, slots=True)
class MemoryReport:
    """Memory allocated by Python while running one call."""

    current_mb: float
    peak_mb: float
    top_lines: list[str]


def _function_name(key: tuple[str, int, str]) -> str:
    filename, line, name = key
    if filename == "~":
        return name
    return f"{Path(filename).name}:{line}({name})"


def profile_call(
    function: Callable[..., Any],
    *args: Any,
    top: int = 12,
    sort: str = "cumulative",
    output: Path | None = None,
) -> tuple[Any, ProfileReport]:
    """Run ``function`` under cProfile and collect ncalls/tottime/cumtime."""
    profiler = cProfile.Profile()
    start = perf_counter()
    profiler.enable()
    try:
        result = function(*args)
    finally:
        profiler.disable()
    total = perf_counter() - start
    if output is not None:
        output.parent.mkdir(parents=True, exist_ok=True)
        profiler.dump_stats(str(output))
    stream = io.StringIO()
    stats = pstats.Stats(profiler, stream=stream)
    stats.strip_dirs().sort_stats(sort).print_stats(top)
    # pstats keeps the table in the undocumented-in-stubs attribute ``stats``
    raw: RawStats = stats.stats  # type: ignore[attr-defined]
    entries = sorted(
        (
            ProfileEntry(_function_name(key), calls, tottime, cumtime)
            for key, (_, calls, tottime, cumtime, _) in raw.items()
        ),
        key=lambda entry: entry.cumtime,
        reverse=True,
    )
    return result, ProfileReport(total, entries, stream.getvalue())


def measure_memory(
    function: Callable[..., Any], *args: Any, top: int = 5
) -> tuple[Any, MemoryReport]:
    """Run ``function`` under tracemalloc: current/peak memory and top lines."""
    was_tracing = tracemalloc.is_tracing()
    if not was_tracing:
        tracemalloc.start()
    tracemalloc.reset_peak()
    before, _ = tracemalloc.get_traced_memory()
    try:
        result = function(*args)
        current, peak = tracemalloc.get_traced_memory()
        snapshot = tracemalloc.take_snapshot().filter_traces(
            (tracemalloc.Filter(False, tracemalloc.__file__),)
        )
    finally:
        if not was_tracing:
            tracemalloc.stop()
    lines = [str(stat) for stat in snapshot.statistics("lineno")[:top]]
    return result, MemoryReport(
        current_mb=(current - before) / MB,
        peak_mb=(peak - before) / MB,
        top_lines=lines,
    )
