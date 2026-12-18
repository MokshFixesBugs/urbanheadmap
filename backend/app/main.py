"""FastAPI application factory with structured ASGI logging, rate limiting, and clean error handlers."""
from __future__ import annotations

from contextlib import asynccontextmanager
import json
import logging
import time
import uuid

from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from app import __version__
from app.cache import get_cache
from app.config import get_settings
from app.limiter import sync_limiter_config
from app.request_keys import (
    extract_request_key_overrides,
    reset_request_key_overrides,
    set_request_key_overrides,
)
from app.routers import advisory, analysis, export, geocode, health, keys, mitigation
from app.services.security import redact_secrets, scrub_validation_errors
from app.services.weather import close_weather_clients


def _configure_logging() -> logging.Logger:
    settings = get_settings()
    level = getattr(logging, settings.log_level.upper(), logging.INFO)
    logging.basicConfig(level=level, format="%(message)s")
    return logging.getLogger("uhi.api")


logger = _configure_logging()


class StructuredLoggingMiddleware:
    """Pure ASGI middleware that attaches X-Request-ID and streams SSE without buffering."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        req_id = uuid.uuid4().hex[:10]
        start = time.perf_counter()
        status_code = 500
        method = scope.get("method", "GET")
        path = scope.get("path", "/")

        async def send_wrapper(message):
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                headers = list(message.get("headers") or [])
                existing = {k.lower() for k, _ in headers}
                headers.append((b"x-request-id", req_id.encode("ascii")))
                if b"x-content-type-options" not in existing:
                    headers.append((b"x-content-type-options", b"nosniff"))
                if b"x-frame-options" not in existing:
                    headers.append((b"x-frame-options", b"SAMEORIGIN"))
                if b"referrer-policy" not in existing:
                    headers.append((b"referrer-policy", b"strict-origin-when-cross-origin"))
                if path.startswith("/api/keys") and b"cache-control" not in existing:
                    headers.append((b"cache-control", b"no-store, no-cache, must-revalidate"))
                    headers.append((b"pragma", b"no-cache"))
                elif path.startswith("/assets/") and b"cache-control" not in existing:
                    headers.append((b"cache-control", b"public, max-age=31536000, immutable"))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            dur_ms = round((time.perf_counter() - start) * 1000.0, 2)
            logger.info(
                json.dumps(
                    {
                        "request_id": req_id,
                        "method": method,
                        "path": path,
                        "status": status_code,
                        "duration_ms": dur_ms,
                    }
                )
            )


class RequestKeyContextMiddleware:
    """Pure ASGI middleware binding request-scoped browser BYOK headers to ContextVar."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        if not get_settings().browser_keys_enabled:
            await self.app(scope, receive, send)
            return

        raw_headers: dict[str, str] = {}
        for k, v in scope.get("headers") or ():
            try:
                key_str = k.decode("latin-1").lower()
                if key_str.startswith("x-uhi-"):
                    raw_headers[key_str] = v.decode("latin-1")
            except Exception:
                continue

        overrides = extract_request_key_overrides(raw_headers) if raw_headers else None
        token = set_request_key_overrides(overrides)
        try:
            await self.app(scope, receive, send)
        finally:
            reset_request_key_overrides(token)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    removed = get_cache().prune_expired()
    logger.info(json.dumps({"event": "startup", "version": __version__, "pruned_cache_entries": removed}))
    try:
        yield
    finally:
        await close_weather_clients()


def create_app() -> FastAPI:
    settings = get_settings()
    limiter = sync_limiter_config(settings.rate_limit_enabled)

    app = FastAPI(
        title="Urban Heat Island (UHI) Intelligence API",
        version=__version__,
        description="Production Earth-Observation UHI analytics powered by Landsat 8+9, ESA WorldCover, MODIS, GHSL, Open-Meteo, and Gemini AI.",
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )
    app.state.limiter = limiter

    # Starlette executes middlewares in LIFO order: last added is outermost.
    app.add_middleware(RequestKeyContextMiddleware)

    if settings.rate_limit_enabled:
        app.add_middleware(SlowAPIMiddleware)

    app.add_middleware(StructuredLoggingMiddleware)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list(),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=["Content-Disposition"],
    )

    @app.exception_handler(HTTPException)
    async def http_exception_handler(_request: Request, exc: HTTPException):
        return JSONResponse(status_code=exc.status_code, content={"error": str(exc.detail)})

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        scrubbed = scrub_validation_errors(
            jsonable_encoder(exc.errors()),
            scrub_all=request.url.path.startswith("/api/keys"),
        )
        return JSONResponse(
            status_code=422,
            content={"error": "Invalid request parameters", "details": scrubbed},
        )

    @app.exception_handler(RateLimitExceeded)
    async def rate_limit_handler(_request: Request, _exc: RateLimitExceeded):
        return JSONResponse(status_code=429, content={"error": "Rate limit exceeded. Please slow down."})

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_request: Request, exc: Exception):
        logger.exception("Unhandled server error: %s", redact_secrets(exc))
        return JSONResponse(status_code=500, content={"error": "Internal server error. Check server logs for details."})

    app.include_router(health.router)
    app.include_router(keys.router)
    app.include_router(geocode.router)
    app.include_router(analysis.router)
    app.include_router(mitigation.router)
    app.include_router(advisory.router)
    app.include_router(export.router)

    dist_dir = settings.resolved_frontend_dist_path()
    if dist_dir is not None and (dist_dir / "index.html").is_file():
        dist_root = dist_dir.resolve()
        assets_dir = dist_root / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

        @app.api_route("/{full_path:path}", methods=["GET", "HEAD"], include_in_schema=False)
        @limiter.exempt
        async def serve_spa(request: Request, full_path: str):
            clean_path = full_path.lstrip("/")
            if clean_path == "api" or clean_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="Not found")
            if clean_path:
                try:
                    candidate = (dist_root / clean_path).resolve()
                    if candidate.is_relative_to(dist_root) and candidate.is_file():
                        return FileResponse(candidate)
                except (OSError, ValueError):
                    pass
            return FileResponse(
                dist_root / "index.html",
                headers={"Cache-Control": "no-cache"},
            )

    return app


app = create_app()
