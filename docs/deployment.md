# Deployment

This describes the local/demo Docker Compose deployment and what must change for
a real production deployment. The system is **production-oriented**, not
production-ready (see README).

## Compose deployment (local / demo)

```bash
docker compose up --build
```

Services: `api`, `redis` (Redis Stack), `postgres`, `prometheus`, `grafana`,
`otel-collector`. The API image is a multi-stage build that runs as a non-root
user.

### Configuration (env)

The API reads typed settings from environment variables (see `.env.example` and
`core/config.py`). In compose, the API service sets:

```
APP_ENV=development            # dev-header auth enabled for the demo
REDIS_URL=redis://redis:6379
POSTGRES_URL=postgresql+asyncpg://memora:memora@postgres:5432/memora
LLM_PROVIDER=mock              # offline by default
EMBEDDING_PROVIDER=deterministic
EMBEDDING_DIMENSION=256
OTEL_ENABLED=true
OTEL_EXPORTER_OTLP_ENDPOINT=http://otel-collector:4318/v1/traces
```

Switch to real providers by setting `LLM_PROVIDER=openai-compatible`,
`LLM_API_KEY`, `LLM_BASE_URL`, and the matching `EMBEDDING_*` values. The
embedding dimension must match the model and the existing index.

## Schema management

Tests and the compose demo create tables automatically. For production, run
migrations explicitly:

```bash
uv run alembic upgrade head
```

## What must change for production

| Area | Demo | Production requirement |
|------|------|------------------------|
| Auth | dev header | real IdP / JWT via the `Authenticator` seam; `APP_ENV=production` disables the dev header |
| Secrets | env in compose | a secrets manager; never in images or git |
| TLS | none | terminate TLS at a gateway/ingress |
| Redis | single node, default auth | clustered/HA, `REDIS_PASSWORD`, `maxmemory-policy noeviction` |
| PostgreSQL | single container | managed/HA instance, least-privilege role, backups |
| Rate limiting | per-process counter | distributed quota service |
| Audit consistency | Redis-first best effort | durable outbox for Redis↔PostgreSQL |
| Scaling | single API instance | multiple replicas behind a load balancer |
| Monitoring | Prometheus + Grafana + OTel | on-call ownership, alerts, dashboards, log aggregation |
| Load/chaos testing | not done | required before "production-ready" |

## Resource guidance (starting point)

| Service | CPU | Memory |
|---------|-----|--------|
| api | 0.5–1 vCPU | 512 MB–1 GB |
| redis | 0.5 vCPU | 512 MB+ (sized to memory volume) |
| postgres | 0.5–1 vCPU | 512 MB–1 GB |

Tune with real load measurements.
