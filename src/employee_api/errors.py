"""Custom exception handlers: domain errors -> structured JSON responses."""

from __future__ import annotations

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from employee_db.repositories import PersistenceError
from employee_db.services import TransactionError


class NotFoundError(Exception):
    """A requested resource does not exist."""


class BatchTimeoutError(Exception):
    """A concurrent batch operation did not finish in time."""


def _error(status_code: int, detail: str, code: str) -> JSONResponse:
    content = {"detail": detail, "code": code}
    return JSONResponse(status_code=status_code, content=content)


async def not_found_handler(request: Request, exc: Exception) -> JSONResponse:
    return _error(status.HTTP_404_NOT_FOUND, str(exc), "not_found")


async def persistence_handler(request: Request, exc: Exception) -> JSONResponse:
    """UNIQUE / CHECK / FOREIGN KEY violation reported by SQLite."""
    return _error(status.HTTP_409_CONFLICT, str(exc), "constraint_violation")


async def transaction_handler(request: Request, exc: Exception) -> JSONResponse:
    """A transaction was rolled back; unknown ids are reported as 404."""
    if "not found" in str(exc):
        return _error(status.HTTP_404_NOT_FOUND, str(exc), "not_found")
    return _error(status.HTTP_409_CONFLICT, str(exc), "conflict")


async def timeout_handler(request: Request, exc: Exception) -> JSONResponse:
    return _error(status.HTTP_504_GATEWAY_TIMEOUT, str(exc), "timeout")


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(NotFoundError, not_found_handler)
    app.add_exception_handler(PersistenceError, persistence_handler)
    app.add_exception_handler(TransactionError, transaction_handler)
    app.add_exception_handler(BatchTimeoutError, timeout_handler)
