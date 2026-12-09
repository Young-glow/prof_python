"""Integration tests: repositories + SQLAlchemy + SQLite (CRUD, filters, constraints)."""

from datetime import date

import pytest
from sqlalchemy.orm import Session

from employee_db.models import Department, Employee
from employee_db.repositories import (
    DepartmentRepository,
    EmployeeRepository,
    PersistenceError,
)

pytestmark = pytest.mark.integration
Deps = dict[str, Department]


# --- Department CRUD ---------------------------------------------------------
def test_department_crud(departments: DepartmentRepository) -> None:
    it = departments.add("  IT ")
    assert it.id is not None and it.name == "IT"  # Create
    assert departments.get_by_name("IT") is it  # Read
    assert departments.rename(it.id, "Engineering") is not None  # Update
    assert departments.get_by_id(it.id).name == "Engineering"  # type: ignore[union-attr]
    assert departments.delete(it.id) is True  # Delete
    assert departments.get_by_id(it.id) is None
    assert departments.delete(it.id) is False
    assert departments.rename(999, "X") is None


def test_get_or_create_and_sorted_list(departments: DepartmentRepository) -> None:
    sales = departments.get_or_create("Sales")
    assert departments.get_or_create("Sales") is sales
    departments.add("Finance")
    assert [d.name for d in departments.get_all()] == ["Finance", "Sales"]
    assert departments.count() == 2


@pytest.mark.parametrize("name", ["IT", "   "], ids=["duplicate", "blank"])
def test_department_constraints(departments: DepartmentRepository, name: str) -> None:
    departments.add("IT")
    with pytest.raises(PersistenceError, match="UNIQUE|CHECK"):
        departments.add(name)
    assert departments.count() == 1  # the session was rolled back and still works


# --- Employee CRUD -----------------------------------------------------------
def test_create_employee(employees: EmployeeRepository, seeded: Deps) -> None:
    saved = employees.add(
        Employee(
            name="Olena Kravets",
            position="Recruiter",
            salary=30_000,
            department_id=seeded["HR"].id,
            hire_date=date(2026, 12, 7),
        )
    )
    assert saved.id == 6
    assert saved.department.name == "HR"
    assert saved.hire_date == date(2026, 12, 7)


def test_read_employee(employees: EmployeeRepository, seeded: Deps) -> None:
    loaded = employees.get_by_id(2)
    assert loaded is not None and loaded.name == "Iryna Bondar"
    assert employees.get_by_id(999) is None
    assert employees.count() == 5


def test_update_salary_position_and_department(
    employees: EmployeeRepository, seeded: Deps, session: Session
) -> None:
    assert employees.update_salary(1, 55_500).salary == 55_500  # type: ignore[union-attr]
    assert (
        employees.update_position(1, "Senior Developer").position == "Senior Developer"
    )  # type: ignore[union-attr]
    moved = employees.move(1, seeded["HR"].id)
    assert moved is not None and moved.department.name == "HR"
    session.expire_all()  # read the values back from the database
    stored = employees.get_by_id(1)
    assert (stored.salary, stored.position, stored.department_id) == (  # type: ignore[union-attr]
        55_500,
        "Senior Developer",
        seeded["HR"].id,
    )
    assert employees.update_salary(999, 1) is None
    assert employees.update_position(999, "x") is None
    assert employees.move(999, 1) is None


def test_delete_employee(employees: EmployeeRepository, seeded: Deps) -> None:
    assert employees.delete(5) is True
    assert employees.get_by_id(5) is None
    assert employees.delete(5) is False
    assert employees.count() == 4


# --- search, filters, sorting, pagination -------------------------------------
def test_find_by_department(employees: EmployeeRepository, seeded: Deps) -> None:
    it = employees.find_by_department(seeded["IT"].id)
    assert [e.name for e in it] == ["Anna Koval", "Dmytro Savchenko", "Iryna Bondar"]
    assert [e.name for e in employees.find_by_department_name("Finance")] == [
        "Kateryna Moroz",
        "Oleh Melnyk",
    ]
    assert employees.find_by_department(seeded["HR"].id) == []
    assert employees.find_by_department_name("Marketing") == []


def test_relationship_department_employees(seeded: Deps) -> None:
    assert [e.id for e in seeded["IT"].employees] == [1, 2, 3]


def test_find_by_name_and_composite_filter(
    employees: EmployeeRepository, seeded: Deps
) -> None:
    assert [e.name for e in employees.find_by_name("ko")] == [
        "Anna Koval",
        "Dmytro Savchenko",
    ]
    assert [e.id for e in employees.filter(min_salary=50_000)] == [2, 3, 1]
    assert [e.id for e in employees.filter(min_salary=40_000, max_salary=60_000)] == [
        1,
        5,
    ]
    assert [e.id for e in employees.filter(position="Accountant")] == [4]
    assert len(employees.filter()) == 5


@pytest.mark.parametrize(
    ("kwargs", "expected_ids"),
    [
        ({}, [1, 2, 3, 4, 5]),
        ({"order_by": "salary"}, [4, 5, 1, 3, 2]),
        ({"order_by": "salary", "descending": True, "limit": 2}, [2, 3]),
        ({"order_by": "name", "limit": 2, "offset": 2}, [2, 5]),
    ],
    ids=["default", "by-salary", "top-2", "page-2"],
)
def test_sorting_and_pagination(
    employees: EmployeeRepository,
    seeded: Deps,
    kwargs: dict[str, object],
    expected_ids: list[int],
) -> None:
    assert [e.id for e in employees.get_all(**kwargs)] == expected_ids  # type: ignore[arg-type]


# --- constraints enforced by SQLite --------------------------------------------
def test_check_constraint_negative_salary(
    employees: EmployeeRepository, seeded: Deps
) -> None:
    with pytest.raises(PersistenceError, match="ck_employee_salary") as exc_info:
        employees.update_salary(1, -1)
    assert type(exc_info.value.__cause__).__name__ == "IntegrityError"
    assert employees.get_by_id(1).salary == 52_000  # type: ignore[union-attr]


def test_foreign_key_is_enforced(employees: EmployeeRepository, seeded: Deps) -> None:
    with pytest.raises(PersistenceError, match="FOREIGN KEY"):
        employees.add(Employee(name="Ghost", position="-", salary=1, department_id=999))
    assert employees.count() == 5


def test_department_with_employees_cannot_be_deleted(
    departments: DepartmentRepository, employees: EmployeeRepository, seeded: Deps
) -> None:
    with pytest.raises(PersistenceError, match="FOREIGN KEY"):
        departments.delete(seeded["IT"].id)
    assert departments.get_by_name("IT") is not None
    assert len(employees.find_by_department(seeded["IT"].id)) == 3
    assert departments.delete(seeded["HR"].id) is True  # empty department is fine
