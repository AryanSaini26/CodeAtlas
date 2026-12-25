"""FastAPI app factory for the CodeAtlas HTTP API."""

from __future__ import annotations

import os
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

try:
    from fastapi import FastAPI, Request, Response
    from fastapi.middleware.cors import CORSMiddleware
    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles
except ImportError as exc:
    raise ImportError(
        "FastAPI is required for codeatlas.api. Install with: pip install '.[api]' from the Stratum checkout"
    ) from exc

from codeatlas import observability
from codeatlas.api.routes import build_router
from codeatlas.graph.store import GraphStore


def _route_prefix(path: str) -> str:
    """Coarse, bounded-cardinality label for Prometheus."""
    if path.startswith("/api/hosted/v1"):
        return "/api/hosted/v1"
    if path.startswith("/api/v1"):
        return "/api/v1"
    if path == "/health":
        return "/health"
    if path == "/metrics":
        return "/metrics"
    return "other"


def create_app(
    db_path: str | Path,
    allow_origins: list[str] | None = None,
    api_key: str | None = None,
    static_dir: str | Path | None = None,
    hosted_db_path: str | Path | None = None,
    allowed_root: str | Path | None = None,
) -> FastAPI:
    """Build a FastAPI app backed by a ``GraphStore``.

    Local mode opens a single graph reader. Hosted mode uses per-repository
    graphs only. Pass ``api_key`` to require ``X-API-Key`` on
    every request. Pass ``static_dir`` pointing at a built frontend bundle
    (``frontend/dist``) to serve the SPA from the same origin under ``/``.
    """
    store = GraphStore.service_reader(db_path) if hosted_db_path is None else None
    hosted_store = None
    sync_worker = None
    if hosted_db_path is not None:
        from codeatlas.hosted import HostedStore
        from codeatlas.hosted_worker import SyncJobWorker

        hosted_store = HostedStore(Path(hosted_db_path))
        sync_worker = SyncJobWorker(Path(hosted_db_path))

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            if hosted_store is not None and os.getenv("STRATUM_SINGLE_WORKER") == "1":
                hosted_store.mark_interrupted_syncs()
            yield
        finally:
            if sync_worker is not None:
                sync_worker.shutdown(wait=True)
            if store is not None:
                store.close()
            if hosted_store is not None:
                hosted_store.close()

    app = FastAPI(
        title="CodeAtlas API",
        version="1.1.0",
        description="HTTP/JSON interface over a CodeAtlas knowledge graph.",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=allow_origins or ["*"],
        allow_credentials=bool(allow_origins and "*" not in allow_origins),
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )

    if store is not None:
        root = Path(allowed_root or os.getenv("STRATUM_REPO_ROOT") or Path.cwd()).resolve()
        eval_report_path = Path(db_path).parent / "eval" / "report.json"
        app.include_router(
            build_router(
                store,
                api_key=api_key,
                allowed_root=root,
                eval_report_path=eval_report_path,
                writer_path=None if str(db_path) == ":memory:" else Path(db_path).resolve(),
            ),
            prefix="/api/v1",
        )
    if hosted_store is not None:
        from codeatlas.api.hosted_routes import build_hosted_router

        assert hosted_store is not None

        app.state.sync_worker = sync_worker
        app.include_router(
            build_hosted_router(hosted_store, worker=sync_worker),
            prefix="/api/hosted/v1",
            tags=["hosted"],
        )

    @app.middleware("http")
    async def _metrics_middleware(request: Request, call_next: Any) -> Response:
        import time

        start = time.monotonic()
        response: Response = await call_next(request)
        observability.record_request(
            _route_prefix(request.url.path),
            request.method,
            response.status_code,
            time.monotonic() - start,
        )
        return response

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": "1.1.0"}

    @app.get("/metrics", include_in_schema=False)
    def metrics(request: Request) -> Response:
        admin = os.environ.get("STRATUM_ADMIN_TOKEN")
        if hosted_store is not None and not admin:
            return Response(status_code=404)
        required = admin or api_key
        header = "X-Stratum-Admin" if admin else "X-API-Key"
        if required and not secrets.compare_digest(
            request.headers.get(header, "").encode(), required.encode()
        ):
            return Response(status_code=401)
        exposition = observability.metrics_exposition()
        if exposition is None:
            return Response(
                "metrics unavailable (install stratum-investigator[api])", status_code=503
            )
        body, content_type = exposition
        return Response(content=body, media_type=content_type)

    if static_dir is not None:
        dist = Path(static_dir).resolve()
        if not dist.is_dir():
            raise FileNotFoundError(
                f"Static directory {dist} does not exist. "
                "Run 'cd frontend && npm install && npm run build' first."
            )
        index_path = dist / "index.html"
        assets_dir = dist / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        # SPA fallback: serve a real file when one exists under dist, otherwise
        # return index.html so client-side routes (/hosted, deep links, the OAuth
        # redirect target) load instead of 404-ing. Registered after the API
        # routers, so it only catches unmatched paths.
        @app.get("/{full_path:path}", include_in_schema=False)
        async def _spa(full_path: str) -> FileResponse:
            if full_path:
                candidate = (dist / full_path).resolve()
                if candidate.is_file() and dist in candidate.parents:
                    return FileResponse(candidate)
            return FileResponse(index_path)

    return app
