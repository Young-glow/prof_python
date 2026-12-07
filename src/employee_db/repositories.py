"""Repository Pattern: the only place that knows how data is stored."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Generic, Literal, TypeVar

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from employee_db.models import Base, Department, Employee

ModelT = TypeVar("ModelT", bound=Base)
SortField = Literal["id", "name", "salary"]


class PersistenceError(Exception):
    """A database constraint was violated (wrapped IntegrityError)."""


class SqlAlchemyRepository(Generic[ModelT]):
    """Generic repository with the operations shared by all tables."""

    model: type[ModelT]

    def __init__(self, session: Session) -> None:
        self.session = session

    def _save(self, item: ModelT) -> ModelT:
        """INSERT/UPDATE + commit; on a constraint error roll back and re-raise."""
        try:
            self.session.add(item)
            self.session.commit()
        except IntegrityError as error:
            self.session.rollback()
            raise PersistenceError(str(error.orig)) from error
        self.session.refresh(item)
        return item

    def get_by_id(self, item_id: int) -> ModelT | None:
        return self.session.get(self.model, item_id)

    def count(self) -> int:
        statement = select(func.count()).select_from(self.model)
        return int(self.session.scalar(statement) or 0)

    def delete(self, item_id: int) -> bool:
        item = self.get_by_id(item_id)
        if item is None:
            return False
        try:
            self.session.delete(item)
            self.session.commit()
        except IntegrityError as error:
            self.session.rollback()
            raise PersistenceError(str(error.orig)) from error
        return True


class DepartmentRepository(SqlAlchemyRepository[Department]):
    model = Department

    def add(self, name: str) -> Department:
        return self._save(Department(name=name.strip()))

    def get_by_name(self, name: str) -> Department | None:
        return self.session.scalar(select(Department).where(Department.name == name))

    def get_or_create(self, name: str) -> Department:
        return self.get_by_name(name) or self.add(name)

    def get_all(self) -> list[Department]:
        return list(self.session.scalars(select(Department).order_by(Department.name)))

    def rename(self, department_id: int, new_name: str) -> Department | None:
        department = self.get_by_id(department_id)
        if department is None:
            return None
        department.name = new_name.strip()
        return self._save(department)


class EmployeeRepository(SqlAlchemyRepository[Employee]):
    model = Employee

    def add(self, employee: Employee) -> Employee:
        return self._save(employee)

    def add_many(self, employees: Sequence[Employee]) -> list[Employee]:
        return [self.add(employee) for employee in employees]

    def get_all(
        self,
        *,
        order_by: SortField = "id",
        descending: bool = False,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[Employee]:
        """Sorting and pagination are done by SQL (ORDER BY ... LIMIT ... OFFSET)."""
        column = getattr(Employee, order_by)
        statement = select(Employee).order_by(
            column.desc() if descending else column, Employee.id
        )
        if limit is not None:
            statement = statement.limit(limit)
        return list(self.session.scalars(statement.offset(offset)))

    def find_by_department(self, department_id: int) -> list[Employee]:
        statement = (
            select(Employee)
            .where(Employee.department_id == department_id)
            .order_by(Employee.name)
        )
        return list(self.session.scalars(statement))

    def find_by_department_name(self, name: str) -> list[Employee]:
        """JOIN employees with departments."""
        statement = (
            select(Employee)
            .join(Department, Employee.department_id == Department.id)
            .where(Department.name == name)
            .order_by(Employee.name)
        )
        return list(self.session.scalars(statement))

    def find_by_name(self, fragment: str) -> list[Employee]:
        statement = select(Employee).where(Employee.name.ilike(f"%{fragment}%"))
        return list(self.session.scalars(statement.order_by(Employee.name)))

    def filter(
        self,
        *,
        min_salary: float | None = None,
        max_salary: float | None = None,
        position: str | None = None,
    ) -> list[Employee]:
        """Composite filter: only the given conditions are added to WHERE."""
        statement = select(Employee)
        if min_salary is not None:
            statement = statement.where(Employee.salary >= min_salary)
        if max_salary is not None:
            statement = statement.where(Employee.salary <= max_salary)
        if position is not None:
            statement = statement.where(Employee.position == position)
        return list(self.session.scalars(statement.order_by(Employee.salary.desc())))

    def search(
        self,
        *,
        department_id: int | None = None,
        position: str | None = None,
        name: str | None = None,
        min_salary: float | None = None,
        max_salary: float | None = None,
        order_by: SortField = "id",
        descending: bool = False,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[Employee], int]:
        """Filtering + sorting + pagination in SQL; returns (page, total)."""
        conditions = []
        if department_id is not None:
            conditions.append(Employee.department_id == department_id)
        if position is not None:
            conditions.append(Employee.position == position)
        if name is not None:
            conditions.append(Employee.name.ilike(f"%{name}%"))
        if min_salary is not None:
            conditions.append(Employee.salary >= min_salary)
        if max_salary is not None:
            conditions.append(Employee.salary <= max_salary)
        count = select(func.count()).select_from(Employee).where(*conditions)
        total = int(self.session.scalar(count) or 0)
        column = getattr(Employee, order_by)
        statement = (
            select(Employee)
            .where(*conditions)
            .order_by(column.desc() if descending else column, Employee.id)
            .limit(limit)
            .offset(offset)
        )
        return list(self.session.scalars(statement)), total

    def update_salary(self, employee_id: int, salary: float) -> Employee | None:
        employee = self.get_by_id(employee_id)
        if employee is None:
            return None
        employee.salary = salary
        return self._save(employee)

    def update_position(self, employee_id: int, position: str) -> Employee | None:
        employee = self.get_by_id(employee_id)
        if employee is None:
            return None
        employee.position = position
        return self._save(employee)

    def move(self, employee_id: int, department_id: int) -> Employee | None:
        employee = self.get_by_id(employee_id)
        if employee is None:
            return None
        employee.department_id = department_id
        return self._save(employee)
