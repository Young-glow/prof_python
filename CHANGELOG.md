# Changelog

All notable changes of the project. The project uses
[semantic versioning](https://semver.org/): `MAJOR.MINOR.PATCH`.

## [1.0.0] - 2026-12-09

Production release (laboratory work 10).

### Added
- Configuration from environment variables and `.env` with `pydantic-settings`
  (`APP_ENV`, `DATABASE_URL`, `LOG_LEVEL`, `API_TOKEN`), `.env.example`.
- Secret `API_TOKEN` (header `X-API-Token`) protecting write operations;
  mandatory in production.
- `GET /health` (status, version, environment, database check).
- Production logging: text in development, JSON lines in production,
  logging of every HTTP request.
- Packaging: project metadata, wheel and sdist, `py.typed`, MIT license.
- Docker: multi-stage `Dockerfile`, non-root user, `HEALTHCHECK`,
  automatic Alembic migrations on start, volume for the SQLite database,
  `docker-compose.yml`, `.dockerignore`.
- GitHub Actions CI: ruff check and format check, mypy, pytest with coverage
  on Python 3.11 and 3.12, package build and wheel installation check,
  Docker build and container smoke test.

## [0.9.0] - Laboratory work 9
- Profiling (cProfile, tracemalloc), threads, processes, NumPy, caching.

## [0.8.0] - Laboratory work 8
- Asynchronous REST API: FastAPI, Pydantic, HTTPX, asyncio.

## [0.7.0] - Laboratory work 7
- SQLite, SQLAlchemy ORM, repositories, transactions, Alembic.

## [0.6.0] - Laboratory work 6
- Automated testing with pytest, fixtures, coverage.

## [0.5.0] - Laboratory work 5
- Error handling, files and serialization.

## [0.4.0] - Laboratory work 4
- Typed OOP model, protocols, generics.

## [0.3.0] - Laboratory work 3
- Iterators, generators and streaming processing.

## [0.2.0] - Laboratory work 2
- Data structures and functional decomposition.

## [0.1.0] - Laboratory work 1
- Console application: list, search by department, salary statistics.
