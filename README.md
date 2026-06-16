# Memora Travel

A **production-oriented**, stateful AI travel assistant built on three
complementary memory layers.

> **Maturity:** This project is **production-oriented / production-style**, not
> "production-ready". See [Production Readiness](#production-readiness) below. It
> is built phase-by-phase against an explicit specification with tests,
> observability, and security controls — but is not yet deployment-hardened.

---

## What it does

Memora Travel helps a user plan flights and hotels while correctly separating
three kinds of memory:

| Layer | Technology | Holds | Example |
|-------|-----------|-------|---------|
| **Short-term** | LangGraph + RedisSaver | The current conversation | "Origin is Toronto, dates not yet set" |
| **Long-term** | Redis vector search (RedisVL) | Cross-session, semantically retrieved history | "User generally avoids red-eye flights" |
| **Structured** | RedisJSON + Pydantic | Exact, queryable facts | `seat_preference = "aisle"` |

PostgreSQL provides durable audit, user records, trips, idempotency, and consent.

The core principle: **the LLM is not the memory.** All persistent state lives
outside the model and is assembled into a bounded, labeled context.

---

## Architecture

See [docs/architecture.md](docs/architecture.md) for the full diagram and data
flow, and [docs/adr/0001-memory-architecture.md](docs/adr/0001-memory-architecture.md)
for the design rationale and rejected alternatives.

**Documentation index:**
[architecture](docs/architecture.md) ·
[memory model](docs/memory_model.md) ·
[API examples](docs/api_examples.md) ·
[local development](docs/local_development.md) ·
[deployment](docs/deployment.md) ·
[runbook](docs/runbook.md) ·
[threat model](docs/threat_model.md) ·
[evaluation](docs/evaluation.md)

```
Client → FastAPI → LangGraph workflow
                       ├── Short-term (RedisSaver)
                       └── Retrieval → Long-term (vector) + Structured (JSON)
                                          → Context assembly → LLM → Tools
                                          → Memory write pipeline → PostgreSQL audit
```

---

## Requirements

- **Python 3.12** (pinned via `.python-version`; the system's 3.14 is not used)
- **uv** for dependency management
- **Docker** + Docker Compose (for Redis Stack and PostgreSQL, from Phase 4 on)

---

## Setup

```bash
# 1. Install dependencies into a local .venv
uv sync --extra dev

# 2. Create your local env file from the template
cp .env.example .env        # PowerShell: Copy-Item .env.example .env
```

No paid API key is required: the default `LLM_PROVIDER=mock` and
`EMBEDDING_PROVIDER=deterministic` let the entire test suite run offline.

---

## Running tests

With `make`:

```bash
make test          # full suite
make test-unit     # unit tests only (no Docker needed)
make lint          # ruff
make typecheck     # mypy
```

### Without make (Windows / PowerShell)

```powershell
uv run pytest                 # full suite
uv run pytest -m unit         # unit tests only
uv run ruff check .           # lint
uv run ruff format .          # format
uv run mypy core              # type check
```

---

## Project layout

```
core/            Config, constants, exceptions, IDs, clock  (Phase 1)
memory/          Three memory layers + decision policy      (Phases 3,5–9)
agent/           LangGraph workflow, context assembly       (Phases 6,10)
llm/             Provider abstraction (fake + real)         (Phases 7,12)
tools/           Deterministic travel tools                 (Phase 11)
persistence/     PostgreSQL models, repos, migrations       (Phase 14)
apps/api/        FastAPI app and routes                     (Phase 15)
observability/   Logging, metrics, tracing                  (Phase 18)
evaluation/      Deterministic eval datasets and scripts    (Phase 19)
tests/           unit / integration / contract / security / e2e
docs/            Architecture, ADRs, runbook, threat model
infrastructure/  Redis, Postgres, Prometheus, Grafana, OTel
```

---

## Implementation status

Built in 22 phases (0–22). Current progress is tracked in
[implementation_plan.md](implementation_plan.md).

| Phase | Status |
|-------|--------|
| 0–9 — Architecture, core models, policy, Docker, structured/short-term/long-term memory, hybrid retrieval | ✅ Complete |
| 10–13 — LangGraph workflow, mock tools, LLM adapters, confirmation flow | ✅ Complete |
| 14–16 — PostgreSQL + audit, FastAPI, reliability hardening | ✅ Complete |
| 17–20 — Security, observability, evaluation, full Docker Compose | ✅ Complete |
| 21 — Production documentation | ✅ Complete |
| 22 — Final end-to-end demonstration | ✅ Complete |

All 22 phases complete. 224 tests pass (unit, integration, contract, security,
e2e). Run the full spec scenario with `uv run python scripts/run_demo.py`. See
[implementation_plan.md](implementation_plan.md) for the per-phase breakdown.

---

## Production readiness

This README intentionally distinguishes four maturity levels:

- **educational** — illustrates a concept; not robust.
- **production-style** — looks like production code (typed, tested, structured).
- **production-oriented** — built toward production with reliability, security,
  and observability in mind. **← Memora Travel is here.**
- **production-ready** — additionally has deployment hardening, monitoring
  ownership, backups, recovery, and load testing. **← not yet claimed.**

Memora Travel will not be described as production-ready until Phases 16–22
(reliability, security, observability, evaluation, packaging) are complete and
reviewed.

### Known limitations (Phase 1)

- No Redis / PostgreSQL / LLM integration yet — those arrive in later phases.
- Travel tools are deterministic mocks; no real bookings are ever performed.
- `redis` is pinned `<8.0` because `redisvl 0.20.1` requires it (upstream
  constraint).

---

## License

MIT — see [LICENSE](LICENSE).
