# All commands run from the worker-observability/ directory.
#
# Podman users: set DOCKER_HOST before running make targets:
#   export DOCKER_HOST=unix:///run/user/$(id -u)/podman/podman.sock
# (Run `podman system service --time=0 &` first to start the Podman socket.)

REDIS_CONTAINER ?= worker-observability-redis-1
# When using Podman directly (not compose), override with:
#   REDIS_CONTAINER=redis-obs make queue-status

.PHONY: up up-dd down producer worker test queue-status failure-test \
        tf-init tf-plan tf-apply tf-destroy

# ── Infrastructure ─────────────────────────────────────────────────────────────

up:
	docker compose up -d
	@echo "Redis is up. Run 'make producer' and 'make worker' in separate terminals."

up-dd:
	docker compose --profile datadog up -d
	@echo "Redis + Datadog Agent are up."

down:
	docker compose --profile datadog down
	@echo "All containers stopped."

# ── Application ────────────────────────────────────────────────────────────────

producer:
	python -m src.producer

worker:
	python -m src.worker

# ── Tests ──────────────────────────────────────────────────────────────────────

test:
	python -m pytest tests/ -v --tb=short

# ── Queue inspection ──────────────────────────────────────────────────────────

queue-status:
	@echo "=== Stream lengths ==="
	@docker compose exec redis redis-cli XLEN jobs 2>/dev/null || \
	 podman exec $(REDIS_CONTAINER) redis-cli XLEN jobs
	@echo "  jobs (main stream)"
	@docker compose exec redis redis-cli XLEN jobs:dlq 2>/dev/null || \
	 podman exec $(REDIS_CONTAINER) redis-cli XLEN jobs:dlq
	@echo "  jobs:dlq"
	@echo "=== Consumer group info ==="
	@docker compose exec redis redis-cli XINFO GROUPS jobs 2>/dev/null || \
	 podman exec $(REDIS_CONTAINER) redis-cli XINFO GROUPS jobs

# ── Failure simulation ─────────────────────────────────────────────────────────

failure-test:
	bash scripts/failure_test.sh

# ── Terraform ─────────────────────────────────────────────────────────────────
# Source .env first: set -a && source .env && set +a

tf-init:
	cd terraform && terraform init

tf-plan:
	cd terraform && terraform plan

tf-apply:
	cd terraform && terraform apply -auto-approve

tf-destroy:
	cd terraform && terraform destroy -auto-approve
