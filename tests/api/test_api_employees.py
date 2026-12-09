"""API integration tests: endpoints + Pydantic + repositories + SQLite."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration
NEW = {
    "name": "Olena Kravets",
    "position": "Recruiter",
    "salary": 30000,
    "department_id": 3,
    "hire_date": "2026-01-12",
}


def test_root_and_documentation(client: TestClient) -> None:
    assert client.get("/").json()["message"] == "Employee Manager API is running"
    assert client.get("/docs").status_code == 200
    schema = client.get("/openapi.json").json()
    assert schema["info"]["title"] == "Employee Manager API"
    assert "/departments/{department_id}/statistics" in schema["paths"]


# --- GET list: query parameters, sorting, pagination --------------------------------
def test_list_employees_default_page(client: TestClient) -> None:
    page = client.get("/employees").json()
    assert (page["total"], page["limit"], page["offset"]) == (5, 20, 0)
    assert [e["id"] for e in page["items"]] == [1, 2, 3, 4, 5]


@pytest.mark.parametrize(
    ("params", "expected_ids", "total"),
    [
        ({"department_id": 2}, [4, 5], 2),
        ({"min_salary": 50000, "max_salary": 62000}, [1, 3], 2),
        ({"name": "ko"}, [1, 3], 2),
        ({"position": "Team Lead"}, [2], 1),
        ({"sort": "salary", "order": "desc", "limit": 2}, [2, 3], 5),
        ({"sort": "name", "limit": 2, "offset": 2}, [2, 5], 5),
    ],
    ids=["department", "salary-range", "name", "position", "top-2", "page-2"],
)
def test_list_filters(
    client: TestClient, params: dict[str, Any], expected_ids: list[int], total: int
) -> None:
    response = client.get("/employees", params=params)
    assert response.status_code == 200
    assert [e["id"] for e in response.json()["items"]] == expected_ids
    assert response.json()["total"] == total


@pytest.mark.parametrize(
    ("params", "code"),
    [
        ({"limit": 0}, 422),
        ({"limit": 101}, 422),
        ({"sort": "age"}, 422),
        ({"department_id": 0}, 422),
        ({"min_salary": 9, "max_salary": 1}, 400),
    ],
    ids=["limit-0", "limit-101", "bad-sort", "dept-0", "min>max"],
)
def test_list_invalid_query(
    client: TestClient, params: dict[str, Any], code: int
) -> None:
    assert client.get("/employees", params=params).status_code == code


# --- GET by id (path parameter) -----------------------------------------------------
def test_get_employee(client: TestClient) -> None:
    response = client.get("/employees/2")
    assert response.status_code == 200
    assert response.json() == {
        "id": 2,
        "name": "Iryna Bondar",
        "position": "Team Lead",
        "salary": 68000.0,
        "department_id": 1,
        "hire_date": "2024-01-15",
    }


def test_get_missing_employee_structured_error(client: TestClient) -> None:
    response = client.get("/employees/999")
    assert response.status_code == 404
    assert response.json() == {"detail": "Employee 999 not found", "code": "not_found"}
    assert client.get("/employees/0").status_code == 422
    assert client.get("/employees/abc").status_code == 422


# --- POST -----------------------------------------------------------------------
def test_create_employee(client: TestClient) -> None:
    response = client.post("/employees", json=NEW)
    assert response.status_code == 201
    created = response.json()
    assert created["id"] == 6 and created["name"] == "Olena Kravets"
    assert response.headers["location"] == "/employees/6"
    assert client.get("/employees/6").json() == created  # really stored


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"name": "A"}, "name"),
        ({"salary": -1}, "salary"),
        ({"salary": 1_000_001}, "salary"),
        ({"department_id": 0}, "department_id"),
        ({"hire_date": "2999-01-01"}, "hire_date"),
        ({"bonus": 5}, "bonus"),
    ],
    ids=[
        "short-name",
        "negative-salary",
        "huge-salary",
        "dept-0",
        "future-date",
        "extra-field",
    ],
)
def test_create_validation_422(
    client: TestClient, changes: dict[str, Any], field: str
) -> None:
    response = client.post("/employees", json={**NEW, **changes})
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"][-1] == field
    assert client.get("/employees").json()["total"] == 5


def test_create_missing_field_and_unknown_department(client: TestClient) -> None:
    body = {k: v for k, v in NEW.items() if k != "salary"}
    assert client.post("/employees", json=body).status_code == 422
    response = client.post("/employees", json={**NEW, "department_id": 77})
    assert response.status_code == 404
    assert response.json()["detail"] == "Department 77 not found"


# --- PATCH ----------------------------------------------------------------------
def test_patch_position_and_salary(client: TestClient) -> None:
    response = client.patch(
        "/employees/1", json={"position": "Senior Developer", "salary": 57200}
    )
    assert response.status_code == 200
    data = response.json()
    assert (data["position"], data["salary"], data["name"]) == (
        "Senior Developer",
        57200.0,
        "Anna Koval",
    )


def test_patch_transfer_to_other_department(client: TestClient) -> None:
    assert client.patch("/employees/4", json={"department_id": 3}).status_code == 200
    names = [e["name"] for e in client.get("/departments/3/employees").json()]
    assert names == ["Oleh Melnyk"]


@pytest.mark.parametrize(
    ("employee_id", "body", "code"),
    [
        (999, {"salary": 1}, 404),
        (1, {"department_id": 77}, 404),
        (1, {}, 400),
        (1, {"salary": -10}, 422),
        (1, {"department_id": "x"}, 422),
    ],
    ids=["missing-employee", "missing-department", "empty", "negative", "bad-type"],
)
def test_patch_errors(
    client: TestClient, employee_id: int, body: dict[str, Any], code: int
) -> None:
    assert client.patch(f"/employees/{employee_id}", json=body).status_code == code
    assert client.get("/employees/1").json()["salary"] == 52000.0


# --- DELETE ---------------------------------------------------------------------
def test_delete_employee(client: TestClient) -> None:
    response = client.delete("/employees/5")
    assert response.status_code == 204 and response.content == b""
    assert client.get("/employees/5").status_code == 404
    assert client.delete("/employees/5").status_code == 404


# --- departments and statistics ---------------------------------------------------
def test_departments(client: TestClient) -> None:
    assert [d["name"] for d in client.get("/departments").json()] == [
        "Finance",
        "HR",
        "IT",
    ]
    created = client.post("/departments", json={"name": "Sales"})
    assert created.status_code == 201 and created.json() == {"id": 4, "name": "Sales"}
    duplicate = client.post("/departments", json={"name": "IT"})
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "constraint_violation"


def test_department_employees(client: TestClient) -> None:
    it = client.get("/departments/1/employees").json()
    assert [e["name"] for e in it] == ["Anna Koval", "Dmytro Savchenko", "Iryna Bondar"]
    assert client.get("/departments/3/employees").json() == []
    assert client.get("/departments/9/employees").status_code == 404


def test_department_statistics(client: TestClient) -> None:
    stats = client.get("/departments/1/statistics").json()
    assert stats["department"] == "IT" and stats["employees"] == 3
    assert stats["average_salary"] == pytest.approx(60_333.33)
    assert (stats["max_salary"], stats["min_salary"], stats["payroll"]) == (
        68000,
        52000,
        181000,
    )
    empty = client.get("/departments/3/statistics").json()
    assert (empty["employees"], empty["payroll"]) == (0, 0)
    assert client.get("/departments/9/statistics").status_code == 404


def test_payroll_summary(client: TestClient) -> None:
    summary = client.get("/statistics/payroll").json()
    assert summary == {
        "employees": 5,
        "average_salary": 52000.0,
        "max_salary": 68000.0,
        "min_salary": 31000.0,
        "payroll": 260000.0,
        "highest_paid": "Iryna Bondar",
    }


# --- transaction from lab 7 through the API ---------------------------------------
def test_transfer_commit(client: TestClient) -> None:
    response = client.post(
        "/employees/transfer", json={"employee_ids": [4, 5], "department_id": 3}
    )
    assert response.status_code == 200
    assert {e["department_id"] for e in response.json()} == {3}


def test_transfer_rollback(client: TestClient) -> None:
    response = client.post(
        "/employees/transfer", json={"employee_ids": [1, 999], "department_id": 3}
    )
    assert response.status_code == 404
    assert response.json() == {"detail": "Employee 999 not found", "code": "not_found"}
    assert client.get("/employees/1").json()["department_id"] == 1  # rolled back
    empty = client.post(
        "/employees/transfer", json={"employee_ids": [], "department_id": 3}
    )
    assert empty.status_code == 422
