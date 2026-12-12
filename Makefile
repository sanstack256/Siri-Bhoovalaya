.PHONY: infra-up up down logs migrate test-backend test-frontend clean

infra-up:
	docker compose up -d postgres falkordb redis minio

up:
	docker compose up -d --build

down:
	docker compose down

logs:
	docker compose logs -f --tail=100

migrate:
	docker compose exec backend alembic upgrade head

test-backend:
	docker compose exec backend pytest -v

test-frontend:
	cd frontend && npm test

clean:
	docker compose down -v
