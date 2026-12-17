"""FastAPI application: REST API (/api, schema at /openapi.json) and the HTML dashboard.

Start it with `ajs dashboard start` (detached, 127.0.0.1 only). For development:
``python -m ajs.main --port 8765``.
"""

from __future__ import annotations

import argparse
import importlib
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import IntegrityError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import __version__
from .api.crud import build_router
from .api.entities import ENTITY_SPECS
from .api.routes import router as api_router
from .config import APP_DIR, DEFAULT_PORT, HOST, DataPaths, current_paths, db_url
from .db import ensure_migrated, make_engine, run_migrations
from .services.errors import ServiceError
from .services.profile import load_profile
from .timeutil import configure_timezone

DESCRIPTION = """
Local API of Agentic Job Search. Datetimes are returned in your local time zone with
an offset; input without a zone is read as local time. Allowed vocabulary values:
`GET /api/meta`. Status changes are always written to the application history
(`/api/applications/{id}/status`). Send `X-AJS-Actor: user|agent|automation|system`
to say who made a change (default: agent).
"""

# Optional routers contributed by other modules (looked up at start-up, skipped when absent).
OPTIONAL_ROUTERS = ("ajs.web.approvals",)


def _include_optional(app: FastAPI) -> list[str]:
    included = []
    for name in OPTIONAL_ROUTERS:
        try:
            module = importlib.import_module(name)
        except ModuleNotFoundError as exc:
            if exc.name == name:
                continue
            raise
        router = getattr(module, "router", None)
        if router is not None:
            app.include_router(router)
            included.append(name)
    return included


def create_app(paths: DataPaths | None = None, *, url: str | None = None) -> FastAPI:
    paths = paths or current_paths()
    database_url = url or db_url(paths)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if url is None:
            ensure_migrated(paths)  # backup, upgrade and recompute derived values, as the CLI does
        else:
            run_migrations(database_url)
        configure_timezone((load_profile(paths).get("candidate") or {}).get("timezone"))
        app.state.engine = make_engine(database_url)
        yield
        app.state.engine.dispose()

    # No Swagger/ReDoc pages: they load scripts from a public CDN onto the dashboard origin.
    app = FastAPI(
        title="Agentic Job Search",
        version=__version__,
        description=DESCRIPTION,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
    )
    app.state.paths = paths
    # DNS-rebinding protection: only local host names are accepted ("testserver" only under pytest).
    hosts = ["127.0.0.1", "localhost"] + (["testserver"] if "pytest" in sys.modules else [])
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)

    @app.middleware("http")
    async def security_headers(request: Request, call_next: Any) -> Any:
        response = await call_next(request)
        # No page of the dashboard may be framed by another site (clickjacking of buttons and forms).
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Content-Security-Policy", "frame-ancestors 'none'")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        return response

    app.mount("/static", StaticFiles(directory=APP_DIR / "static"), name="static")

    app.include_router(api_router)
    for spec in ENTITY_SPECS:
        app.include_router(build_router(spec))
    # Hook point for the approval route (ajs/web/approvals.py, added by the approval-gate module).
    app.state.optional_routers = _include_optional(app)
    from .web.routes import router as web_router

    app.include_router(web_router)

    @app.exception_handler(ServiceError)
    async def service_error(_request: Request, exc: ServiceError) -> JSONResponse:
        content: dict[str, Any] = {"detail": exc.message}
        if exc.details:
            content["errors"] = exc.details
        return JSONResponse(status_code=exc.http_status, content=content)

    @app.exception_handler(IntegrityError)
    async def integrity_error(_request: Request, exc: IntegrityError) -> JSONResponse:
        message = str(exc.orig)
        if "FOREIGN KEY" in message:
            detail = "A related record does not exist (check the *_id fields)"
        elif "UNIQUE" in message:
            detail = f"Such a record already exists ({message})"
        else:
            detail = f"Data integrity error: {message}"
        return JSONResponse(status_code=409, content={"detail": detail})

    return app


def main(argv: list[str] | None = None) -> None:
    """Run the server in the foreground (used by `ajs dashboard start` in a detached process)."""
    import uvicorn

    parser = argparse.ArgumentParser(prog="python -m ajs.main", description="Agentic Job Search dashboard and API")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = parser.parse_args(argv)
    uvicorn.run(create_app(), host=HOST, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
