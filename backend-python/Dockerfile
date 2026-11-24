# Backend API image - started by the root docker-compose.yml
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.12.18 /uv /usr/local/bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:${PATH}"

WORKDIR /app

# cwltool --validate needs Node.js to check JavaScript expressions (InlineJavascriptRequirement)
# - without it a valid tool with such an expression is refused on upload
RUN apt-get update \
    && apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/*

# dependencies first, so a code change doesn't reinstall them
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# migrations run once before the workers start (see CMD) and read alembic.ini from the
# working directory; config/domains.json is read at runtime
COPY alembic.ini ./
COPY alembic ./alembic
COPY config ./config
COPY app ./app

RUN useradd --create-home --uid 1000 api
USER api

EXPOSE 8000
# 8 worker processes - one saturated early under load. Each runs the lifespan, so the
# migrations run here once instead: with AUTO_MIGRATE, 8 workers would race to apply the
# same revision. AUTO_MIGRATE=false keeps them from trying; `make run` still migrates.
ENV AUTO_MIGRATE=false
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 8"]
