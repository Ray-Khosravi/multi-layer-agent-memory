# API Examples

Base URL (local): `http://localhost:8000`. Interactive docs: `/docs`.

Identity is supplied with the `X-Dev-User-ID` header (development authenticator).
In production this header is disabled and a real provider is required.

## Health

```bash
curl http://localhost:8000/health/live
# {"status":"alive"}

curl http://localhost:8000/health/ready
# {"status":"ready","checks":{"redis":"ok","postgres":"ok"}}
```

## Conversations

```bash
# Create a thread
curl -X POST http://localhost:8000/api/v1/conversations \
  -H "X-Dev-User-ID: demo-user"
# {"thread_id":"thr_..."}

# Send a message (idempotent if you add Idempotency-Key)
curl -X POST http://localhost:8000/api/v1/conversations/thr_XXX/messages \
  -H "X-Dev-User-ID: demo-user" -H "Content-Type: application/json" \
  -d '{"content":"I prefer aisle seats and quiet non-smoking hotels near transit"}'
# {"response":"Would you like me to save this to your profile: ...?","pending_confirmation":true,"degraded":false}

# Confirm
curl -X POST http://localhost:8000/api/v1/conversations/thr_XXX/messages \
  -H "X-Dev-User-ID: demo-user" -H "Content-Type: application/json" \
  -d '{"content":"yes please"}'

# Read / delete the thread
curl http://localhost:8000/api/v1/conversations/thr_XXX -H "X-Dev-User-ID: demo-user"
curl -X DELETE http://localhost:8000/api/v1/conversations/thr_XXX -H "X-Dev-User-ID: demo-user"
```

## Structured profile

```bash
curl http://localhost:8000/api/v1/users/demo-user/profile -H "X-Dev-User-ID: demo-user"

curl -X PATCH http://localhost:8000/api/v1/users/demo-user/profile \
  -H "X-Dev-User-ID: demo-user" -H "Content-Type: application/json" \
  -d '{"updates":{"preferred_language":"fr"},"expected_version":1}'
```

## Long-term memories

```bash
# Create
curl -X POST http://localhost:8000/api/v1/users/demo-user/memories \
  -H "X-Dev-User-ID: demo-user" -H "Content-Type: application/json" \
  -d '{"content":"User prefers quiet hotels near transit"}'

# Search (hybrid retrieval)
curl -X POST http://localhost:8000/api/v1/users/demo-user/memories/search \
  -H "X-Dev-User-ID: demo-user" -H "Content-Type: application/json" \
  -d '{"query":"quiet hotel near transit","k":5}'

# Delete one (soft delete)
curl -X DELETE http://localhost:8000/api/v1/users/demo-user/memories/mem_XXX \
  -H "X-Dev-User-ID: demo-user"
```

## Privacy and consent

```bash
curl -X POST http://localhost:8000/api/v1/users/demo-user/consent \
  -H "X-Dev-User-ID: demo-user" -H "Content-Type: application/json" \
  -d '{"consent_type":"long_term_memory","granted":true}'

curl http://localhost:8000/api/v1/users/demo-user/consent -H "X-Dev-User-ID: demo-user"
curl -X POST http://localhost:8000/api/v1/users/demo-user/memory-export -H "X-Dev-User-ID: demo-user"
curl -X POST http://localhost:8000/api/v1/users/demo-user/memory-delete-all -H "X-Dev-User-ID: demo-user"
```

## Travel tools

```bash
curl -X POST http://localhost:8000/api/v1/trips/search \
  -H "X-Dev-User-ID: demo-user" -H "Content-Type: application/json" \
  -d '{"origin":"YYZ","destination":"FCO","departure_date":"2026-09-10"}'
```

## Error shape

```json
{ "error": "authorization_error", "message": "You may only access your own data", "details": {} }
```

| Status | Meaning |
|--------|---------|
| 401 | not authenticated (missing/invalid identity) |
| 403 | authenticated but not authorized (cross-user) |
| 404 | resource not found |
| 409 | concurrency conflict / duplicate |
| 422 | request validation failed |
| 429 | rate limited |
| 503 | a dependency is unavailable |
