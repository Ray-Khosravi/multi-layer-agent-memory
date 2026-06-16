# Memory Model

Memora Travel separates memory into three layers, each with a distinct purpose,
technology, access pattern, and lifecycle. The guiding rule: **the LLM is not the
memory** — it reads a bounded, labeled context and proposes writes that trusted
code validates and persists.

## The three layers

| Layer | Technology | Scope | Holds | Lifecycle |
|-------|-----------|-------|-------|-----------|
| Short-term | LangGraph + RedisSaver | one conversation thread | messages, workflow state, tool results, pending confirmations | TTL, per session |
| Long-term | Redis vector search (RediSearch) | per user, cross-session | preferences, episodes, decisions (semantic) | active → superseded/expired/deleted |
| Structured | RedisJSON + Pydantic | per user, exact facts | loyalty numbers, confirmed preferences, consent | versioned, audited |

PostgreSQL is **not** a memory layer — it owns durable audit, users, trips,
idempotency, and consent history.

## Short-term memory

- Keyed by `thread_id`. The same thread restores the same state; a new thread
  starts fresh while still seeing the user's long-term and structured memory.
- Ownership is tracked separately (`thread_owner:{thread_id} → user_id`) so one
  user can never read another user's conversation.
- A configurable TTL expires inactive threads (`SHORT_TERM_MEMORY_TTL_SECONDS`).
- The `messages` channel uses an append reducer, so each turn accumulates the
  user message and assistant reply in the checkpointed state.

## Long-term memory

Each record (see `memory/long_term/schema.py`) carries: `memory_id`, `user_id`,
`content`, `memory_type`, `embedding`, provenance (`source_thread_id`,
`source_message_ids`), `importance`, `confidence`, timestamps, `access_count`,
`expires_at`, `status`, `version`, `content_hash`, `metadata`.

**Memory types:** preference, episodic, conversation_summary, tool_observation,
decision, feedback, constraint, travel_history.

**Statuses:** active, superseded, deleted, expired, pending_review. Only `active`
memories are retrievable.

### Write pipeline (`memory/long_term/repository.py`)

```
embed → exact-duplicate check → contradiction check (supersede) →
semantic-duplicate check → create
```

- **Exact duplicate**: identical normalized content (same `content_hash`) → ignored.
- **Contradiction**: same preference dimension, different value → the old memory is
  superseded and the new one stored. Checked *before* dedup so a changed preference
  is never mistaken for a duplicate.
- **Semantic duplicate**: cosine similarity ≥ `MEMORY_DEDUPLICATION_THRESHOLD` → ignored.

### Retrieval (hybrid)

`retrieve_ranked` combines cosine similarity with recency and importance:

```
score = 0.6·similarity + 0.2·importance + 0.2·recency
```

Every query is scoped by a trusted `@user_id` filter and limited to `active`,
non-expired memories. The filter is built only in `build_filter` — never by the LLM.

## Structured memory

A single RedisJSON document per user (`profile:{user_id}`). Partial updates touch
only the named JSON path (never the whole document), under optimistic concurrency:
a Lua compare-and-set verifies the `version` before applying changes.

Sensitive fields (loyalty numbers, …) are only written **after explicit user
confirmation** and are flagged `verified`. The initial project never stores
passport numbers, payment-card data, or passwords.

## Decision policy (`memory/policy/`)

A deterministic engine decides what to do with each user message:

| Signal | Decision |
|--------|----------|
| "for this trip only" | short_term_only |
| "from now on" (directive) | write_long_term + write_structured |
| "always / usually" (habit) | write_long_term + request_confirmation |
| explicit correction / contradiction | supersede_existing |
| "forget / delete" | delete_existing |
| loyalty ID | request_confirmation → write_structured after confirm |
| nothing memorable | ignore |

## Context assembly (`agent/services/context_assembler.py`)

The LLM receives a bounded text block with **confirmed structured facts** and
**inferred long-term memories** in separate, labeled sections. Long-term items
carry `[type, confidence=…]`. Loyalty numbers are masked. No raw Redis metadata
(ids, keys, embeddings) ever reaches the model. A token budget trims the
lowest-priority memories first.
