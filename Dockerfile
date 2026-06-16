# Multi-stage build for the Memora Travel API (Phase 20).
# Stage 1 installs dependencies into a venv; stage 2 is a slim runtime image
# running as a non-root user.

FROM python:3.12-slim AS builder

# uv is copied from its official image for fast, reproducible installs.
COPY --from=ghcr.io/astral-sh/uv:0.11.19 /uv /bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

# Install only the main dependencies (not the dev extra) into /app/.venv.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev


FROM python:3.12-slim AS runtime

# Non-root application user.
RUN groupadd --system app && useradd --system --gid app --home-dir /app app

WORKDIR /app

# Bring in the prepared virtualenv and the source.
COPY --from=builder /app/.venv /app/.venv
COPY . /app

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONPATH=/app \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

RUN chown -R app:app /app
USER app

EXPOSE 8000

CMD ["uvicorn", "apps.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
