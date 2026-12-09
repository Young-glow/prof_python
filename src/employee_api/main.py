"""Command line: run the API server or a client demo against it."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
from typing import Any

import httpx

from employee_api.external_api import DepartmentStatisticsClient, RetryPolicy

BASE_URL = "http://127.0.0.1:8000"


def _headers() -> dict[str, str]:
    """Send the secret token (if the API requires one) taken from API_TOKEN."""
    token = os.environ.get("API_TOKEN")
    return {"X-API-Token": token} if token else {}


def show(response: httpx.Response, body: Any = None) -> Any:
    request = response.request
    print(
        f"\n{request.method} {request.url.raw_path.decode()}"
        + (f"  body={json.dumps(body, ensure_ascii=False)}" if body else "")
    )
    print(f"  -> {response.status_code} {response.reason_phrase}")
    if response.content:
        text = json.dumps(response.json(), ensure_ascii=False)
        print("  " + (text if len(text) <= 150 else text[:147] + "..."))
        return response.json()
    return None


async def crud_demo(base_url: str) -> None:
    async with httpx.AsyncClient(
        base_url=base_url, timeout=5.0, headers=_headers()
    ) as client:
        show(await client.get("/"))
        departments = show(await client.get("/departments"))
        ids = {d["name"]: d["id"] for d in departments}
        body = {
            "name": "Olena Kravets",
            "position": "Recruiter",
            "salary": 30000,
            "department_id": ids["HR"],
            "hire_date": "2026-12-07",
        }
        created = show(await client.post("/employees", json=body), body)
        new_id = created["id"]
        show(await client.get(f"/employees/{new_id}"))
        patch = {"position": "Senior Recruiter", "salary": 33500}
        show(await client.patch(f"/employees/{new_id}", json=patch), patch)
        move = {"department_id": ids["Sales"]}
        show(await client.patch(f"/employees/{new_id}", json=move), move)
        show(
            await client.get(
                "/employees",
                params={
                    "department_id": ids["IT"],
                    "sort": "salary",
                    "order": "desc",
                    "limit": 2,
                },
            )
        )
        show(await client.get(f"/departments/{ids['Sales']}/employees"))
        show(await client.get(f"/departments/{ids['IT']}/statistics"))
        show(await client.get("/statistics/payroll"))
        show(await client.delete(f"/employees/{new_id}"))
        show(await client.get(f"/employees/{new_id}"))
        bad = {"name": "A", "position": "Dev", "salary": -5, "department_id": 0}
        show(await client.post("/employees", json=bad), bad)
        transfer = {"employee_ids": [1, 999], "department_id": ids["HR"]}
        show(await client.post("/employees/transfer", json=transfer), transfer)


async def async_demo(base_url: str) -> None:
    async with httpx.AsyncClient(
        base_url=base_url, timeout=5.0, headers=_headers()
    ) as client:
        departments = (await client.get("/departments")).json()
        ids = [d["id"] for d in departments] + [999]
        print(f"\nDepartments to load: {ids}  (999 does not exist)")
        retry = RetryPolicy(attempts=3, backoff=0.2)
        sequential = await DepartmentStatisticsClient(
            client, concurrency=1, retry=retry
        ).fetch_sequential(ids)
        print(f"sequential (await one by one)     : {sequential.elapsed:.2f} s")
        limited = DepartmentStatisticsClient(client, concurrency=2, retry=retry)
        concurrent = await limited.fetch_many(ids)
        print(
            f"Task + gather, Semaphore(2)       : {concurrent.elapsed:.2f} s, "
            f"max parallel = {limited.max_active}"
        )
        unlimited = DepartmentStatisticsClient(client, concurrency=10, retry=retry)
        fast = await unlimited.fetch_many(ids)
        print(
            f"Task + gather, Semaphore(10)      : {fast.elapsed:.2f} s, "
            f"max parallel = {unlimited.max_active}"
        )
        for item in concurrent.results:
            print(
                f"  {item['department']:<8} employees={item['employees']} "
                f"avg={item['average_salary']:,.2f} payroll={item['payroll']:,.2f}"
            )
        for dep, error in concurrent.failed:
            print(f"  failed {dep}: {error}")
        body = {"department_ids": ids[:-1]}
        response = await client.post("/departments/statistics/batch", json=body)
        batch = show(response, body)
        print(
            f"  server batch: {len(batch['results'])} departments in "
            f"{batch['elapsed_seconds']:.2f} s, limit={batch['concurrency_limit']}, "
            f"max parallel={batch['max_concurrent_requests']}"
        )


def show_config() -> int:
    """Print the effective configuration (secrets masked) or what is wrong."""
    from pydantic import ValidationError

    from employee_api import __version__
    from employee_api.config import Settings

    try:
        settings = Settings()
    except ValidationError as error:
        print("Invalid configuration:")
        for problem in error.errors():
            print(f"  - {problem['msg']}")
        return 2
    print(f"Employee Manager {__version__} configuration")
    for key, value in settings.safe_summary().items():
        print(f"  {key:<12} = {value}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Employee Manager REST API")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("config", help="show the configuration from the environment")
    serve = sub.add_parser("serve", help="run the API with uvicorn")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    for name in ("demo", "async-demo"):
        demo = sub.add_parser(name)
        demo.add_argument("--base-url", default=BASE_URL)
    args = parser.parse_args(argv)
    if args.command == "config":
        return show_config()
    if args.command == "serve":
        import uvicorn

        uvicorn.run("employee_api.api:app", host=args.host, port=args.port)
        return 0
    logging.basicConfig(level=logging.WARNING, format="  [retry] %(message)s")
    try:
        if args.command == "demo":
            asyncio.run(crud_demo(args.base_url))
        else:
            asyncio.run(async_demo(args.base_url))
    except httpx.ConnectError:
        print(
            f"Cannot connect to {args.base_url}. Start it: "
            "python -m employee_api.main serve",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
