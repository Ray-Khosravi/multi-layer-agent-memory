# Implementation Plan — Memora Travel

**Project:** production-agent-memory-platform  
**Started:** 2026-06-14  
**Status:** Phase 0 in progress  

---

## Environment Verified

| Tool | Version | Status |
|------|---------|--------|
| Python (3.12) | 3.12.10 via `python3` | ✅ |
| Python (default) | 3.14.4 — DO NOT USE for this project | ⚠️ |
| uv | 0.11.19 | ✅ |
| Docker | 29.4.3 | ✅ (daemon must be started before Phase 4) |
| Docker Compose | v5.1.4 | ✅ |
| Git | 2.51.0 | ✅ |
| OS | Windows 11 Home, PowerShell primary | ✅ |
| Ports 6379, 5432, 8080, 8000 | Free | ✅ |

**Critical:** Always use `python3` (3.12.10), never bare `python` (3.14.4).
`uv` will pin the interpreter via `.python-version` or `pyproject.toml`.

---

## Project Root

```
C:\Users\rkhos\MemoryInAgents\production-agent-memory-platform\
```

---

## Phase Status

| Phase | Name | Status | Files | Tests |
|-------|------|--------|-------|-------|
| 0 | Workspace + Architecture | ✅ Complete | 3 docs | none |
| 1 | Project Bootstrap | ✅ Complete | 17 files | 16 unit |
| 2 | Core Domain Models | ✅ Complete | 6 schema modules | 39 unit |
| 3 | Memory Policy Prototype | ✅ Complete | 4 policy modules | 18 unit |
| 4 | Docker Infrastructure | ✅ Complete | compose + 2 configs | smoke verified |
| 5 | Structured Memory | ✅ Complete | 4 modules | 14 integration |
| 6 | Short-Term Memory | ✅ Complete | 5 modules | 6 integration |
| 7 | Embeddings + Vector Index | ✅ Complete | 2 modules | 7 unit + 5 integration |
| 8 | Long-Term Memory Repo | ✅ Complete | 5 modules | 10 integration |
| 9 | Hybrid Retrieval + Context | ✅ Complete | reranking, assembler | 15 unit + 3 integration |
| 10 | Full LangGraph Workflow | ✅ Complete | 7 modules + FakeChatModel | 3 integration + 2 e2e |
| 11 | Travel Tools (mock) | ✅ Complete | 6 modules | 9 unit |
| 12 | Real LLM + Embeddings | ✅ Complete | 5 modules | 9 contract |
| 13 | Memory Extraction + Confirm | ✅ Complete | confirmation flow + graph nodes | 8 unit + 4 e2e |
| 14 | PostgreSQL + Audit | ✅ Complete | models, repos, UoW, Alembic | 7 integration + migration verified |
| 15 | FastAPI Endpoints | ✅ Complete | app + 6 routers + auth | 13 integration + 4 security |
| 16 | Reliability Hardening | ✅ Complete | retry, circuit breaker, degraded mode | 12 failure tests |
| 17 | Security + Privacy | ✅ Complete | auth, redaction, rate limit, threat model | 6 unit + 8 security |
| 18 | Observability | ✅ Complete | logging, metrics, tracing + infra | 3 unit + 2 integration |
| 19 | Evaluation | ✅ Complete | 5 eval modules + datasets | 6 unit, report generated |
| 20 | Full Docker Compose | ✅ Complete | Dockerfile + 6-service compose | live verified |
| 21 | Production Docs | ✅ Complete | 9 docs | — |
| 22 | Final Demo | ✅ Complete | run_demo + full-scenario test | live verified |

---

## Phase 0 — Workspace Inspection and Architecture Confirmation

**Goal:** Document architecture before any code is written.

**Files:**
- [x] `docs/architecture.md` — Component diagram, data flow, technology mapping
- [x] `docs/adr/0001-memory-architecture.md` — Decision record with rejected alternatives
- [x] `implementation_plan.md` — This file

**Acceptance criteria:**
- Architecture responsibilities clearly separated ✅
- Memory layer boundaries defined ✅
- Technology choices justified ✅
- No code implementation started ✅

---

## Phase 1 — Project Bootstrap

**Goal:** Runnable project skeleton. `uv sync` and `pytest` must succeed.

**Dependencies:** Phase 0 approved.

**Files to create (one at a time, stop after each):**

1. `pyproject.toml` — Package metadata, dependencies, tool config
2. `.python-version` — Pin Python 3.12
3. `core/config.py` — Typed Pydantic Settings, all env vars
4. `core/constants.py` — Application-wide constants
5. `core/exceptions.py` — Domain exception hierarchy
6. `core/ids.py` — ID generation utilities
7. `core/clock.py` — Testable clock abstraction
8. `.env.example` — Placeholder env vars (no secrets)
9. `.gitignore` — Python + uv + Docker patterns
10. `Makefile` — Common dev commands
11. `README.md` — Initial project readme
12. `tests/__init__.py` + `tests/unit/__init__.py` — Test package roots
13. `tests/unit/test_config.py` — Settings validation test
14. `tests/unit/test_ids.py` — ID generation tests

