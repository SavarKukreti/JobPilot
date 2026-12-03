"""FastAPI app factory. Binds to 127.0.0.1 only (hard rule 1)."""

from __future__ import annotations

import os
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from . import __version__
from .api import install_error_handlers, router
from .api_documents import router as documents_router
from .api_insights import router as insights_router
from .api_jobs import router as jobs_router
from .api_resumes import router as resumes_router
from .api_runs import router as runs_router
from .context import AppContext
from .logging_setup import configure_logging
from .paths import AppPaths, default_data_dir

HOST = "127.0.0.1"
DEFAULT_PORT = 8765
LOCAL_HOSTNAMES = {"127.0.0.1", "localhost"}
FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
NOT_BUILT = (
    "<!doctype html><meta charset=utf-8><title>JobPilot</title>"
    "<body style='font-family:system-ui;max-width:40rem;margin:4rem auto;line-height:1.5'>"
    "<h1>JobPilot is running, but the dashboard is not built yet</h1>"
    "<p>Stop this window's server and start JobPilot with <code>./jobpilot</code> from the JobPilot folder. "
    "It builds the dashboard and opens it here.</p></body>"
)


def create_app(data_dir: Path | None = None, *, startup_check: bool = True, log_to_file: bool = True,
               http_transport=None, scheduler: bool = True, frontend_dir: Path | None = None) -> FastAPI:
    paths = AppPaths(Path(data_dir) if data_dir else default_data_dir())

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if log_to_file:
            paths.ensure()
            configure_logging(paths.logs)
        ctx = app.state.ctx = AppContext.create(paths, http_transport=http_transport)
        if startup_check:
            ctx.start_background_check()
        if scheduler:
            ctx.scheduler.start()
            # Catch-up: if today's run time passed while the app was closed, run now.
            threading.Thread(target=ctx.scheduler.catch_up, name="catch-up", daemon=True).start()
        yield
        ctx.scheduler.shutdown()
        ctx.engine.dispose()

    app = FastAPI(title="JobPilot", version=__version__, lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")

    # Blocks DNS-rebinding: only requests addressed to this machine are served.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[*LOCAL_HOSTNAMES, "testserver"])

    @app.middleware("http")
    async def same_origin_writes(request: Request, call_next):
        """Reject state-changing requests sent by other websites open in your browser."""
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("origin")
            if origin and urlparse(origin).hostname not in LOCAL_HOSTNAMES:
                return JSONResponse(status_code=403, content={"detail": "Cross-site request blocked"})
        return await call_next(request)

    app.include_router(router)
    app.include_router(runs_router)
    app.include_router(resumes_router)
    app.include_router(jobs_router)
    app.include_router(documents_router)
    app.include_router(insights_router)
    install_error_handlers(app)

    dist = (frontend_dir or FRONTEND_DIST).resolve()

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        """The built dashboard (frontend/dist), served from the same 127.0.0.1 address."""
        if full_path == "api" or full_path.startswith("api/"):
            return JSONResponse(status_code=404, content={"detail": "Not Found"})
        index = dist / "index.html"
        if not index.is_file():
            return HTMLResponse(NOT_BUILT, status_code=503)
        target = (dist / full_path).resolve()
        if full_path and target.is_file() and dist in target.parents:
            # Built assets have content hashes in their names, so they can be cached for long.
            cache = "public, max-age=31536000, immutable" if "/assets/" in f"/{full_path}" else "no-cache"
            return FileResponse(target, headers={"Cache-Control": cache})
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    return app


def run() -> None:
    import uvicorn

    port = int(os.environ.get("JOBPILOT_PORT", DEFAULT_PORT))
    uvicorn.run(create_app(), host=HOST, port=port, log_level="info")
