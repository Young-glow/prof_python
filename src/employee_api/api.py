"""FastAPI application factory."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from employee_api import __version__
from employee_api.config import Settings
from employee_api.errors import register_error_handlers
from employee_api.routes import router
from employee_db.database import make_engine, make_session_factory
from employee_db.models import Base

DESCRIPTION = """
REST API of the employee accounting system (laboratory work 8, variant 6).

* **employees** - CRUD, search, filtering, sorting, pagination, transfers
* **departments** - employees of a department and salary statistics
* **batch** - statistics of several departments loaded concurrently
  (asyncio Task + gather, Semaphore, HTTPX, timeout, retry)
"""


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        """Startup: database engine and one shared HTTP client; shutdown: close."""
        engine = make_engine(settings.database_url)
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

    app = FastAPI(
        title="Employee Manager API",
        version=__version__,
        description=DESCRIPTION,
        lifespan=lifespan,
        openapi_tags=[
            {"name": "employees", "description": "Employee resources"},
            {"name": "departments", "description": "Departments and statistics"},
            {"name": "batch", "description": "Concurrent operations"},
        ],
    )

    register_error_handlers(app)
    app.include_router(router)

    @app.get("/", tags=["service"])
    async def root() -> dict[str, str]:
        return {"message": "Employee Manager API is running", "docs": "/docs"}

    return app


app = create_app()