**Acceptance criteria:**
```
uv sync       # succeeds, lock file written
uv run pytest # all tests pass
uv run ruff check .  # no lint errors
uv run mypy src      # no type errors (after src layout decided)
```

**Risks:**
- Python 3.12 vs 3.14 path confusion on Windows — mitigated by `.python-version`
- Some packages may not yet support Python 3.14 — not our problem, we use 3.12

---

## Phase 2 — Core Domain Models

**Goal:** All business types defined. No infrastructure dependency in tests.

**Files to create:**

1. `memory/long_term/schema.py` — LongTermMemory, MemoryType enum, MemoryStatus enum
2. `memory/structured/schemas.py` — UserProfile, TravelPreferences, HotelPreferences, LoyaltyPrograms
3. `memory/policy/decision_engine.py` (schema only) — MemoryDecision, DecisionOutcome enum
4. `agent/schemas/agent.py` — TravelAgentState TypedDict
5. `agent/schemas/travel.py` — Trip, FlightOption, HotelOption
6. `tools/schemas.py` — FlightSearchResult, HotelSearchResult, TripDraft
7. `tests/unit/test_memory_schemas.py`
8. `tests/unit/test_travel_schemas.py`
9. `tests/unit/test_profile_schemas.py`

**Acceptance criteria:** All tests pass with zero network calls.

---

## Phase 3 — Deterministic Memory Policy Prototype

**Goal:** Policy engine decides what to remember without any LLM or network call.

**Key rules to implement without LLM:**

| Signal in message | Decision |
|-------------------|----------|
| "for this trip only" | `short_term_only` |
| "from now on" / "always" | `write_long_term` + possibly `update_structured` |
| explicit correction ("I no longer prefer X") | `supersede_existing` |
| "forget" / "delete" | `delete_existing` |
| loyalty ID pattern (e.g. "AC-123456") | `request_confirmation` → `write_structured` |
| temporary date / location | `short_term_only` |
| ambiguous preference | `write_long_term` (inferred, not confirmed) |

**Files to create:**

1. `memory/policy/decision_engine.py` — Full deterministic engine
2. `memory/policy/extraction.py` — Rule-based signal extraction
3. `memory/policy/contradiction.py` — Detect contradictions in candidate vs existing
4. `memory/policy/confirmation.py` — Confirmation requirement rules
5. `tests/unit/test_policy_engine.py` — All decision cases

**Acceptance criteria:** ≥ 15 policy test cases, zero network calls.

---

## Phase 4 — Docker Infrastructure

**Goal:** Redis Stack + PostgreSQL running locally with health checks.

**Files to create:**

1. `docker-compose.yml` — Redis Stack + PostgreSQL + named volumes + network
2. `infrastructure/redis/redis.conf` — Redis configuration
3. `infrastructure/postgres/init.sql` — Initial database creation
4. `.env.example` updated with Docker defaults

**Verification commands:**
```bash
docker compose up -d
docker compose ps                         # all healthy
docker exec memora-redis redis-cli ping   # PONG
docker exec memora-redis redis-cli MODULE LIST  # includes search, ReJSON
docker exec memora-postgres psql -U memora -c "SELECT version();"
```

**Acceptance criteria:**
- Redis Stack responds to PING
- RedisJSON SET/GET works
- FT.CREATE (vector index) is available
- PostgreSQL accepts connections
- Volumes are named (not anonymous)

---

## Phase 5 — Structured Memory

**Goal:** User profile persists in RedisJSON and survives restart.

**Key implementation details:**
- Use `JSON.SET` with path for partial updates (never overwrite full doc for one field)
- Version field incremented on every write
- Optimistic concurrency: read version → check in Lua script → write or raise conflict
- Every write queues an audit event (in-memory initially, PostgreSQL in Phase 14)

**Files to create:**

1. `memory/structured/repository.py`
2. `memory/structured/patching.py`
3. `memory/structured/versioning.py`
4. `tests/integration/test_structured_memory.py`

---

## Phase 6 — Short-Term Memory

**Goal:** LangGraph conversation checkpointed in Redis. Same thread_id restores state.

**First graph (minimal):**
```
START → append_message → generate_deterministic_response → END
```

**Key invariants to test:**
- Same thread_id → same conversation state
- Different thread_id → independent state
- Same user_id, different thread_id → shares long-term/structured memory (tested later)
- Restart → state restored

**Files to create:**

1. `memory/short_term/redis_checkpointer.py` — RedisSaver wrapper
2. `memory/short_term/retention.py` — TTL policy
3. `memory/short_term/schemas.py` — ConversationState
4. `agent/graph/state.py` — TravelAgentState
5. `agent/graph/builder.py` — Minimal graph
6. `tests/integration/test_short_term_memory.py`

