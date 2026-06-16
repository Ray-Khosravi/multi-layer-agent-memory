# Architecture — Memora Travel

## Overview

Memora Travel is a production-oriented, stateful AI travel assistant built on three
complementary memory layers. The core architectural principle is:

> **The LLM is not the memory.**

All persistent state lives outside the model in Redis and PostgreSQL. The model reads
a bounded, labeled context assembled by trusted application code and writes back through
a validated pipeline — never directly to a data store.

---

## Component Diagram

```
Client (HTTP/REST)
        │
        ▼
┌───────────────────────────────────────────────┐
│                   FastAPI                      │
│  Auth → Request Validation → Idempotency Check │
└───────────────────────┬───────────────────────┘
                        │
                        ▼
┌───────────────────────────────────────────────┐
│          LangGraph Conversation Workflow        │
│                                               │
│  load_profile → retrieve_memories →           │
│  assemble_context → classify_request →        │
│  extract_requirements → decide_next_action →  │
│  execute_tool → evaluate_memory_candidates →  │
│  request_confirmation → persist_updates →     │
│  summarize → generate_response → validate     │
└──────────┬────────────────┬───────────────────┘
           │                │
           ▼                ▼
┌──────────────┐  ┌─────────────────────────────┐
│  Short-Term  │  │     Memory Retrieval Layer   │
│   Memory     │  │                             │
│              │  │  ┌─────────────┐  ┌───────┐ │
│  RedisSaver  │  │  │  Long-Term  │  │Struct-│ │
│  Checkpoints │  │  │  Memory     │  │ured   │ │
│  Thread TTL  │  │  │             │  │Memory │ │
│  Tool outputs│  │  │  Redis      │  │       │ │
│  Workflow    │  │  │  Vector     │  │Redis  │ │
│  state       │  │  │  Search     │  │JSON   │ │
└──────────────┘  │  │  Semantic   │  │Exact  │ │
                  │  │  recall     │  │facts  │ │
                  │  └─────────────┘  └───────┘ │
                  └─────────────────────────────┘
                                │
                                ▼
                  ┌─────────────────────────────┐
                  │    Context Assembly Layer    │
                  │  Bounded • Labeled • Capped  │
                  └──────────────┬──────────────┘
                                 │
                                 ▼
                         ┌───────────┐
                         │ LLM Agent │
                         └─────┬─────┘
                               │
               ┌───────────────┴───────────────┐
               ▼                               ▼
       ┌──────────────┐             ┌─────────────────────┐
       │ Travel Tools │             │ Memory Write Pipeline│
       │ (mock → real)│             │ Extract → Validate → │
       │ search_flights│            │ Deduplicate →        │
       │ search_hotels │            │ Confirm → Persist    │
       │ create_draft  │            └──────────┬──────────┘
       └──────────────┘                        │
                                               ▼
                                ┌──────────────────────────┐
                                │        PostgreSQL         │
                                │  users • trip_drafts      │
                                │  tool_executions          │
                                │  memory_audit_events      │
                                │  consent_events           │
                                │  request_idempotency      │
                                └──────────────────────────┘
```

---

## Memory Layer Responsibilities

### Short-Term Memory

**Technology:** LangGraph state + RedisSaver checkpointer

**Scope:** Single conversation thread identified by `thread_id`

**Stores:**
- All conversation messages for the current thread
- Current intent, task, and workflow step
- Pending questions awaiting user answer
- Recent tool results (flights found, hotels found)
- Selected candidates under consideration
- Temporary constraints (dates, origin, destination)
- Conversation summary (after summarization threshold)
- Last activity timestamp

**Does NOT store:**
- Information meant to persist to future sessions
- Exact user profile facts
- Semantic preference history

**Lifecycle:** Configurable TTL (`SHORT_TERM_MEMORY_TTL_SECONDS`). Expires after inactivity.

**Key invariant:** The same `thread_id` always restores the exact same conversation state.
A new `thread_id` with the same `user_id` starts fresh short-term state but loads the
same long-term and structured memories.

---

### Long-Term Memory

**Technology:** Redis Stack vector index via RedisVL

**Scope:** Per user, cross-session

**Stores:**
- Preferences observed over multiple interactions ("avoids red-eye flights")
- Episodic summaries of completed trips
- Decisions and feedback ("rejected hotel far from metro")
- Observed travel patterns
- Conversation summaries

**Does NOT store:**
- Exact loyalty numbers or verified IDs (those go to Structured Memory)
- Raw conversation transcripts (summarized form only)
- Temporary per-trip constraints

**Retrieval:** Hybrid — semantic similarity + metadata filters. Always filtered by `user_id`.
Cross-user retrieval is architecturally impossible; every query includes a trusted
user-level filter constructed by application code, never by the LLM.

**Lifecycle states:** `active → superseded / expired / deleted`

---

### Structured Memory

**Technology:** RedisJSON with versioned Pydantic schemas

**Scope:** Per user, exact queryable facts

**Stores:**
- `preferred_airlines`, `seat_preference`, `avoid_red_eye`
- `room_type`, `noise_preference`, `location_preferences`
- `loyalty_programs` (member IDs, after explicit confirmation)
- `consent` settings
- `schema_version`, `created_at`, `updated_at`

