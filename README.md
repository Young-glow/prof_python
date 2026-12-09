# Employee Manager

[![CI](https://github.com/Young-glow/prof_python/actions/workflows/ci.yml/badge.svg)](https://github.com/Young-glow/prof_python/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12-blue)
![Version](https://img.shields.io/badge/version-1.0.0-green)
![License](https://img.shields.io/badge/license-MIT-lightgrey)

Employee accounting system — laboratory works of the course "Professional Python",
variant 6. An employee has a name, a position, a department and a salary.

Version 1.0.0 is the production-oriented release (laboratory work 10): the project
is packaged as a wheel and sdist, configured through environment variables, runs in
a Docker container and is checked by a GitHub Actions CI pipeline.

## Features

- list of employees, search and filtering by department, position, name and salary;
- average, maximum and minimum salary, payroll fund (total and by department);
- change of position and salary, transfer to another department (transaction);
- REST API (FastAPI) with validation, pagination, sorting and OpenAPI documentation;
- SQLite database with SQLAlchemy ORM and Alembic migrations;
- concurrent statistics of several departments (asyncio, HTTPX, retry, timeout);
- optimized analytics (NumPy, caching) from the profiling experiments of lab 9;
- `GET /health`, structured logging, secret token for write operations.

## Architecture

```
Client (browser, curl, httpx)
   │  HTTP + JSON
   ▼
FastAPI (employee_api)  ── /health, /docs, X-API-Token for write operations
   │  Pydantic schemas (validation)
   ▼
Service layer (employee_db.services)  ── transactions
   │
   ▼
Repositories (employee_db.repositories)  ── SQLAlchemy 2.0 ORM
   │
   ▼
Database (SQLite file, Docker volume /app/data)  ── Alembic migrations
```

## Project structure

```
prof_python/
├── .github/workflows/ci.yml   # CI: ruff, format, mypy, pytest, build, docker
├── src/
│   ├── employee_manager/      # lab 1: console application, package version
│   ├── data_processor/        # lab 2
│   ├── stream_processor/      # lab 3
│   ├── employee_domain/       # lab 4
│   ├── employee_importer/     # lab 5
│   ├── employee_db/           # lab 7: models, repositories, services, database
│   ├── employee_api/          # lab 8 + 10: api, routes, schemas, config, security,
│   │                          #             logging_config, dependencies, main
│   └── employee_perf/         # lab 9: profiling and optimization
├── migrations/                # Alembic migrations
├── tests/                     # pytest: unit, integration, db, api, perf
├── benchmarks/                # lab 9 benchmark scripts and results
├── reports/                   # laboratory work reports
├── Dockerfile                 # multi-stage image, non-root user, HEALTHCHECK
├── docker-compose.yml         # API + volume for the database
├── .dockerignore
├── .env.example               # all configuration variables, no real secrets
├── pyproject.toml             # metadata, dependencies, tools
├── alembic.ini
├── CHANGELOG.md
└── LICENSE
```

## Requirements

- Python 3.11 or 3.12
- Docker (optional, for the container)

## Installation

```bash
git clone https://github.com/Young-glow/prof_python.git
cd prof_python
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux/macOS:
source .venv/bin/activate

python -m pip install -e ".[dev,plot]"
```

From the built wheel (no source code needed):

```bash
python -m pip install dist/employee_manager-1.0.0-py3-none-any.whl
```

## Configuration

All settings are read from environment variables (and from a local `.env` file,
which is ignored by Git and Docker). Copy the template and fill in the values:

```bash
cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(32))"   # value for API_TOKEN
```

| Variable | Default | Purpose |
| --- | --- | --- |
| `APP_ENV` (or `ENVIRONMENT`) | `development` | `development`, `test` or `production` |
| `DATABASE_URL` | `sqlite:///employees.db` | SQLAlchemy URL of the database |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL` |
| `API_TOKEN` | not set | secret for write operations (`X-API-Token` header); required in production, at least 16 characters |
| `APP_NAME` | `Employee Manager API` | title of the API |
| `DOCS_ENABLED` | `true` | `/docs`, `/redoc`, `/openapi.json` |
| `EMPLOYEE_API_TIMEOUT`, `EMPLOYEE_API_RETRIES`, `EMPLOYEE_API_BACKOFF`, `EMPLOYEE_API_CONCURRENCY`, `EMPLOYEE_API_BATCH_TIMEOUT` | 3.0, 3, 0.2, 3, 10.0 | batch statistics client |

Secrets (`API_TOKEN`, database passwords) are never stored in the source code,
the README, the Dockerfile or Git: locally they are kept in `.env`, in Docker they
are passed with `--env-file` / `-e`, in GitHub Actions they are GitHub Secrets.
The settings mask the token in logs (`api_token: set`).

In production the logs are JSON lines, in development they are readable text;
every request is logged as `METHOD path -> status (time ms)`.

## Run locally

```bash
alembic upgrade head                        # create / update the database
python -m employee_db.main demo             # optional: demo data
python -m employee_api.main serve           # http://127.0.0.1:8000/docs
```

Console application of lab 1: `python -m employee_manager.main` (or `employee-manager`).

## Run in Docker

```bash
docker build -t employee-manager:1.0.0 .
docker volume create employee-data
docker run -d --name employee-manager -p 8000:8000 \
    --env-file .env -e APP_ENV=production \
    -v employee-data:/app/data employee-manager:1.0.0
docker ps                                   # STATUS: Up ... (healthy)
curl http://127.0.0.1:8000/health
docker logs employee-manager                # JSON logs
```

or with Docker Compose: `docker compose up --build -d`.

The image is built in two stages (wheels are built in the first stage, the runtime
stage has no build tools), runs as the unprivileged user `app`, applies Alembic
migrations on start and keeps the SQLite database in the volume `/app/data`.
`HEALTHCHECK` calls `/health` every 30 seconds.

## REST API

Interactive documentation: `http://127.0.0.1:8000/docs` (Swagger UI),
`/redoc`, schema `/openapi.json`. Write operations need the header
`X-API-Token: <API_TOKEN>` when the token is configured.

| Method | Path | Description | Status codes |
| --- | --- | --- | --- |
| GET | `/health` | service and database state | 200, 503 |
| GET | `/employees` | list with `department_id`, `position`, `name`, `min_salary`, `max_salary`, `sort`, `order`, `limit`, `offset` | 200, 400, 422 |
| GET | `/employees/{id}` | one employee | 200, 404 |
| POST | `/employees` | add an employee | 201, 401, 404, 409, 422 |
| PATCH | `/employees/{id}` | change position, salary, department | 200, 400, 401, 404, 409, 422 |
| DELETE | `/employees/{id}` | delete | 204, 401, 404 |
| POST | `/employees/transfer` | transfer several employees (transaction) | 200, 401, 404, 422 |
| GET / POST | `/departments` | list / create departments | 200 / 201, 401, 409 |
| GET | `/departments/{id}/employees` | employees of a department | 200, 404 |
| GET | `/departments/{id}/statistics` | average, max, min salary, payroll | 200, 404 |
| GET | `/statistics/payroll` | payroll fund and the highest paid employee | 200 |
| POST | `/departments/statistics/batch` | statistics of several departments concurrently | 200, 422, 504 |

```bash
curl http://127.0.0.1:8000/health
# {"status":"ok","version":"1.0.0","environment":"production","database":"ok"}
curl -X POST http://127.0.0.1:8000/departments -H "Content-Type: application/json" \
     -H "X-API-Token: $API_TOKEN" -d '{"name": "IT"}'
curl "http://127.0.0.1:8000/employees?department_id=1&sort=salary&order=desc&limit=5"
```

## Tests and code quality

```bash
python -m pytest                         # 388 tests
python -m pytest --cov --cov-branch      # coverage (threshold 80 %, CI: 90 %)
python -m ruff check .                   # lint
python -m ruff format --check .          # formatting
python -m mypy src                       # strict type checking
```

## Packaging

```bash
python -m pip install build twine
python -m build                          # dist/employee_manager-1.0.0-py3-none-any.whl
                                         # dist/employee_manager-1.0.0.tar.gz
python -m twine check dist/*
```

The version is defined once in `src/employee_manager/__init__.py` and follows
[semantic versioning](https://semver.org/) (`MAJOR.MINOR.PATCH`), see `CHANGELOG.md`.

## CI/CD

GitHub Actions (`.github/workflows/ci.yml`) runs on every push and pull request
to `main` and on version tags:

| Job | What it does |
| --- | --- |
| Lint and format | `ruff check .`, `ruff format --check .` |
| Type checking | `mypy src` (strict) |
| Tests | `pytest` with coverage ≥ 90 % on Python 3.11 and 3.12, `coverage.xml` artifact |
| Build | wheel + sdist, `twine check`, installation of the wheel in a clean venv, `dist` artifact |
| Docker | `docker build`, container with `APP_ENV=production` and `API_TOKEN` from GitHub Secrets, health check, API smoke test, data kept in a volume after restart |
| Dependency audit | `pip-audit` (report only) |

A green pipeline means that every job finished successfully.

## Demonstration scenario

1. `pytest -v`, `ruff check .`, `mypy src` — tests and quality.
2. `python -m build` — wheel and sdist in `dist/`.
3. `docker build` and `docker run --env-file .env ...` — the container is `healthy`.
4. `GET /health`, Swagger UI `/docs`, `POST /departments` without the token → 401, with the token → 201.
5. GitHub → Actions — green CI pipeline.

## Laboratory works

| Lab | Topic | Package |
| --- | --- | --- |
| 1 | Professional Python project and Git | `employee_manager` |
| 2 | Data structures and functional decomposition | `data_processor` |
| 3 | Iterators, generators and streaming processing | `stream_processor` |
| 4 | Professional OOP and the Python type system | `employee_domain` |
| 5 | Error handling, files and serialization | `employee_importer` |
| 6 | Automated testing with pytest | `tests/unit`, `tests/integration` |
| 7 | Databases: SQLite, SQLAlchemy, Alembic | `employee_db` |
| 8 | Asynchronous REST API: FastAPI, Pydantic, HTTPX, asyncio | `employee_api` |
| 9 | Parallelism, multiprocessing and optimization | `employee_perf`, `benchmarks/` |
| 10 | Packaging, configuration, Docker, CI/CD | `pyproject.toml`, `Dockerfile`, `.github/` |

### Laboratory work 2: data processor

Module for processing structured employee data: unique departments,
grouping, average salary (total and by department), highest paid employee,
payroll fund, filtering by salary, `Counter` by department, search,
sorting, nested grouping, pipeline processing and summary export.

It uses `list`, `tuple`, `set`, `dict`, `Counter`, `defaultdict`, `deque`,
list/set/dict comprehensions, generator expressions, `*args`, `**kwargs`,
`lambda`, closures and decorators (including a parametrized one).

```bash
python -m data_processor.main                       # full demo
python -m data_processor.main --section search      # one part only
python -m data_processor.main --benchmark           # list vs dict search
```

Sections: `structures`, `aggregation`, `search`, `functions`.

### Complexity of the main operations

| Operation | Structure | Complexity |
| --- | --- | --- |
| search by id | list (`find_linear`) | O(n) |
| building an index | dict comprehension | O(n) |
| search by id | dict (`index.get`) | O(1) average |
| membership test | set | O(1) average |
| grouping | defaultdict | O(n) |
| sorting | `sorted` | O(n log n) |

### Laboratory work 3: stream processor

Lazy streaming pipeline for a CSV file of employees
(`employee_id,name,position,department,salary`):

```
CSV file -> read_lines() -> clean_lines() -> parse_csv_rows()
         -> validate_employees() -> normalize_names()
         -> filter_by_department() -> filter_by_salary()
         -> calculate_statistics() / batched() -> export_batches()
```

Every stage is a generator, so records are processed one by one and the
whole file is never loaded into memory. Implemented: streaming validation
(with counting of invalid records), filtering by department and salary,
streaming average salary, highest paid employee, payroll fund, `Counter`
by department, batch export, custom iterator class, recursive generator
with `yield from`, `itertools` (`islice`, `chain`, `count`, `accumulate`,
`pairwise`, `groupby`, `takewhile`), eager vs lazy experiment and early
termination.

```bash
python -m stream_processor.main                      # full demo on data/employees.csv
python -m stream_processor.main --section itertools  # pipeline, itertools, iterators, batches
python -m stream_processor.main --experiment         # eager vs lazy (10k, 100k, 500k records)
python -m stream_processor.main --early              # early termination on 1 000 000 records
```

Large test files are generated automatically into `data/generated/`
(ignored by Git).

### Laboratory work 4: typed OOP model

Object model of employee accounting with a service layer.

| Element | Where |
| --- | --- |
| Domain classes | `Employee` (ABC), `Manager`, `Developer`, `Department`, `PayrollRecord` |
| Value objects (frozen dataclass) | `Money`, `Email` |
| Inheritance | `Manager(Employee)`, `Developer(Employee)`, bonus policies |
| Composition | `Department` has employees, services have repositories and notifier |
| Properties | `Employee.id`, `name`, `salary`, `department`; `Department.payroll` |
| Dunder methods | `__repr__`, `__str__`, `__eq__`, `__hash__`, `__lt__`, `__add__`, `__mul__`, `__len__`, `__iter__`, `__contains__`, `__getitem__`, `__bool__` |
| ABC | `Employee`, `BonusPolicy` |
| Protocol | `HasId`, `Repository[T]`, `Notifier`, `ReportExporter` (runtime_checkable) |
| Generics | `InMemoryRepository[T]` (bound TypeVar), `MetricService[T]`, `Result[T]`, constrained `Number` |
| TypedDict | `EmployeePayload` (with `NotRequired`), `DepartmentReport` |
| Services | `EmployeeService`, `PayrollService`, `ReportService` |
| DI | manual container `Container` in `container.py` |

```
             Employee (ABC)                      BonusPolicy (ABC)
               ▲        ▲                    ▲        ▲          ▲
           Manager   Developer           NoBonus  RoleBonus  PercentageBonus ...
               │        │
               └──► Department ◄── has many Employee      Money, Email (frozen)
                                                                   ▲
EmployeeService ── Repository[Employee], Repository[Department], Notifier
PayrollService  ── BonusPolicy, Notifier ──► PayrollRecord
ReportService   ── Repository[Department] ──► DepartmentReport ──► ReportExporter
```

```bash
python -m employee_domain.main                    # full demo
python -m employee_domain.main --section payroll  # model, services, payroll, reports, design
python -m mypy src                                # Success: no issues found
python -m mypy examples/type_errors.py            # type-checking experiment (4 errors)
python -m mypy examples/type_errors_fixed.py      # after the corrections
```

### Laboratory work 5: reliable import/export

`employee_importer` reads employee records (`employee_id, name, position,
department, salary`), validates them, filters by the minimum salary from
`config.yaml` and exports the result atomically.

```
config.yaml -> load_config() -> validate_config() -> CSV/JSON/JSONL/YAML importer
  -> parse_employee() -> strict / tolerant policy -> filter_by_min_salary()
  -> exporter (json / jsonl / csv) -> *.tmp -> os.replace -> output/employees.json
  -> output/errors.csv, output/summary.json, logs/importer.log
```

| Feature | Where |
| --- | --- |
| Exception hierarchy, chaining | `exceptions.py`, `raise ... from error` everywhere |
| YAML configuration, fail-fast validation, env overrides | `config.py`, `config.yaml` |
| Logging with rotation and salary masking | `logging_config.py` |
| Streaming readers behind `Importer` Protocol, format by extension | `readers.py` |
| Validation, strict / tolerant policy objects | `validators.py` |
| Statistics, filtering | `services.py`, `models.py` |
| Exporters behind `Exporter` Protocol, custom JSON encoder, error CSV, summary | `exporters.py` |
| Own context managers: `AtomicWriter`, `logged_operation` | `files.py` |
| Experiments 1-5 | `experiments.py` |

```bash
python -m pip install pyyaml
python -m employee_importer.main                          # tolerant mode from config.yaml
set EMPLOYEE_IMPORTER_SKIP_INVALID=false                  # Windows: strict mode without editing files
python -m employee_importer.main                          # stops on the first invalid row, exit code 1
python -m employee_importer.main --experiment all         # strict, memory, chaining, atomic, config
```

Environment overrides: `EMPLOYEE_IMPORTER_MIN_SALARY`, `EMPLOYEE_IMPORTER_SKIP_INVALID`,
`EMPLOYEE_IMPORTER_LOG_LEVEL`. Runtime folders `output/` and `logs/` are ignored by git.

### Laboratory work 6: automated testing

The test suite covers the employee accounting system of labs 4 and 5
(`employee_domain`, `employee_importer`) plus the new async payroll service
`employee_domain/async_payroll.py`.

```
tests/
├── conftest.py                 # shared fixtures: factory, parameterized, autouse, yield
├── unit/                       # models, money, services, payroll, async payroll,
│                               # validation, configuration, files/logging, exporters
├── integration/                # CSV -> config -> JSON pipeline, payroll -> report,
│                               # demo application flow   (marker: integration)
└── test_*.py                   # tests of labs 1-5
experiments/lab6/               # experiments 1-6 (weak tests, flaky tests, ...)
```

```bash
python -m pip install -e ".[dev]"                     # pytest, pytest-cov, pytest-asyncio
python -m pytest -v                                    # whole suite
python -m pytest -m "not integration"                  # unit tests only
python -m pytest -m integration                        # integration tests only
python -m pytest tests/unit/test_models.py::test_empty_department   # one test
python -m pytest --cov --cov-branch --cov-report=term-missing --cov-report=html
```

Coverage settings (`branch = true`, `fail_under = 80`) are in `pyproject.toml`;
the HTML report is written to `htmlcov/index.html`.

### Laboratory work 7: database persistence

`employee_db` stores departments and employees in SQLite.

```
CLI (employee_db.main) -> EmployeeService (aggregates, transactions)
    -> DepartmentRepository / EmployeeRepository (Repository Pattern)
    -> SQLAlchemy ORM -> SQLite (employees.db)
dbapi.py: plain sqlite3 + parameterized query (no ORM)
```

```
departments                      employees
-----------                      ---------
id    INTEGER PK  <------+       id            INTEGER PK
name  VARCHAR(50) UNIQUE |       name          VARCHAR(100) NOT NULL
      CHECK not blank    |       position      VARCHAR(100) NOT NULL
                         |       salary        NUMERIC(12,2) CHECK >= 0
                         +-----  department_id INTEGER FK ON DELETE RESTRICT
                                 hire_date     DATE (migration 0002)
```

```bash
python -m pip install sqlalchemy alembic
alembic upgrade head                        # create / update the schema
alembic current                             # 0002 (head)
python -m employee_db.main demo             # CRUD, constraints, transactions, aggregates
python -m employee_db.main list --department IT
python -m employee_db.main list --sort salary --desc --limit 3
python -m employee_db.main stats            # COUNT/AVG/MAX/MIN/SUM, GROUP BY
python -m employee_db.main dbapi IT         # DB-API parameterized query
python -m employee_db.main sql "SELECT * FROM departments"
python -m pytest tests/db -v                # integration tests on a separate test DB
```

### Laboratory work 8: asynchronous REST API

```
HTTP client (browser, curl, httpx) --JSON--> FastAPI (employee_api.api)
    -> Pydantic schemas (validation) -> EmployeeService / repositories (lab 7) -> SQLite
POST /departments/statistics/batch:
    asyncio.Task per department -> gather() -> Semaphore(N) -> httpx.AsyncClient
    -> GET /departments/{id}/statistics   (timeout + retry with exponential backoff)
```

| Method | Path | Status codes |
| --- | --- | --- |
| GET | `/employees?department_id&position&name&min_salary&max_salary&sort&order&limit&offset` | 200, 400, 422 |
| GET | `/employees/{id}` | 200, 404, 422 |
| POST | `/employees` | 201, 404, 409, 422 |
| PATCH | `/employees/{id}` | 200, 400, 404, 409, 422 |
| DELETE | `/employees/{id}` | 204, 404 |
| POST | `/employees/transfer` | 200, 404, 422 |
| GET / POST | `/departments` | 200 / 201, 409 |
| GET | `/departments/{id}/employees` | 200, 404 |
| GET | `/departments/{id}/statistics` | 200, 404 |
| GET | `/statistics/payroll` | 200 |
| POST | `/departments/statistics/batch` | 200, 422, 504 |

```bash
python -m pip install fastapi uvicorn httpx
alembic upgrade head && python -m employee_db.main demo     # database from lab 7
python -m employee_api.main serve                           # http://127.0.0.1:8000/docs
python -m employee_api.main demo                            # CRUD requests through httpx
python -m employee_api.main async-demo                      # sequential vs Task + gather
python -m pytest tests/api -v
```

Settings (environment): `EMPLOYEE_API_TIMEOUT`, `EMPLOYEE_API_RETRIES`,
`EMPLOYEE_API_BACKOFF`, `EMPLOYEE_API_CONCURRENCY`, `EMPLOYEE_API_BATCH_TIMEOUT`,
`EMPLOYEE_API_STATS_DELAY` (simulated latency of the statistics report).

### Laboratory work 9: profiling and optimization

The payroll report (statistics, department statistics, rating and a 5-year
employer cost forecast) is built on a synthetic dataset of 10 000 - 1 000 000
employees. cProfile shows that the bottleneck is `forecast_employee_cost`
(CPU-bound, ~88 % of the report time). It is implemented in four ways and the
results are checked against the baseline:

```
baseline (Python loops) -> cProfile / tracemalloc -> bottleneck: forecast
    ├── ThreadPoolExecutor   (GIL: no speedup for CPU-bound code)
    ├── ProcessPoolExecutor  (own GIL per process, batches of employees)
    ├── NumPy vectorization  (one loop over months, all employees at once)
    └── lru_cache            (department statistics, invalidation by version)
-> benchmark (5 repeats, 3 dataset sizes, 1/2/4/8 workers) -> speedup
```

| Module | Purpose |
| --- | --- |
| `dataset.py` | reproducible dataset, CSV sources |
| `analytics.py` | baseline: loops, `@cache` indexation factors, payroll forecast |
| `vectorized.py` | NumPy: statistics, `bincount`/`reduceat` group-by, `lexsort`, forecast |
| `parallel.py` | `ThreadPoolExecutor`, `ProcessPoolExecutor`, `Thread` + `Lock`, `multiprocessing.Process` + `Queue`, race condition demo |
| `io_import.py` | I/O-bound import of several CSV files with threads |
| `caching.py` | `EmployeeStore`: `lru_cache` of department statistics, invalidation |
| `benchmark.py` | `perf_counter`/`timeit`, repeats, speedup, CSV, tables |
| `profiling.py` | `cProfile`/`pstats`, `tracemalloc` |
| `experiments.py` | experiments with correctness checks, charts |

```bash
python -m pip install numpy matplotlib
python -m employee_perf.main info            # CPU count, versions
python -m employee_perf.main profile         # cProfile before / after
python -m employee_perf.main memory          # tracemalloc
python -m employee_perf.main stats           # Python loops vs NumPy, 3 sizes
python -m employee_perf.main forecast        # Sequential / threads / processes / NumPy
python -m employee_perf.main workers         # 1, 2, 4, 8 workers
python -m employee_perf.main io              # I/O-bound import with threads
python -m employee_perf.main cache           # lru_cache, hit/miss, invalidation
python -m employee_perf.main race            # race condition and Lock
python -m employee_perf.main threads         # Thread and multiprocessing.Process
python benchmarks/run_all.py                 # everything -> benchmarks/results/*.csv, *.png
python -m pytest tests/perf -v
```

## Author

Student: Anastasiia Zhmurko
Group: FeP-32
License: MIT
