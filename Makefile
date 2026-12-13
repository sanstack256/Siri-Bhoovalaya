.PHONY: infra-up up down logs migrate test-backend test-frontend lint backup restore-drill evaluate benchmark clean

infra-up:
	docker compose up -d postgres falkordb redis minio

up:
	docker compose up -d --build

down:
	docker compose down

logs:
	docker compose logs -f --tail=100

migrate:
	docker compose exec -T backend alembic upgrade head

test-backend:
	docker compose exec -T backend pytest -v

test-frontend:
	cd frontend && npm test

lint:
	docker compose exec -T backend ruff check src tests

backup:
	bash scripts/backup.sh

restore-drill:
	@LATEST=$$(ls -1dt backups/*/ 2>/dev/null | head -n 1); \
	if [ -z "$$LATEST" ]; then echo "Run 'make backup' first"; exit 1; fi; \
	bash scripts/restore_drill.sh "$$LATEST"

evaluate:
	curl -s http://localhost:8000/api/v1/evaluation/run | python3 -m json.tool

benchmark:
	curl -s "http://localhost:8000/api/v1/evaluation/benchmark?iterations=10" | python3 -m json.tool

clean:
	docker compose down -v