**Does NOT store:**
- Inferred or uncertain preferences
- Passport numbers, full payment card data, passwords
- Anything not explicitly confirmed by the user (for sensitive fields)

**Invariants:**
- Partial updates only — never overwrite the full document for one field change
- Optimistic concurrency via version field
- Every write produces a PostgreSQL audit record
- Sensitive fields require explicit user confirmation before write

---

## Data Flow: Incoming Request

```
1. FastAPI receives POST /api/v1/conversations/{thread_id}/messages
2. Authentication validates identity → trusted user_id established
3. Idempotency check (request_idempotency table)
4. LangGraph graph.invoke() called with (user_id, thread_id, message)

5. Node: load_structured_profile
   → RedisJSON.get(f"profile:{user_id}")
   → Cached in graph state

6. Node: retrieve_long_term_memories
   → RedisVL vector search with mandatory user_id filter
   → Hybrid score (similarity + recency + importance)
   → Top-K results, above similarity threshold

7. Node: assemble_context
   → Bounded context: system instructions + structured profile fields
     + long-term memories (labeled with type/confidence) + recent messages
   → Token budget enforced; lower-priority items trimmed first
   → No raw Redis keys or metadata passed to LLM

8. Node: classify_request + extract_requirements
   → LLM determines intent, extracts trip parameters

9. Node: decide_next_action
   → Execute tool / ask clarifying question / generate response

10. Node: execute_travel_tool (if needed)
    → Deterministic mock tool (Phase 11) or real adapter (Phase 12)
    → Results stored in short-term state
    → PostgreSQL audit record written

11. Node: evaluate_memory_candidates
    → Memory policy engine decides: ignore / short_term_only /
      write_long_term / write_structured / request_confirmation

12. Node: request_memory_confirmation (if needed)
    → Sensitive facts require explicit user "yes" before write

13. Node: persist_memory_updates
    → Only after confirmation or policy approval
    → Deduplication check before write
    → Contradiction check → supersede old memory if needed
    → PostgreSQL memory_audit_events record

14. Node: summarize_conversation (if threshold exceeded)
    → Older messages replaced with summary
    → Confirmed facts and unresolved tasks preserved

15. Node: generate_response + validate_response
    → Response must not invent facts not in assembled context
    → Structured output validated with Pydantic

16. RedisSaver checkpoints final graph state
17. FastAPI returns response to client
```

---

## Security Boundaries

| Boundary | Rule |
|----------|------|
| `user_id` source | Always from authenticated identity, never from URL alone |
| Redis filter | Always constructed by application code, never from LLM output |
| LLM output | Validated with Pydantic before any write |
| Memory writes | Only through the write pipeline, never direct from LLM |
| Cross-user access | Prevented at repository layer; tested explicitly |
| Sensitive fields | Require user confirmation before structured write |
| Logs | API keys, loyalty IDs, auth tokens are redacted |

---

## Technology Mapping

| Concern | Technology | Reason |
|---------|-----------|--------|
| API layer | FastAPI | Async-native, automatic OpenAPI, built-in DI |
| Workflow | LangGraph | Explicit state machine, RedisSaver built-in |
| Short-term state | RedisSaver + Redis Stack | Checkpoint per thread, configurable TTL |
| Long-term memory | Redis Vector Search + RedisVL | Hybrid semantic+filter retrieval |
| Structured profile | RedisJSON | Partial path updates, atomic, fast reads |
| Durable audit | PostgreSQL + asyncpg | ACID, idempotency, cross-entity joins |
| ORM + migrations | SQLAlchemy 2.x + Alembic | Async support, versioned schema |
| Settings | Pydantic Settings | Typed, env-var-first, validated at startup |
| Logging | structlog | JSON output, context binding, redaction |
| Tracing | OpenTelemetry | Vendor-agnostic, automatic FastAPI/Redis/PG |
| Metrics | Prometheus client | Standard, Grafana-compatible |
| Package mgmt | uv | Available, fastest resolver |
| Containers | Docker Compose v2 | Available, multi-service orchestration |

---

## What Redis Is NOT Used For

- Redis is not the audit source of truth (PostgreSQL owns audit)
- Redis is not used for user authentication
- Redis is not used as a relational database
- Redis vector search filters are never controlled by LLM output

## What PostgreSQL Is NOT Used For

- PostgreSQL is not used for conversation checkpointing
- PostgreSQL is not used for vector similarity search
- PostgreSQL is not used for real-time session state

---

## Observability Architecture

```
Application
    │
    ├── structlog → stdout (JSON) → log aggregator
    ├── Prometheus client → /metrics → Prometheus → Grafana
    └── OpenTelemetry SDK
            ├── FastAPI auto-instrumentation
            ├── Redis auto-instrumentation
            ├── SQLAlchemy auto-instrumentation
            └── OTLP exporter → OTel Collector → Jaeger / Tempo
```

One complete request must be traceable across all layers via a single `trace_id`.

---

## Scope Boundaries — What This Project Is NOT

- Not a real airline booking system (mock tools only initially)
- Not storing passport numbers, full payment card data, or passwords
- Not a multi-tenant SaaS with billing
- Not horizontally scaled in Phase 1–15 (single-instance, suitable for production-style demo)
- Not described as "fully production-ready" until Phases 16–22 are complete and
  reviewed against the production-readiness checklist in the README
