# Memora Travel — developer commands.
#
# On Windows, `make` may not be installed. Each target maps 1:1 to a `uv`
# command you can run directly, e.g.:  uv run pytest -m unit
# The equivalents are listed in README.md under "Without make".

.DEFAULT_GOAL := help
.PHONY: help sync lint format typecheck test test-unit test-integration cov clean up down ps logs

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

sync: ## Install/update dependencies and the virtualenv
	uv sync --extra dev

lint: ## Run ruff lint checks
	uv run ruff check .

format: ## Auto-format with ruff
	uv run ruff format .
	uv run ruff check . --fix

typecheck: ## Run mypy static type checking
	uv run mypy core

test: ## Run the full test suite
	uv run pytest

test-unit: ## Run only unit tests (no infrastructure needed)
	uv run pytest -m unit

test-integration: ## Run integration tests (requires Docker services up)
	uv run pytest -m integration

cov: ## Run tests with coverage report
	uv run pytest --cov --cov-report=term-missing

clean: ## Remove caches and build artifacts
	rm -rf .pytest_cache .mypy_cache .ruff_cache htmlcov .coverage coverage.xml

up: ## Start Redis Stack + PostgreSQL in the background
	docker compose up -d

down: ## Stop the infrastructure (keeps named volumes)
	docker compose down

ps: ## Show infrastructure container status
	docker compose ps

logs: ## Tail infrastructure logs
	docker compose logs -f
