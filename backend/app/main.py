"""DentalReach AI — FastAPI application."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, OperationalError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.agents.runner_registry import registry
from app.api.deps import CSRF_HEADER, csrf_protect
from app.api.v1 import auth, clinics, dashboard, research
from app.core.config import get_settings
from app.core.logging import configure_logging, redact
from app.db.session import dispose_engine, get_engine, session_scope
from app.services.research_control import reattach_on_startup

logger = logging.getLogger("app")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level)
    if settings.jwt_secret is None:
        logger.warning("JWT_SECRET is not set: login is disabled until it is configured.")
    if not settings.managed_agents_configured():
        logger.warning(
            "Managed Agents is not fully configured (ANTHROPIC_API_KEY / ANTHROPIC_AGENT_ID / "
            "ANTHROPIC_ENVIRONMENT_ID). Research cannot start until they are set."
        )
    get_engine()
    if app.state.reattach_on_startup:
        try:
            async with session_scope() as db:
                n = await reattach_on_startup(db, registry, settings)
            if n:
                logger.info("Re-attached to %d running research session(s)", n)
        except (DBAPIError, OSError) as exc:
            logger.error("Could not check for running sessions at startup: %s", redact(str(exc)))
    yield
    await registry.shutdown()
    await dispose_engine()


def create_app(*, reattach: bool = True) -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="DentalReach AI API",
        version="1.0.0",
        description=(
            "Autonomous dental clinic prospecting powered by Claude Managed Agents. "
            "All outreach stays in draft until a human approves it; nothing is sent automatically."
        ),
        lifespan=lifespan,
        docs_url=None if settings.is_production else "/docs",
        redoc_url=None if settings.is_production else "/redoc",
        openapi_url=None if settings.is_production else "/openapi.json",
    )
    app.state.reattach_on_startup = reattach

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", CSRF_HEADER, "Last-Event-ID"],
        max_age=600,
    )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):  # type: ignore[no-untyped-def]
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        return response

    # ------------------------------------------------------------- error handlers
    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=getattr(exc, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [
            {"loc": list(e.get("loc", ())), "msg": e.get("msg", "invalid"), "type": e.get("type", "")}
            for e in exc.errors()
        ]
        return JSONResponse({"detail": errors}, status_code=status.HTTP_422_UNPROCESSABLE_CONTENT)

    # asyncpg raises plain OSError/ConnectionRefusedError when it cannot connect.
    @app.exception_handler(OperationalError)
    @app.exception_handler(DBAPIError)
    @app.exception_handler(OSError)
    async def db_unavailable(_: Request, exc: Exception) -> JSONResponse:
        logger.error("Database error: %s", redact(str(exc))[:500])
        return JSONResponse({"detail": "Database unavailable. Please try again."}, status_code=503)

    @app.exception_handler(Exception)
    async def unhandled(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error: %s", type(exc).__name__)
        return JSONResponse({"detail": "Internal server error"}, status_code=500)

    # ------------------------------------------------------------- routes
    api = APIRouter(prefix="/api/v1", dependencies=[Depends(csrf_protect)])
    api.include_router(auth.router)
    api.include_router(research.router)
    api.include_router(clinics.router)
    api.include_router(dashboard.router)
    app.include_router(api)

    @app.get("/health", tags=["health"])
    async def health() -> dict[str, object]:
        db_ok = True
        try:
            async with session_scope() as db:
                await db.execute(text("SELECT 1"))
        except Exception:
            db_ok = False
        return {
            "status": "ok" if db_ok else "degraded",
            "database": db_ok,
            "managed_agents_configured": get_settings().managed_agents_configured(),
        }

    return app


app = create_app()
