"""REST endpoints: employees, departments, statistics."""

from __future__ import annotations

import asyncio
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Path, Query, Request, Response, status

from employee_api.dependencies import (
    DepartmentsDep,
    EmployeesDep,
    ServiceDep,
    SettingsDep,
)
from employee_api.errors import BatchTimeoutError, NotFoundError
from employee_api.external_api import DepartmentStatisticsClient, RetryPolicy
from employee_api.schemas import (
    BatchFailure,
    BatchStatisticsRequest,
    BatchStatisticsResponse,
    DepartmentCreate,
    DepartmentResponse,
    DepartmentStatistics,
    EmployeeCreate,
    EmployeePage,
    EmployeeResponse,
    EmployeeUpdate,
    ErrorResponse,
    PayrollSummary,
    TransferRequest,
)
from employee_api.security import WriteAccess
from employee_db.models import Department, Employee
from employee_db.repositories import DepartmentRepository

router = APIRouter()
IdPath = Annotated[int, Path(gt=0, description="Resource identifier")]
Responses = dict[int | str, dict[str, Any]]
NOT_FOUND: Responses = {404: {"model": ErrorResponse, "description": "Not found"}}
UNAUTHORIZED: Responses = {401: {"description": "Missing or invalid X-API-Token"}}
CONFLICT: Responses = {409: {"model": ErrorResponse, "description": "Conflict"}}


def _department(departments: DepartmentRepository, department_id: int) -> Department:
    department = departments.get_by_id(department_id)
    if department is None:
        raise NotFoundError(f"Department {department_id} not found")
    return department


