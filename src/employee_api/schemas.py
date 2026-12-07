"""Pydantic schemas: request validation and JSON responses."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_SALARY = 1_000_000


class EmployeeCreate(BaseModel):
    """Body of POST /employees."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str = Field(min_length=2, max_length=100, examples=["Olena Kravets"])
    position: str = Field(min_length=2, max_length=100, examples=["Recruiter"])
    salary: float = Field(ge=0, le=MAX_SALARY, examples=[30000])
    department_id: int = Field(gt=0, examples=[3])
    hire_date: date | None = Field(default=None, examples=["2026-12-07"])

    @field_validator("hire_date")
    @classmethod
    def not_in_future(cls, value: date | None) -> date | None:
        if value is not None and value > date.today():
            raise ValueError("hire_date cannot be in the future")
        return value


class EmployeeUpdate(BaseModel):
    """Body of PATCH /employees/{id}: every field is optional."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str | None = Field(default=None, min_length=2, max_length=100)
    position: str | None = Field(default=None, min_length=2, max_length=100)
    salary: float | None = Field(default=None, ge=0, le=MAX_SALARY)
    department_id: int | None = Field(default=None, gt=0)
    hire_date: date | None = None


class EmployeeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    position: str
    salary: float
    department_id: int
    hire_date: date | None


class EmployeePage(BaseModel):
    """Paginated list."""

    items: list[EmployeeResponse]
    total: int
    limit: int
    offset: int


class DepartmentCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str = Field(min_length=2, max_length=50, examples=["Marketing"])


class DepartmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


class DepartmentStatistics(BaseModel):
    department_id: int
    department: str
    employees: int
    average_salary: float
    max_salary: float
    min_salary: float
    payroll: float


class PayrollSummary(BaseModel):
    employees: int
    average_salary: float
    max_salary: float
    min_salary: float
    payroll: float
    highest_paid: str | None


class TransferRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_ids: list[int] = Field(min_length=1, max_length=100)
    department_id: int = Field(gt=0)


class BatchStatisticsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    department_ids: list[int] = Field(min_length=1, max_length=50)

    @field_validator("department_ids")
    @classmethod
    def unique_positive(cls, value: list[int]) -> list[int]:
        if any(item <= 0 for item in value):
            raise ValueError("department ids must be positive")
        if len(set(value)) != len(value):
            raise ValueError("department ids must be unique")
        return value


class BatchFailure(BaseModel):
    department_id: int
    error: str


class BatchStatisticsResponse(BaseModel):
    results: list[DepartmentStatistics]
    failed: list[BatchFailure]
    concurrency_limit: int
    max_concurrent_requests: int
    elapsed_seconds: float


class ErrorResponse(BaseModel):
    """Structured error body used by the custom exception handlers."""

    detail: str
    code: Literal["not_found", "conflict", "constraint_violation", "timeout"]