---

## Phase 7 — Deterministic Embeddings + Vector Index

**Goal:** Vector index exists, memories can be inserted and retrieved, with user isolation.

**DeterministicEmbeddingProvider:**
- Returns a fixed-dimension vector derived from text hash
- Deterministic: same text → same vector
- No network call
- Used exclusively in tests and local dev

**Files to create:**

1. `llm/embeddings.py` — EmbeddingProvider protocol + DeterministicEmbeddingProvider
2. `memory/long_term/index.py` — Redis vector index creation + validation
3. `tests/integration/test_vector_index.py`

---

## Phase 8 — Long-Term Memory Repository

**Goal:** Full memory CRUD with deduplication, contradiction handling, and lifecycle.

**Files to create:**

1. `memory/long_term/repository.py`
2. `memory/long_term/deduplication.py`
3. `memory/long_term/lifecycle.py`
4. `memory/long_term/retrieval.py`
5. `tests/integration/test_long_term_memory.py`

---

## Phase 9 — Hybrid Retrieval + Context Assembly

**Goal:** Context passed to LLM is bounded, labeled, and contains no raw Redis internals.

**Files to create:**

1. `memory/long_term/reranking.py`
2. `agent/services/context_assembler.py`
3. `tests/unit/test_context_assembler.py`
4. `tests/integration/test_hybrid_retrieval.py`

---

## Phase 10 — Complete LangGraph Workflow

**Goal:** All graph nodes implemented. FakeChatModel used. Cross-session recall works.

**Files to create:**

1. `agent/graph/nodes.py` — All nodes
2. `agent/graph/routing.py` — Conditional edges
3. `agent/graph/prompts.py` — Versioned prompt templates
4. `agent/services/conversation_service.py`
5. `agent/services/summarization_service.py`
6. `llm/fake.py` — FakeChatModel
7. `tests/integration/test_graph_workflow.py`
8. `tests/end_to_end/test_cross_session.py`

---

## Phase 11 — Travel Tools

**Files to create:**

1. `tools/registry.py`
2. `tools/travel/mock_flights.py`
3. `tools/travel/mock_hotels.py`
4. `tools/travel/trip_drafts.py`
5. `tools/travel/service.py`
6. `tools/errors.py`
7. `tests/unit/test_mock_tools.py`

---

## Phase 12 — Real LLM + Embedding Adapters

**Files to create:**

1. `llm/protocols.py`
2. `llm/factory.py`
3. `llm/openai_compatible.py`
4. `llm/schemas.py`
5. `tests/contract/test_llm_provider.py`
6. `tests/contract/test_embedding_provider.py`

---

## Phase 13 — Memory Extraction + Confirmation

**Files to create:**

1. `memory/policy/extraction.py` (extended from Phase 3)
2. `agent/graph/nodes.py` (confirmation nodes added)
3. `tests/unit/test_memory_extraction.py`
4. `tests/end_to_end/test_confirmation_flow.py`

---

## Phase 14 — PostgreSQL + Audit

**Files to create:**

1. `persistence/database.py`
2. `persistence/models/` — All SQLAlchemy models
3. `persistence/repositories/` — Async repositories
4. `persistence/migrations/` — Alembic setup + initial migration
5. `persistence/unit_of_work.py`
6. `tests/integration/test_postgresql_repos.py`

---

## Phase 15 — FastAPI

**Files to create:**

1. `apps/api/main.py`
2. `apps/api/lifespan.py`
3. `apps/api/dependencies.py`
4. `apps/api/middleware/` — request_context, error_handler, authentication
5. `apps/api/routes/` — health, conversations, profiles, memories, consent, trips
6. `tests/integration/test_api_conversations.py`
7. `tests/integration/test_api_memories.py`
8. `tests/security/test_user_isolation.py`

---

## Phase 16–22 — (Detail added when reached)

Phases 16–22 will have detailed file lists added when the preceding phase is approved.
This prevents premature planning for phases that may change based on implementation findings.

---

## Known Limitations at Phase 0

1. **Docker daemon not running** — Must start Docker Desktop before Phase 4
2. **Python path ambiguity** — `python` → 3.14.4, `python3` → 3.12.10; will be pinned via uv
3. **Redis + PostgreSQL atomicity** — No distributed transaction; compensating writes in Phase 14
4. **Real LLM API key** — Not required until Phase 12; all earlier phases use fake/mock
5. **Windows path separators** — All tooling uses PowerShell; Bash tool available for POSIX scripts
6. **No real airline booking** — Mock tools only; described as such in all documentation

---

## Conventions

- One file per response, stop and wait for approval
- Every integration test uses Docker (Phases 4+) or testcontainers
- Every test can run `pytest tests/unit/` without Docker
- No secrets in source code, tests, or Docker images
- Memory writes always go through the policy engine, never ad-hoc
- User IDs come from authenticated context, never from URL alone
