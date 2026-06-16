# Runbook

Operational guide for the Memora Travel platform.

## Start / stop

```bash
docker compose up -d           # start everything
docker compose up --build      # rebuild the API image and start
docker compose ps              # status + health
docker compose logs -f api     # tail API logs
docker compose down            # stop (keeps named volumes / data)
docker compose down -v         # stop AND delete data (destructive)
```

## Endpoints / ports

| Service | URL |
|---------|-----|
| API | http://localhost:8000 (`/docs`, `/metrics`, `/health/*`) |
| Prometheus | http://localhost:9090 |
| Grafana | http://localhost:3000 |
| RedisInsight | http://localhost:8001 |
| OTel collector | OTLP on 4317 (gRPC) / 4318 (HTTP) |

## Health checks

- `GET /health/live` — process is up.
- `GET /health/ready` — Redis and PostgreSQL reachable; returns 503 if not.
- The API container has a Docker healthcheck hitting `/health/live`.

## Key metrics (Prometheus)

- `http_requests_total{path,status}` / `http_request_duration_seconds`
- `agent_runs_total`, `degraded_mode_total`
- `memory_writes_total{action}`, `memory_reads_total`, `memory_write_rejections_total`
- `tool_executions_total{tool,status}`, `llm_requests_total`

### Suggested alerts

| Alert | Condition |
|-------|-----------|
| API down | `up{job="memora-api"} == 0` for 1m |
| High error rate | `rate(http_requests_total{status=~"5.."}[5m])` elevated |
| Degraded mode | `increase(degraded_mode_total[5m]) > 0` |
| Slow requests | p95 `http_request_duration_seconds` above SLO |

## Common incidents

| Symptom | Likely cause | Action |
|---------|--------------|--------|
| `/health/ready` returns 503 | Redis or PostgreSQL down | check `docker compose ps`; restart the backend |
| API won't start | embedding/index dimension mismatch | align `EMBEDDING_DIMENSION` with the index, or drop the index |
| Responses say `degraded:true` | long-term retrieval failing | check Redis; structured + short-term still work |
| 429 responses | rate limit hit | expected under load; raise the limit if legitimate |
| Memory not recalled across sessions | wrong `user_id` / consent off | verify identity and consent |

## Backups (data lives in named volumes)

- `memora-redis-data` — short-term, long-term, structured memory
- `memora-postgres-data` — audit, users, trips, idempotency, consent
- `memora-grafana-data` — dashboards

Snapshot these volumes for backup. Redis AOF persistence is enabled; PostgreSQL
should be backed up with `pg_dump` on a schedule in a real deployment.

## Graceful shutdown

The API lifespan stops accepting work and closes Redis clients and the
PostgreSQL pool on shutdown. `docker compose down` triggers SIGTERM; allow the
container time to drain.
