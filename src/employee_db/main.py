"""CLI of the persistence layer (laboratory work 7, variant 6)."""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from sqlalchemy import delete, inspect
from sqlalchemy.orm import Session

from employee_db import dbapi
from employee_db.database import make_engine, make_session_factory
from employee_db.models import Department, Employee
from employee_db.repositories import (
    DepartmentRepository,
    EmployeeRepository,
    PersistenceError,
)
from employee_db.services import EmployeeService, TransactionError

SEED: list[tuple[str, str, str, float, date]] = [
    ("Anna Koval", "Python Developer", "IT", 52_000, date(2021, 3, 1)),
    ("Iryna Bondar", "Team Lead", "IT", 68_000, date(2019, 9, 16)),
    ("Dmytro Savchenko", "DevOps Engineer", "IT", 61_000, date(2020, 5, 4)),
    ("Taras Lysenko", "QA Engineer", "IT", 38_000, date(2023, 1, 10)),
    ("Oleh Melnyk", "Accountant", "Finance", 31_000, date(2022, 2, 7)),
    ("Kateryna Moroz", "Financial Analyst", "Finance", 47_000, date(2018, 11, 19)),
    ("Sofiia Hnatiuk", "HR Specialist", "HR", 27_500, date(2024, 4, 1)),
    ("Nazar Levchenko", "Sales Representative", "Sales", 33_000, date(2022, 8, 22)),
]


def money(value: float) -> str:
    return f"{value:,.2f}".replace(",", " ")


def title(text: str) -> None:
    print(f"\n=== {text} ===")


def print_employees(employees: list[Employee]) -> None:
    print(
        f"{'ID':>3}  {'Name':<18} {'Position':<21} {'Department':<10} "
        f"{'Salary':>10}  Hire date"
    )
    for e in employees:
        hired = e.hire_date.isoformat() if e.hire_date else "-"
        print(
            f"{e.id:>3}  {e.name:<18} {e.position:<21} {e.department.name:<10} "
            f"{money(e.salary):>10}  {hired}"
        )


def seed(session: Session) -> None:
    """Start from a known state: delete all rows and insert the demo data."""
    session.execute(delete(Employee))
    session.execute(delete(Department))
    session.commit()
    departments = DepartmentRepository(session)
    employees = EmployeeRepository(session)
    for name, position, department, salary, hired in SEED:
        dep = departments.get_or_create(department)
        employees.add(
            Employee(
                name=name,
                position=position,
                salary=salary,
                department_id=dep.id,
                hire_date=hired,
            )
        )


def demo(session: Session, db_path: Path) -> None:
    departments = DepartmentRepository(session)
    employees = EmployeeRepository(session)
    service = EmployeeService(session)

    title("Seed data")
    seed(session)
    print(f"departments={departments.count()}, employees={employees.count()}")

    title("CREATE")
    hr = departments.get_or_create("HR")
    new = employees.add(
        Employee(
            name="Olena Kravets",
            position="Recruiter",
            salary=30_000,
            department_id=hr.id,
            hire_date=date(2026, 12, 7),
        )
    )
    print("added:", new)

    title("READ")
    found = employees.get_by_id(new.id)
    print("get_by_id:", found, "->", found.department.name if found else None)
    print_employees(employees.get_all())

    title("Search by department (ORM JOIN)")
    print([e.name for e in employees.find_by_department_name("IT")])

    title("UPDATE")
    updated = employees.update_salary(new.id, 32_500)
    print("salary  :", money(updated.salary) if updated else None)
    updated = employees.update_position(new.id, "Senior Recruiter")
    print("position:", updated.position if updated else None)
    sales = departments.get_or_create("Sales")
    moved = employees.move(new.id, sales.id)
    print("moved to:", moved.department.name if moved else None)

    title("Constraints (IntegrityError -> PersistenceError)")
    for action in (
        lambda: departments.add("IT"),
        lambda: employees.update_salary(new.id, -100),
        lambda: departments.delete(hr.id),
    ):
        try:
            action()
        except PersistenceError as error:
            print("rejected:", error)

    title("DELETE")
    print(
        "delete:", employees.delete(new.id), "| get_by_id:", employees.get_by_id(new.id)
    )

    title("Transaction 1: transfer employees (commit)")
    it = departments.get_or_create("IT")
    finance = departments.get_or_create("Finance")
    ids = [e.id for e in employees.find_by_department_name("Finance")]
    service.transfer_employees(ids, it.id)
    print(f"moved ids {ids} to IT -> IT has {len(employees.find_by_department(it.id))}")

    title("Transaction 2: transfer with an unknown id (rollback)")
    anna = employees.find_by_name("Anna")[0]
    try:
        service.transfer_employees([anna.id, 999], finance.id)
    except TransactionError as error:
        print("rolled back:", error)
    session.expire_all()
    print("Anna is still in:", employees.get_by_id(anna.id).department.name)  # type: ignore[union-attr]

    title("Transaction 3: salary change for a department")
    print("IT +10% -> new IT payroll:", money(service.change_salaries(it.id, 10)))
    try:
        service.change_salaries(it.id, -150)
    except TransactionError as error:
        print("rolled back:", error)
    print("IT payroll after rollback:", money(service.payroll_stats(it.id).total))

    show_stats(service)
    title("DB-API parameterized query: find_employees_by_department('IT')")
    for row in dbapi.find_employees_by_department(db_path, "IT"):
        print(" ", row)


