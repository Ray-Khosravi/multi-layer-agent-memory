# ADR-0001: Three-Layer Memory Architecture

**Status:** Accepted  
**Date:** 2026-06-14  
**Deciders:** Project architect  

---

## Context

A stateful AI travel assistant must remember information at three different timescales
and with three different access patterns:

1. **Within a conversation** — fast, ephemeral, tied to one session
2. **Across sessions** — semantic recall of past preferences and episodes
3. **Exact queryable facts** — loyalty numbers, confirmed preferences, consent state

A naive approach — stuffing all prior messages into the prompt — fails because:

- Context windows have token limits
- Old messages are not semantically ranked by relevance
- Exact facts get buried in narrative text
- LLM hallucinations corrupt "remembered" facts
- There is no audit trail for fact updates
- Privacy controls (delete, export) become impossible
- Application restart loses all state

---

## Decision

Use **three distinct memory layers**, each with its own technology, access pattern,
and lifecycle:

| Layer | Technology | Access Pattern | Lifecycle |
|-------|-----------|----------------|-----------|
| Short-term | RedisSaver + LangGraph | Key-value by thread_id | TTL, per-session |
| Long-term | Redis Vector Search | Semantic similarity + filters | Versioned, supersedable |
| Structured | RedisJSON | Exact path read/write | Versioned, audited |

PostgreSQL provides durable audit, user records, and business data that Redis cannot
provide with ACID guarantees.

---

## Alternatives Considered

### Alternative A: Single vector database for all memory

Store everything — short-term messages, profile facts, episodic memories — as vectors.

**Rejected because:**
- Exact facts (loyalty ID = "AC-123456") require exact retrieval, not approximate similarity
- Vector search cannot guarantee a loyalty number is returned verbatim
- No atomic partial updates for profile fields
- Conversation checkpointing is not vector search's purpose
- No built-in TTL per conversation thread
- Harder to enforce "user A cannot see user B's data" at query time

### Alternative B: PostgreSQL for everything

Use PostgreSQL for all three layers including vector search (via pgvector) and
conversation state.

**Rejected because:**
- PostgreSQL is not optimized for sub-millisecond checkpoint reads per message
- pgvector requires more operational setup than Redis Stack for this use case
- LangGraph's built-in RedisSaver makes Redis the natural checkpoint store
- Mixing conversation state into a relational DB complicates schema evolution
- pgvector is a valid production choice for long-term memory but adds operational
  complexity for a project that already uses Redis Stack

**Retained for:** Audit, users, trips, idempotency — where ACID and joins matter.

### Alternative C: In-process memory (Python dict)

Store all state in Python dictionaries in RAM.

**Rejected because:**
- State is lost on process restart
- Cannot scale to multiple worker processes
- No TTL enforcement
- No persistence across deployments
- Not production-oriented

### Alternative D: LangChain ConversationBufferMemory

Use LangChain's built-in memory classes.

**Rejected because:**
- These are in-process; they do not survive restarts
- No user-level isolation
- No semantic retrieval
- No structured profile concept
- Being deprecated in favor of LangGraph state + external stores

### Alternative E: Dedicated vector database (Pinecone, Weaviate, Qdrant)

Use a specialized vector database for long-term memory.

**Partially accepted for future phases** but rejected as the initial implementation because:
- Redis Stack includes vector search, JSON, and checkpointing in one service
- Fewer moving parts for local development
- RedisVL provides a production-grade Python client
- Adding a dedicated vector DB is a valid migration path in Phase 20+

---

## Consequences

### Positive

- Each layer can be optimized, scaled, and replaced independently
- Clear separation makes security boundaries enforceable
- LangGraph RedisSaver integrates natively with Redis Stack
- RedisJSON partial updates prevent accidental profile overwrites
- PostgreSQL audit trail enables GDPR-style export and deletion
- Deterministic fake implementations are possible for all layers in tests

### Negative

- Three technologies means three connection pools and three failure modes
- Redis and PostgreSQL cannot participate in a single ACID transaction —
  compensating logic is required for memory write + audit atomicity
- RedisVL API changed between versions; integration must be verified against
  installed package before use
- Redis Stack (not plain Redis) is required; Docker image is `redis/redis-stack`

### Mitigations

- Compensating write pattern: write to Redis first, then write audit to PostgreSQL;
  on PostgreSQL failure, log the failure and schedule retry (outbox pattern in Phase 14)
- RedisVL version pinned in `pyproject.toml`; smoke test verifies index creation
  before the application accepts traffic
- Health and readiness endpoints verify all three backends before marking ready

---

## Memory Isolation Rule

This is a hard architectural constraint, not a best-effort guideline:

> Every Redis query that touches user data MUST include a `user_id` filter
> constructed by trusted application code.

The LLM must never supply a `user_id`, Redis key, or filter predicate that is used
as a security boundary. These values always come from the authenticated request context.

Violation of this rule is a security defect, not a performance issue.

Explicit cross-user isolation tests are required in every phase that touches memory.

---

## LLM Role Constraint

The LLM in this system:

- **Reads** a bounded, labeled context assembled by application code
- **Writes** candidate outputs that are validated by Pydantic before any persistence
- **Does NOT** write directly to Redis or PostgreSQL
- **Does NOT** construct query filters
- **Does NOT** decide final memory persistence (it proposes candidates; the policy
  engine decides)

This constraint is enforced architecturally, not by prompting alone.

---

## Related Decisions

- ADR-0002 (planned): LLM provider abstraction strategy
- ADR-0003 (planned): PostgreSQL vs Redis consistency model for memory audit
- ADR-0004 (planned): Authentication boundary implementation
