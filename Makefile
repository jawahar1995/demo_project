# Greenlight — top-level convenience targets.
# Thin wrappers around scripts/test.sh and the supervisor service controls.

.PHONY: help test test-backend test-frontend test-coverage test-live test-all test-stress test-quarantined test-quarantined-bucket test-unit test-integration lint restart-backend restart-frontend services docker-up docker-down

help: ## Show this help.
	@awk 'BEGIN {FS = ":.*##"} /^[a-zA-Z_-]+:.*##/ {printf "  \033[36m%-22s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)

test: ## Run default test suites (backend unit lane + frontend).
	@bash scripts/test.sh

test-backend: ## Backend pytest — UNIT lane only (fast, <10s).
	@bash scripts/test.sh backend

test-unit: ## Alias for test-backend (explicit name).
	@bash scripts/test.sh backend

test-integration: ## Backend pytest — INTEGRATION lane (~12 min, Mongo + HTTP).
	@bash scripts/test.sh integration

test-frontend: ## Frontend jest only.
	@bash scripts/test.sh frontend

test-coverage: ## Backend pytest with --cov reports (terminal + htmlcov/).
	@bash scripts/test.sh coverage

test-live: ## ONLY the live-marked tests (needs real OPENROUTER_API_KEY etc.).
	@bash scripts/test.sh live

test-all: ## Backend + frontend, no marker filters.
	@bash scripts/test.sh all

test-stress: ## Stress suite only.
	@bash scripts/test.sh stress

test-quarantined: ## Run ONLY the quarantined tests (all buckets). Useful for triage.
	@bash scripts/test.sh quarantined

test-quarantined-bucket: ## Run ONLY one quarantine bucket. Usage: make test-quarantined-bucket BUCKET=A   (A | G | bug8 | openrouter)
	@bash scripts/test.sh quarantined-bucket "$(BUCKET)"

lint: ## Run python (ruff if available) + frontend lint.
	-cd backend && python -m ruff check . || echo "(ruff not installed; skipping)"
	cd frontend && CI=true yarn build > /dev/null

restart-backend: ## supervisorctl restart backend
	sudo supervisorctl restart backend

restart-frontend: ## supervisorctl restart frontend
	sudo supervisorctl restart frontend

services: ## supervisorctl status
	sudo supervisorctl status

docker-up: ## Start Mongo + backend + frontend via Docker Compose
	docker compose --env-file .env.docker up --build

docker-down: ## Stop Docker Compose stack
	docker compose --env-file .env.docker down

screenshots: ## Refresh README + marketing screenshots (needs Playwright + running app)
	cd backend && python capture_readme_screens.py
