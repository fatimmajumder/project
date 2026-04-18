PYTHON ?= python3

.PHONY: install format lint test test-cov check verify run-api run-worker migrate up down

install:
	$(PYTHON) -m pip install --upgrade pip
	$(PYTHON) -m pip install -e ".[dev]"

format:
	ruff format .

lint:
	ruff check .

test:
	pytest

test-cov:
	pytest --cov=app --cov-report=term-missing

check:
	ruff check .
	ruff format --check .

verify: check test

run-api:
	uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

run-worker:
	arq app.worker.WorkerSettings

migrate:
	alembic upgrade head

up:
	docker compose up --build

down:
	docker compose down --remove-orphans