def show_stats(service: EmployeeService) -> None:
    title("Aggregates: COUNT, AVG, MAX, MIN, SUM")
    stats = service.payroll_stats()
    print(
        f"employees={stats.employees}  average={money(stats.average)}  "
        f"max={money(stats.maximum)}  min={money(stats.minimum)}  "
        f"payroll={money(stats.total)}"
    )
    best = service.highest_paid()
    print("highest paid:", best.name if best else "-")
    title("GROUP BY department (LEFT JOIN)")
    print(f"{'Department':<10} {'Staff':>5} {'Average':>11} {'Payroll':>12}")
    for row in service.stats_by_department():
        print(
            f"{row.department:<10} {row.employees:>5} {money(row.average):>11} "
            f"{money(row.total):>12}"
        )


def show_dbapi(db_path: Path, department: str) -> None:
    title(f"DB-API: SELECT ... WHERE departments.name = ?   params=({department!r},)")
    for row in dbapi.find_employees_by_department(db_path, department):
        print(" ", row)
    attack = f"{department}' OR '1'='1"
    print(f"\nInjection attempt {attack!r}:")
    print("  parameterized ->", dbapi.find_employees_by_department(db_path, attack))
    leaked = dbapi.find_employees_unsafe(db_path, attack)
    print(f"  f-string (unsafe) -> {len(leaked)} rows leaked from all departments")


def show_sql(db_path: Path, sql: str) -> None:
    columns, rows = dbapi.run_select(db_path, sql)
    widths = [
        max([len(c)] + [len(str(r[i])) for r in rows]) for i, c in enumerate(columns)
    ]
    print(" | ".join(c.ljust(w) for c, w in zip(columns, widths, strict=True)))
    print("-+-".join("-" * w for w in widths))
    for row in rows:
        print(" | ".join(str(v).ljust(w) for v, w in zip(row, widths, strict=True)))
    print(f"({len(rows)} rows)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lab 7: employees in SQLite")
    parser.add_argument("--db", type=Path, default=Path("employees.db"))
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("demo", help="CRUD, transactions, aggregates")
    listing = sub.add_parser("list", help="list employees")
    listing.add_argument("--department")
    listing.add_argument("--sort", choices=("id", "name", "salary"), default="id")
    listing.add_argument("--desc", action="store_true")
    listing.add_argument("--limit", type=int)
    listing.add_argument("--offset", type=int, default=0)
    sub.add_parser("stats", help="aggregates")
    search = sub.add_parser("dbapi", help="DB-API search by department")
    search.add_argument("department")
    sql = sub.add_parser("sql", help="run a read-only SELECT")
    sql.add_argument("query")
    args = parser.parse_args(argv)

    engine = make_engine(f"sqlite:///{args.db.as_posix()}")
    try:
        if not inspect(engine).has_table("employees"):
            print(
                f"Database {args.db} has no tables. Run: alembic upgrade head",
                file=sys.stderr,
            )
            return 1
        with make_session_factory(engine)() as session:
            repository = EmployeeRepository(session)
            if args.command == "demo":
                demo(session, args.db)
            elif args.command == "list":
                if args.department:
                    print_employees(repository.find_by_department_name(args.department))
                else:
                    print_employees(
                        repository.get_all(
                            order_by=args.sort,
                            descending=args.desc,
                            limit=args.limit,
                            offset=args.offset,
                        )
                    )
            elif args.command == "stats":
                show_stats(EmployeeService(session))
    finally:
        engine.dispose()
    if args.command == "dbapi":
        show_dbapi(args.db, args.department)
    elif args.command == "sql":
        show_sql(args.db, args.query)
    return 0


if __name__ == "__main__":
    sys.exit(main())
