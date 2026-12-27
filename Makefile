.PHONY: up down run test lint

up:    ## start Postgres and wait until it is healthy
	docker compose up -d --wait

down:  ## stop services (add -v by hand to delete the data)
	docker compose down

run:   ## start the API on http://localhost:8000
	uv run uvicorn app.api.main:app --reload

test:
	uv run pytest -v

lint:
	uv run ruff check . && uv run ruff format --check .
