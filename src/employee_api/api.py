"""FastAPI application factory."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from time import perf_counter
from typing import Literal

import httpx
from fastapi import FastAPI, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import text

from employee_api import __version__
from employee_api.config import Settings
from employee_api.errors import register_error_handlers
from employee_api.logging_config import configure_logging
from employee_api.routes import router
from employee_db.database import make_engine, make_session_factory
from employee_db.models import Base

logger = logging.getLogger("employee_api")

DESCRIPTION = """
REST API of the employee accounting system (variant 6).

* **employees** - CRUD, search, filtering, sorting, pagination, transfers
* **departments** - employees of a department and salary statistics
* **batch** - statistics of several departments loaded concurrently
  (asyncio Task + gather, Semaphore, HTTPX, timeout, retry)
* **service** - `GET /health` for Docker, load balancers and monitoring

Write operations require the `X-API-Token` header when `API_TOKEN` is set.
"""


class HealthResponse(BaseModel):
    """Result of the health check."""

    status: Literal["ok", "error"]
    version: str
    environment: str
    database: Literal["ok", "unavailable"]


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        """Startup: database engine and one shared HTTP client; shutdown: close."""
        if settings.environment != "test":
            configure_logging(settings.log_level, json_format=settings.is_production)
        logger.info(
            "starting %s %s %s", settings.app_name, __version__, settings.safe_summary()
        )
        engine = make_engine(settings.database_url)
        app.state.engine = engine
        Base.metadata.create_all(engine)  # no-op when Alembic already created it
        app.state.session_factory = make_session_factory(engine)
        app.state.settings = settings
        if not hasattr(app.state, "http_client"):
            app.state.http_client = httpx.AsyncClient(
                base_url=settings.base_url, timeout=settings.request_timeout
            )
        try:
            yield
        finally:
            await app.state.http_client.aclose()
            engine.dispose()
            logger.info("stopped %s", settings.app_name)

    docs = settings.docs_enabled
    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        description=DESCRIPTION,
        lifespan=lifespan,
        docs_url="/docs" if docs else None,
        redoc_url="/redoc" if docs else None,
        openapi_url="/openapi.json" if docs else None,
        openapi_tags=[
            {"name": "employees", "description": "Employee resources"},
            {"name": "departments", "description": "Departments and statistics"},
            {"name": "batch", "description": "Concurrent operations"},
            {"name": "service", "description": "Health check and service info"},
        ],
    )

    @app.middleware("http")
    async def log_requests(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        start = perf_counter()
        response = await call_next(request)
        logger.info(
            "%s %s -> %d (%.1f ms)",
            request.method,
            request.url.path,
            response.status_code,
            (perf_counter() - start) * 1000,
        )
        return response

    register_error_handlers(app)
    app.include_router(router)

    @app.get("/", tags=["service"])
    async def root() -> dict[str, str]:
        return {"message": f"{settings.app_name} is running", "docs": "/docs"}

    @app.get(
        "/health",
        tags=["service"],
        response_model=HealthResponse,
        responses={503: {"model": HealthResponse, "description": "Database error"}},
    )
    def health(request: Request) -> JSONResponse:
        """Liveness and readiness: the process answers and the database works."""
        database: Literal["ok", "unavailable"] = "ok"
        try:
            with request.app.state.engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except Exception:  # any database failure makes the service unhealthy
            logger.exception("health check: database is unavailable")
            database = "unavailable"
        body = HealthResponse(
            status="ok" if database == "ok" else "error",
            version=__version__,
            environment=settings.environment,
            database=database,
        )
        code = (
            status.HTTP_200_OK
            if database == "ok"
            else status.HTTP_503_SERVICE_UNAVAILABLE
        )
        return JSONResponse(body.model_dump(), status_code=code)

    return app


app = create_app()
