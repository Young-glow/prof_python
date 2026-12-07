"""ORM models: departments 1 --- * employees."""

from __future__ import annotations

from datetime import date

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    Integer,
    Numeric,
    String,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Department(Base):
    __tablename__ = "departments"
    __table_args__ = (
        CheckConstraint("length(trim(name)) > 0", name="ck_department_name"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)

    # passive_deletes="all": the ORM does not touch employees on delete,
    # so the database itself enforces ON DELETE RESTRICT
    employees: Mapped[list[Employee]] = relationship(
        back_populates="department", order_by="Employee.id", passive_deletes="all"
    )

    def __repr__(self) -> str:
        return f"Department(id={self.id!r}, name={self.name!r})"


class Employee(Base):
    __tablename__ = "employees"
    __table_args__ = (
        CheckConstraint("salary >= 0", name="ck_employee_salary"),
        CheckConstraint("length(trim(name)) > 0", name="ck_employee_name"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    position: Mapped[str] = mapped_column(String(100), nullable=False)
    salary: Mapped[float] = mapped_column(
        Numeric(12, 2, asdecimal=False), nullable=False
    )
    department_id: Mapped[int] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    # added by migration 0002_add_employee_hire_date
    hire_date: Mapped[date | None] = mapped_column(Date, nullable=True)

    department: Mapped[Department] = relationship(back_populates="employees")

    def __repr__(self) -> str:
        return (
            f"Employee(id={self.id!r}, name={self.name!r}, "
            f"department_id={self.department_id!r})"
        )
