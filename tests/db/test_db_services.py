"""Integration tests: SQL aggregates and transactions (commit / rollback)."""

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from employee_db.database import make_session_factory
from employee_db.models import Department, Employee
from employee_db.repositories import EmployeeRepository
from employee_db.services import EmployeeService, TransactionError

pytestmark = pytest.mark.integration
Deps = dict[str, Department]


def test_payroll_aggregates(service: EmployeeService, seeded: Deps) -> None:
    stats = service.payroll_stats()
    assert stats.employees == 5
    assert stats.total == pytest.approx(260_000)
    assert stats.average == pytest.approx(52_000)
    assert (stats.maximum, stats.minimum) == (68_000, 31_000)
    it = service.payroll_stats(seeded["IT"].id)
    assert (it.employees, it.total, it.average) == (
        3,
        181_000,
        pytest.approx(60_333.33),
    )


def test_aggregates_of_empty_database(service: EmployeeService) -> None:
    stats = service.payroll_stats()
    assert (stats.employees, stats.average, stats.total) == (0, 0.0, 0.0)
    assert service.highest_paid() is None


def test_group_by_department(service: EmployeeService, seeded: Deps) -> None:
    rows = [(r.department, r.employees, r.total) for r in service.stats_by_department()]
    assert rows == [("IT", 3, 181_000), ("Finance", 2, 79_000), ("HR", 0, 0)]
    assert service.highest_paid().name == "Iryna Bondar"  # type: ignore[union-attr]


def test_transfer_commits_all_employees(
    service: EmployeeService, seeded: Deps, engine: Engine
) -> None:
    moved = service.transfer_employees([4, 5], seeded["HR"].id)
    assert [e.id for e in moved] == [4, 5]
    with make_session_factory(engine)() as other:  # durability: a new session
        hr = EmployeeRepository(other).find_by_department(seeded["HR"].id)
        assert {e.id for e in hr} == {4, 5}


@pytest.mark.parametrize(
    ("ids", "target", "message"),
    [([1, 999], "Finance", "Employee 999"), ([1, 2], None, "Department 999")],
    ids=["unknown-employee", "unknown-department"],
)
def test_transfer_rollback(
    service: EmployeeService,
    seeded: Deps,
    session: Session,
    ids: list[int],
    target: str | None,
    message: str,
) -> None:
    department_id = seeded[target].id if target else 999
    with pytest.raises(TransactionError, match=message):
        service.transfer_employees(ids, department_id)
    session.expire_all()
    assert session.get(Employee, 1).department_id == seeded["IT"].id  # type: ignore[union-attr]
    assert session.get(Employee, 2).department_id == seeded["IT"].id  # type: ignore[union-attr]


def test_salary_change_commit(service: EmployeeService, seeded: Deps) -> None:
    total = service.change_salaries(seeded["Finance"].id, 10)
    assert total == pytest.approx(79_000 * 1.1)
    assert service.payroll_stats(seeded["Finance"].id).total == pytest.approx(86_900)


def test_salary_change_rollback_on_check_constraint(
    service: EmployeeService, seeded: Deps, session: Session
) -> None:
    with pytest.raises(TransactionError, match="ck_employee_salary") as exc_info:
        service.change_salaries(seeded["IT"].id, -150)
    assert type(exc_info.value.__cause__).__name__ == "IntegrityError"
    session.expire_all()
    salaries = sorted(e.salary for e in seeded["IT"].employees)
    assert salaries == [52_000, 61_000, 68_000]  # nothing was saved


def test_salary_change_for_empty_department(
    service: EmployeeService, seeded: Deps
) -> None:
    with pytest.raises(TransactionError, match="has no employees"):
        service.change_salaries(seeded["HR"].id, 5)
