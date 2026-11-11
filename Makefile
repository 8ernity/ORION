.PHONY: help install lint typecheck test openapi check dev clean

help:
	@echo "Available commands:"
	@echo "  make install    - Sync dependencies with uv and npm"
	@echo "  make lint       - Run ruff linter and formatting checks"
	@echo "  make typecheck  - Run mypy and tsc strict typechecks"
	@echo "  make test       - Run pytest test suite"
	@echo "  make openapi    - Export OpenAPI contract to packages/contracts/generated"
	@echo "  make check      - Run all verification gates (lint, typecheck, test)"
	@echo "  make dev        - Start local development services via docker compose"

install:
	uv sync --extra dev
	cd apps/web && npm install

lint:
	uv run ruff check .
	uv run ruff format --check .

typecheck:
	uv run mypy packages services scripts tests
	cd apps/web && npm run typecheck

test:
	uv run pytest -v

openapi:
	uv run python scripts/export_openapi.py

check: lint typecheck test
	@echo "[SUCCESS] All verification gates passed!"

dev:
	docker compose -f infra/docker-compose.yml up --build

clean:
	find . -type d -name "__pycache__" -exec rm -rf {} +
	find . -type d -name ".pytest_cache" -exec rm -rf {} +
	find . -type d -name ".mypy_cache" -exec rm -rf {} +
	find . -type d -name ".ruff_cache" -exec rm -rf {} +