# --- employees ---------------------------------------------------------------
@router.get("/employees", response_model=EmployeePage, tags=["employees"])
async def list_employees(
    employees: EmployeesDep,
    department_id: Annotated[int | None, Query(gt=0)] = None,
    position: str | None = None,
    name: Annotated[str | None, Query(min_length=1, description="part of name")] = None,
    min_salary: Annotated[float | None, Query(ge=0)] = None,
    max_salary: Annotated[float | None, Query(ge=0)] = None,
    sort: Literal["id", "name", "salary"] = "id",
    order: Literal["asc", "desc"] = "asc",
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> EmployeePage:
    """List with filtering (query parameters), sorting and pagination."""
    if min_salary is not None and max_salary is not None and min_salary > max_salary:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "min_salary must not exceed max_salary"
        )
    items, total = employees.search(
        department_id=department_id,
        position=position,
        name=name,
        min_salary=min_salary,
        max_salary=max_salary,
        order_by=sort,
        descending=order == "desc",
        limit=limit,
        offset=offset,
    )
    return EmployeePage(
        items=[EmployeeResponse.model_validate(e) for e in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/employees/{employee_id}",
    response_model=EmployeeResponse,
    tags=["employees"],
    responses=NOT_FOUND,
)
async def get_employee(employee_id: IdPath, employees: EmployeesDep) -> Employee:
    employee = employees.get_by_id(employee_id)
    if employee is None:
        raise NotFoundError(f"Employee {employee_id} not found")
    return employee


@router.post(
    "/employees",
    response_model=EmployeeResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["employees"],
    responses=NOT_FOUND | CONFLICT | UNAUTHORIZED,
    dependencies=[WriteAccess],
)
async def create_employee(
    data: EmployeeCreate,
    response: Response,
    employees: EmployeesDep,
    departments: DepartmentsDep,
) -> Employee:
    _department(departments, data.department_id)
    employee = employees.add(Employee(**data.model_dump()))
    response.headers["Location"] = f"/employees/{employee.id}"
    return employee


@router.patch(
    "/employees/{employee_id}",
    response_model=EmployeeResponse,
    tags=["employees"],
    responses=NOT_FOUND | CONFLICT | UNAUTHORIZED,
    dependencies=[WriteAccess],
)
async def update_employee(
    employee_id: IdPath,
    data: EmployeeUpdate,
    employees: EmployeesDep,
    departments: DepartmentsDep,
) -> Employee:
    """Partial update: position, salary, transfer to another department..."""
    employee = employees.get_by_id(employee_id)
    if employee is None:
        raise NotFoundError(f"Employee {employee_id} not found")
    changes = data.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No fields to update")
    if "department_id" in changes:
        _department(departments, changes["department_id"])
    for field, value in changes.items():
        setattr(employee, field, value)
    return employees.add(employee)  # commit; IntegrityError -> 409


@router.delete(
    "/employees/{employee_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["employees"],
    responses=NOT_FOUND | UNAUTHORIZED,
    dependencies=[WriteAccess],
)
async def delete_employee(employee_id: IdPath, employees: EmployeesDep) -> None:
    if not employees.delete(employee_id):
        raise NotFoundError(f"Employee {employee_id} not found")


@router.post(
    "/employees/transfer",
    response_model=list[EmployeeResponse],
    tags=["employees"],
    responses=NOT_FOUND | UNAUTHORIZED,
    dependencies=[WriteAccess],
)
async def transfer_employees(
    data: TransferRequest, service: ServiceDep
) -> list[Employee]:
    """Transaction from lab 7: all employees are moved or none (rollback)."""
    return service.transfer_employees(data.employee_ids, data.department_id)


# --- departments ---------------------------------------------------------------
@router.get(
    "/departments", response_model=list[DepartmentResponse], tags=["departments"]
)
async def list_departments(departments: DepartmentsDep) -> list[Department]:
    return departments.get_all()


@router.post(
    "/departments",
    response_model=DepartmentResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["departments"],
    responses=CONFLICT | UNAUTHORIZED,
    dependencies=[WriteAccess],
)
async def create_department(
    data: DepartmentCreate, departments: DepartmentsDep
) -> Department:
    return departments.add(data.name)


@router.get(
    "/departments/{department_id}/employees",
    response_model=list[EmployeeResponse],
    tags=["departments"],
    responses=NOT_FOUND,
)
async def department_employees(
    department_id: IdPath, departments: DepartmentsDep, employees: EmployeesDep
) -> list[Employee]:
    _department(departments, department_id)
    return employees.find_by_department(department_id)


@router.get(
    "/departments/{department_id}/statistics",
    response_model=DepartmentStatistics,
    tags=["departments"],
    responses=NOT_FOUND,
)
async def department_statistics(
    department_id: IdPath,
    departments: DepartmentsDep,
    service: ServiceDep,
    settings: SettingsDep,
) -> DepartmentStatistics:
    """Average, maximum, minimum salary and payroll of one department."""
    department = _department(departments, department_id)
    if settings.stats_delay > 0:  # simulated latency of a slow report
        await asyncio.sleep(settings.stats_delay)
    stats = service.payroll_stats(department_id)
    return DepartmentStatistics(
        department_id=department.id,
        department=department.name,
        employees=stats.employees,
        average_salary=stats.average,
        max_salary=stats.maximum,
        min_salary=stats.minimum,
        payroll=stats.total,
    )


@router.get("/statistics/payroll", response_model=PayrollSummary, tags=["departments"])
async def payroll_summary(service: ServiceDep) -> PayrollSummary:
    stats = service.payroll_stats()
    best = service.highest_paid()
    return PayrollSummary(
        employees=stats.employees,
        average_salary=stats.average,
        max_salary=stats.maximum,
        min_salary=stats.minimum,
        payroll=stats.total,
        highest_paid=best.name if best else None,
    )


# --- batch (asyncio) -------------------------------------------------------------
@router.post(
    "/departments/statistics/batch",
    response_model=BatchStatisticsResponse,
    tags=["batch"],
    responses={504: {"model": ErrorResponse, "description": "Timeout"}},
)
async def batch_statistics(
    data: BatchStatisticsRequest, request: Request, settings: SettingsDep
) -> BatchStatisticsResponse:
    """Statistics of several departments loaded concurrently over HTTP.

    asyncio.Task per department + gather(), Semaphore limits parallel requests,
    every request has a timeout and is retried with exponential backoff.
    """
    client = DepartmentStatisticsClient(
        request.app.state.http_client,
        concurrency=settings.concurrency,
        timeout=settings.request_timeout,
        retry=RetryPolicy(settings.retries, settings.backoff),
    )
    try:
        batch = await asyncio.wait_for(
            client.fetch_many(data.department_ids), timeout=settings.batch_timeout
        )
    except TimeoutError as error:
        raise BatchTimeoutError(
            f"Batch operation timed out after {settings.batch_timeout} s"
        ) from error
    return BatchStatisticsResponse(
        results=[DepartmentStatistics(**item) for item in batch.results],
        failed=[BatchFailure(department_id=d, error=e) for d, e in batch.failed],
        concurrency_limit=client.concurrency,
        max_concurrent_requests=client.max_active,
        elapsed_seconds=batch.elapsed,
    )
