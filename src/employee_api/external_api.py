"""Asynchronous HTTP client: Task + gather, Semaphore, timeout, retry with backoff."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

import httpx

logger = logging.getLogger(__name__)
JSON = dict[str, Any]
Sleep = Callable[[float], Awaitable[None]]
RETRY_STATUSES = frozenset({500, 502, 503, 504})


class ExternalServiceError(Exception):
    """The remote service did not answer correctly after all attempts."""


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    attempts: int = 3
    backoff: float = 0.2  # first delay, seconds
    factor: float = 2.0  # exponential backoff: 0.2, 0.4, 0.8, ...

    def delay(self, attempt: int) -> float:
        return self.backoff * self.factor ** (attempt - 1)


@dataclass
class BatchResult:
    results: list[JSON] = field(default_factory=list)
    failed: list[tuple[int, str]] = field(default_factory=list)
    elapsed: float = 0.0


class DepartmentStatisticsClient:
    """Loads /departments/{id}/statistics of several departments concurrently."""

    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        concurrency: int = 3,
        timeout: float = 3.0,
        retry: RetryPolicy | None = None,
        sleep: Sleep = asyncio.sleep,
    ) -> None:
        if concurrency < 1:
            raise ValueError("concurrency must be >= 1")
        self._client = client
        self._semaphore = asyncio.Semaphore(concurrency)
        self._timeout = timeout
        self._retry = retry or RetryPolicy()
        self._sleep = sleep
        self.concurrency = concurrency
        self.active = 0
        self.max_active = 0
        self.requests = 0

    async def get_json(self, url: str) -> JSON:
        """GET with timeout and retry; 4xx errors are not retried."""
        for attempt in range(1, self._retry.attempts + 1):
            try:
                self.requests += 1
                response = await asyncio.wait_for(
                    self._client.get(url), timeout=self._timeout
                )
                if response.status_code in RETRY_STATUSES:
                    response.raise_for_status()
                if response.is_client_error:  # 404, 422: retry will not help
                    raise ExternalServiceError(
                        f"{url} -> {response.status_code} "
                        f"{response.json().get('detail', '')}".rstrip()
                    )
                result: JSON = response.json()
                return result
            except (httpx.TransportError, httpx.HTTPStatusError, TimeoutError) as error:
                reason = type(error).__name__
                if attempt == self._retry.attempts:
                    raise ExternalServiceError(
                        f"{url} failed after {attempt} attempts ({reason})"
                    ) from error
                delay = self._retry.delay(attempt)
                logger.warning(
                    "%s: attempt %s failed (%s), retry in %.2f s",
                    url,
                    attempt,
                    reason,
                    delay,
                )
                await self._sleep(delay)
        raise AssertionError("unreachable")  # pragma: no cover

    async def fetch_statistics(self, department_id: int) -> JSON:
        """At most `concurrency` requests run at the same time (Semaphore)."""
        async with self._semaphore:
            self.active += 1
            self.max_active = max(self.max_active, self.active)
            try:
                return await self.get_json(f"/departments/{department_id}/statistics")
            finally:
                self.active -= 1

    async def fetch_many(self, department_ids: Sequence[int]) -> BatchResult:
        """One asyncio.Task per department, awaited together with gather()."""
        start = time.perf_counter()
        tasks = [
            asyncio.create_task(self.fetch_statistics(dep), name=f"department-{dep}")
            for dep in department_ids
        ]
        outcomes = await asyncio.gather(*tasks, return_exceptions=True)
        batch = BatchResult()
        for dep, outcome in zip(department_ids, outcomes, strict=True):
            if isinstance(outcome, ExternalServiceError):
                batch.failed.append((dep, str(outcome)))
            elif isinstance(outcome, BaseException):
                raise outcome
            else:
                batch.results.append(outcome)
        batch.elapsed = round(time.perf_counter() - start, 3)
        return batch

    async def fetch_sequential(self, department_ids: Sequence[int]) -> BatchResult:
        """The same work one by one, for comparison."""
        start = time.perf_counter()
        batch = BatchResult()
        for dep in department_ids:
            try:
                batch.results.append(await self.fetch_statistics(dep))
            except ExternalServiceError as error:
                batch.failed.append((dep, str(error)))
        batch.elapsed = round(time.perf_counter() - start, 3)
        return batch
