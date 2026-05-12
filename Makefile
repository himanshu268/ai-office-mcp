.PHONY: dev dev-down test lint codegen migrate demo-phase1 demo-live load-test

# ─── Development ──────────────────────────────────────────────
dev:
	docker compose -f infra/compose/dev.yml up -d
	@echo "✓ PostgreSQL: localhost:5432  Redis: localhost:6379"
	@echo "✓ Starting backend..."
	cd packages/office-mcp-py && uv run uvicorn office_mcp.api.app:create_app --factory --reload --host 0.0.0.0 --port 8000 &
	@echo "✓ Backend: http://localhost:8000"

dev-down:
	docker compose -f infra/compose/dev.yml down

dev-db:
	docker compose -f infra/compose/dev.yml up -d postgres redis

# ─── Testing ──────────────────────────────────────────────────
test:
	cd packages/office-mcp-py && uv run pytest tests/ -v

test-cov:
	cd packages/office-mcp-py && uv run pytest tests/ -v --cov=office_mcp --cov-report=html

test-integration:
	cd tests/integration && uv run pytest -v

load-test:
	cd tests/integration && uv run pytest test_load.py -v

# ─── Linting ──────────────────────────────────────────────────
lint:
	cd packages/office-mcp-py && uv run ruff check . && uv run ruff format --check .

lint-fix:
	cd packages/office-mcp-py && uv run ruff check --fix . && uv run ruff format .

typecheck:
	cd packages/office-mcp-py && uv run mypy office_mcp/

# ─── Code Generation ─────────────────────────────────────────
codegen:
	@echo "Generating Python types from JSON Schema..."
	cd packages/office-mcp-shared && datamodel-codegen \
		--input schemas/ \
		--output generated/python/event_types.py \
		--output-model-type typeddict \
		--target-python-version 3.12
	@echo "Generating TypeScript types from JSON Schema..."
	cd packages/office-mcp-shared && npx json-schema-to-typescript \
		schemas/**/*.json \
		-o generated/typescript/
	@echo "✓ Codegen complete"

# ─── Database ─────────────────────────────────────────────────
migrate:
	cd packages/office-mcp-py && uv run python -m office_mcp.persistence.migrate

# ─── Demos ────────────────────────────────────────────────────
demo-phase1:
	cd demos/phase1 && uv run python demo.py

demo-live:
	@echo "→ Make sure backend (make dev) and frontend (npm run dev) are running."
	python demos/phase7/demo_live.py
