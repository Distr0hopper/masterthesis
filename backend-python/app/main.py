import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.exception.handlers import register_exception_handlers
from app.api.util.endpoints import api_router
from app.api.util.server_timing import ServerTimingMiddleware
from app.config import get_settings
from app.infrastructure.db.migrations import run_migrations
from app.infrastructure.format_service.format_service_client import close_shared_http, open_shared_http

logging.basicConfig(level=logging.INFO)
# alembic.ini sets the root logger to WARNING; give our own logger namespace an
# explicit level so it's unaffected once alembic's env.py re-applies that config.
logging.getLogger("app").setLevel(logging.INFO)
logger = logging.getLogger("app.main")

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    await run_migrations()
    open_shared_http()
    logger.info(f"Swagger UI available at http://localhost:{settings.port}/docs")
    yield
    await close_shared_http()


app = FastAPI(
    title="Component Repository API",
    description="REST API for managing CWL-based workflow components",
    version="1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.cors_origin],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
    # downloads go through apiClient.getBlob, which names the file from this header - a
    # cross-origin response hides it from JS unless it is exposed
    expose_headers=["Content-Disposition"],
    max_age=3600,
)

# outermost, so `total` covers CORS and the exception handlers too
app.add_middleware(ServerTimingMiddleware)

register_exception_handlers(app)
app.include_router(api_router)
