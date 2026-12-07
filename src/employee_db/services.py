"""Business logic: SQL aggregates and transactional operations."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from employee_db.models import Department, Employee


class TransactionError(Exception):
    """A transactional operation failed; all its changes were rolled back."""


@dataclass(frozen=True, slots=True)
class PayrollStats:
    employees: int
    average: float
    maximum: float
    minimum: float
    total: float


@dataclass(frozen=True, slots=True)
class DepartmentStats:
    department: str
    employees: int
    average: float
    total: float


class EmployeeService:
    def __init__(self, session: Session) -> None:
        self.session = session

    # --- aggregates (COUNT, AVG, MAX, MIN, SUM) ---------------------------
    def payroll_stats(self, department_id: int | None = None) -> PayrollStats:
        statement = select(
            func.count(Employee.id),
            func.avg(Employee.salary),
            func.max(Employee.salary),
            func.min(Employee.salary),
            func.sum(Employee.salary),
        )
        if department_id is not None:
            statement = statement.where(Employee.department_id == department_id)
        count, average, maximum, minimum, total = self.session.execute(statement).one()
        return PayrollStats(
            int(count),
            round(float(average or 0), 2),
            float(maximum or 0),
            float(minimum or 0),
            float(total or 0),
        )

    def stats_by_department(self) -> list[DepartmentStats]:
        """JOIN + GROUP BY; departments without employees are included (LEFT JOIN)."""
        statement = (
            select(
                Department.name,
                func.count(Employee.id),
                func.coalesce(func.avg(Employee.salary), 0),
                func.coalesce(func.sum(Employee.salary), 0),
            )
            .outerjoin(Employee, Employee.department_id == Department.id)
            .group_by(Department.id)
            .order_by(func.coalesce(func.sum(Employee.salary), 0).desc())
        )
        return [
            DepartmentStats(name, int(count), round(float(avg), 2), float(total))
            for name, count, avg, total in self.session.execute(statement)
        ]

    def highest_paid(self) -> Employee | None:
        statement = select(Employee).order_by(Employee.salary.desc()).limit(1)
        return self.session.scalar(statement)

    # --- transactions -------------------------------------------------------
    def transfer_employees(
        self, employee_ids: Sequence[int], department_id: int
    ) -> list[Employee]:
        """Move several employees at once: all of them or none (atomicity)."""
        try:
            if self.session.get(Department, department_id) is None:
                raise TransactionError(f"Department {department_id} not found")
            moved = []
            for employee_id in employee_ids:
                employee = self.session.get(Employee, employee_id)
                if employee is None:
                    raise TransactionError(f"Employee {employee_id} not found")
                employee.department_id = department_id
                moved.append(employee)
            self.session.commit()
        except Exception:
            self.session.rollback()
            raise
        return moved

    def change_salaries(self, department_id: int, percent: float) -> float:
        """Raise (or cut) salaries of a whole department in one transaction.

        The CHECK constraint ``salary >= 0`` is verified by SQLite at flush;
        if any row violates it, nothing is saved.
        """
        try:
            employees = self.session.scalars(
                select(Employee).where(Employee.department_id == department_id)
            ).all()
            if not employees:
                raise TransactionError(f"Department {department_id} has no employees")
            for employee in employees:
                employee.salary = round(employee.salary * (1 + percent / 100), 2)
            self.session.flush()  # SQL UPDATEs are sent here
            self.session.commit()
        except IntegrityError as error:
            self.session.rollback()
            raise TransactionError(f"Salary change rejected: {error.orig}") from error
        except Exception:
            self.session.rollback()
            raise
        return sum(employee.salary for employee in employees)
