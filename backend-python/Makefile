.PHONY: run migrate install openapi test coverage format format-check

run:
	uv run uvicorn app.main:app --reload --port 8000

migrate:
	uv run alembic upgrade head

install:
	uv sync

# regenerates the checked-in spec from the live app - run after changing any DTO or route
openapi:
	uv run python -c "import json; from app.main import app; json.dump(app.openapi(), open('../openapi.json', 'w'), indent=2)"

test:
	uv run pytest

# line coverage of app/ (source set in pyproject.toml); the DB tests need `make docker-infra`, otherwise they are skipped and the number drops
coverage:
	uv run pytest --cov --cov-report=term-missing

format:
	uv run ruff format .

format-check:
	uv run ruff format --check .
