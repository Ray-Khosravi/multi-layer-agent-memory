# Local Development

## Prerequisites

- Python 3.12 (the project pins it via `.python-version`; the system's 3.14 is not used)
- [uv](https://docs.astral.sh/uv/) for dependency management
- Docker + Docker Compose (for Redis Stack and PostgreSQL)

## Setup

```bash
uv sync --extra dev          # install deps into .venv
cp .env.example .env         # PowerShell: Copy-Item .env.example .env
docker compose up -d redis postgres   # just the backends for tests
```

No paid API key is required: `LLM_PROVIDER=mock` and
`EMBEDDING_PROVIDER=deterministic` keep everything offline.

## Running the app (without Docker)

```bash
uv run uvicorn apps.api.main:app --reload
# http://localhost:8000/docs
```

## Tests

```bash
uv run pytest                 # full suite (needs Redis + PostgreSQL up)
uv run pytest -m unit         # unit only (no infrastructure)
uv run pytest -m integration  # integration (needs Docker backends)
uv run pytest -m security     # security/isolation tests
```

Integration/e2e/security tests **skip** (not fail) if Redis or PostgreSQL is
unreachable, so the unit suite runs anywhere.

## Quality gates

```bash
uv run ruff check .           # lint
uv run ruff format .          # format
uv run mypy core memory agent tools llm persistence apps observability evaluation
```

## Database migrations

```bash
uv run alembic upgrade head   # apply migrations
uv run alembic downgrade base # roll back
```

Tests create tables via `Database.create_all()` for speed; production uses Alembic.

## Evaluation

```bash
uv run python -m evaluation.end_to_end_eval
# writes evaluation/results/eval_report.{json,md}
```

## Make targets (if `make` is available)

`make sync | lint | format | typecheck | test | up | down | ps | logs`

## Common issues

| Symptom | Fix |
|---------|-----|
| Tests skipped with "Redis not available" | `docker compose up -d redis postgres` |
| `python` resolves to 3.14 | use `uv run …`; the venv pins 3.12 |
| Import errors in the IDE | point the interpreter at `.venv/Scripts/python.exe` |
| Vector index dimension mismatch on startup | `EMBEDDING_DIMENSION` must match an existing index; drop the index or align the value |
