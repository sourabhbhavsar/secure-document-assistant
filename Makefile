.PHONY: env up down migrate seed run requeue reindex logs test lint

env:   ## create .env with random passwords and secrets
	@test ! -e .env || { echo ".env already exists; delete it first to recreate"; exit 1; }
	@sed -e "s/^OWNER_DB_PASSWORD=$$/OWNER_DB_PASSWORD=$$(openssl rand -hex 16)/" \
	     -e "s/^APP_DB_PASSWORD=$$/APP_DB_PASSWORD=$$(openssl rand -hex 16)/" \
	     -e "s/^S3_ACCESS_KEY=$$/S3_ACCESS_KEY=$$(openssl rand -hex 8)/" \
	     -e "s/^S3_SECRET_KEY=$$/S3_SECRET_KEY=$$(openssl rand -hex 24)/" \
	     -e "s/^WORKER_DB_PASSWORD=$$/WORKER_DB_PASSWORD=$$(openssl rand -hex 16)/" \
	     -e "s/^REDIS_PASSWORD=$$/REDIS_PASSWORD=$$(openssl rand -hex 16)/" \
	     -e "s/^JWT_SECRET=$$/JWT_SECRET=$$(openssl rand -hex 32)/" \
	     -e "s/^SEED_PASSWORD=$$/SEED_PASSWORD=$$(openssl rand -hex 8)/" .env.example > .env
	@echo "wrote .env"

up:    ## start the database, file storage, queue and worker
	docker compose up -d --wait postgres
	docker compose exec -T postgres bash /docker-entrypoint-initdb.d/02-worker-role.sh
	docker compose up -d --build --wait

down:  ## stop services (add -v by hand to delete the data)
	docker compose down

migrate: ## create or update the tables
	uv run alembic upgrade head

seed:    ## load Alice, Bob and their documents
	uv run python -m seed.load

run:   ## start the API on http://localhost:8000
	uv run uvicorn app.api.main:app --reload

requeue: ## queue unfinished uploads again
	docker compose exec worker .venv/bin/python -m app.worker.requeue

reindex: ## split and embed every document again
	docker compose exec worker .venv/bin/python -m app.worker.reindex

logs:   ## follow the worker's log
	docker compose logs -f worker

test:
	uv run pytest -v

lint:
	uv run ruff check . && uv run ruff format --check .
