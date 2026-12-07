"""FastAPI dependencies (dependency injection)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from employee_api.config import Settings
from employee_db.repositories import DepartmentRepository, EmployeeRepository
from employee_db.services import EmployeeService


def get_session(request: Request) -> Iterator[Session]:
    """One database session per HTTP request, always closed afterwards."""
    session: Session = request.app.state.session_factory()
    try:
        yield session
    finally:
        session.close()


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


SessionDep = Annotated[Session, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


def get_employees(session: SessionDep) -> EmployeeRepository:
    return EmployeeRepository(session)


def get_departments(session: SessionDep) -> DepartmentRepository:
    return DepartmentRepository(session)


def get_service(session: SessionDep) -> EmployeeService:
    return EmployeeService(session)


EmployeesDep = Annotated[EmployeeRepository, Depends(get_employees)]
DepartmentsDep = Annotated[DepartmentRepository, Depends(get_departments)]
ServiceDep = Annotated[EmployeeService, Depends(get_service)]
