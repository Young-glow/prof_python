"""Async tests: HTTPX AsyncClient, Task + gather, Semaphore, timeout, retry."""

import asyncio
import time

import httpx
import pytest
from fastapi import FastAPI

from employee_api.external_api import (
    DepartmentStatisticsClient,
    ExternalServiceError,
    RetryPolicy,
)

pytestmark = pytest.mark.integration


def stats(department_id: int) -> dict[str, object]:
    return {
        "department_id": department_id,
        "department": f"D{department_id}",
        "employees": 1,
        "average_salary": 1.0,
        "max_salary": 1.0,
        "min_salary": 1.0,
        "payroll": 1.0,
    }


def mock_client(handler: httpx.AsyncBaseTransport | object) -> httpx.AsyncClient:
    transport = httpx.MockTransport(handler)  # type: ignore[arg-type]
    return httpx.AsyncClient(transport=transport, base_url="http://mock")


# --- the batch endpoint of the real application --------------------------------------
@pytest.mark.asyncio
async def test_api_root_async(async_client: httpx.AsyncClient) -> None:
    response = await async_client.get("/")
    assert response.status_code == 200


@pytest.mark.asyncio
async def test_batch_endpoint(async_client: httpx.AsyncClient) -> None:
    response = await async_client.post(
        "/departments/statistics/batch", json={"department_ids": [1, 2, 3, 99]}
    )
    assert response.status_code == 200
    data = response.json()
    assert [r["department"] for r in data["results"]] == ["IT", "Finance", "HR"]
    assert data["results"][0]["payroll"] == 181000
    assert data["failed"] == [
        {
            "department_id": 99,
            "error": "/departments/99/statistics -> 404 Department 99 not found",
        }
    ]
    assert data["concurrency_limit"] == 2
    assert 1 <= data["max_concurrent_requests"] <= 2


@pytest.mark.asyncio
@pytest.mark.parametrize("ids", [[], [1, 1], [0]], ids=["empty", "duplicates", "zero"])
async def test_batch_validation(
    async_client: httpx.AsyncClient, ids: list[int]
) -> None:
    response = await async_client.post(
        "/departments/statistics/batch", json={"department_ids": ids}
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_batch_timeout(app: FastAPI, async_client: httpx.AsyncClient) -> None:
    app.state.settings = app.state.settings.__class__(
        database_url=app.state.settings.database_url,
        base_url="http://test",
        request_timeout=5.0,
        batch_timeout=0.05,
        stats_delay=0.5,
    )
    response = await async_client.post(
        "/departments/statistics/batch", json={"department_ids": [1, 2]}
    )
    assert response.status_code == 504
    assert response.json()["code"] == "timeout"


# --- the client with a mocked external HTTP service ----------------------------------
@pytest.mark.asyncio
async def test_retry_after_temporary_errors() -> None:
    calls = 0
    delays: list[float] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(503) if calls < 3 else httpx.Response(200, json=stats(1))

    async def fake_sleep(delay: float) -> None:
        delays.append(delay)

    async with mock_client(handler) as http:
        client = DepartmentStatisticsClient(
            http, retry=RetryPolicy(attempts=3, backoff=0.2), sleep=fake_sleep
        )
        assert await client.fetch_statistics(1) == stats(1)
    assert calls == 3
    assert delays == [0.2, 0.4]  # exponential backoff


@pytest.mark.asyncio
async def test_retry_gives_up_and_keeps_cause() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    async with mock_client(handler) as http:
        client = DepartmentStatisticsClient(
            http, retry=RetryPolicy(attempts=3, backoff=0.0)
        )
        with pytest.raises(ExternalServiceError, match="after 3 attempts") as info:
            await client.fetch_statistics(1)
    assert isinstance(info.value.__cause__, httpx.ConnectError)
    assert client.requests == 3


@pytest.mark.asyncio
async def test_client_error_is_not_retried() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"detail": "Department 9 not found"})

    async with mock_client(handler) as http:
        client = DepartmentStatisticsClient(http, retry=RetryPolicy(backoff=0.0))
        with pytest.raises(ExternalServiceError, match="404"):
            await client.fetch_statistics(9)
    assert client.requests == 1


@pytest.mark.asyncio
async def test_timeout_of_slow_service() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(1)
        return httpx.Response(200, json=stats(1))

    async with mock_client(handler) as http:
        client = DepartmentStatisticsClient(
            http, timeout=0.05, retry=RetryPolicy(attempts=2, backoff=0.0)
        )
        with pytest.raises(ExternalServiceError) as info:
            await client.fetch_statistics(1)
    assert isinstance(info.value.__cause__, TimeoutError)
    assert client.requests == 2


@pytest.mark.asyncio
async def test_semaphore_limits_parallel_requests() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(0.05)
        return httpx.Response(200, json=stats(int(request.url.path.split("/")[2])))

    async with mock_client(handler) as http:
        client = DepartmentStatisticsClient(http, concurrency=2)
        batch = await client.fetch_many([1, 2, 3, 4, 5, 6])
    assert [r["department_id"] for r in batch.results] == [1, 2, 3, 4, 5, 6]
    assert client.max_active == 2


@pytest.mark.asyncio
async def test_gather_is_faster_than_sequential() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(0.1)
        return httpx.Response(200, json=stats(1))

    async with mock_client(handler) as http:
        start = time.perf_counter()
        sequential = await DepartmentStatisticsClient(
            http, concurrency=4
        ).fetch_sequential([1, 2, 3, 4])
        middle = time.perf_counter()
        concurrent = await DepartmentStatisticsClient(http, concurrency=4).fetch_many(
            [1, 2, 3, 4]
        )
        end = time.perf_counter()
    assert len(sequential.results) == len(concurrent.results) == 4
    assert middle - start >= 0.4
    assert end - middle < 0.25


def test_invalid_concurrency() -> None:
    with pytest.raises(ValueError, match="concurrency"):
        DepartmentStatisticsClient(httpx.AsyncClient(), concurrency=0)
