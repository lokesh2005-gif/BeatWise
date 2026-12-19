"""FastAPI application factory for BeatWise."""

from __future__ import annotations

import logging
import sqlite3
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from src.api.db import get_as_of_date, get_db_path, open_connection, run_migrations
from src.api.deps import ApiError, get_conn
from src.api.routers import bdms, manager, outlets, visits

logger = logging.getLogger("beatwise.api")
if not logger.handlers:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


def create_app(db_path: str | Path | None = None) -> FastAPI:
    """Create and configure the BeatWise FastAPI application."""
    resolved_db = get_db_path(db_path)
    if db_path is None and not resolved_db.exists():
        raw_dir = Path(__file__).resolve().parents[2] / "data" / "raw"
        if (raw_dir / "outlets.csv").exists():
            from scripts.build_db import build_all

            logger.info("Database %s not found; building from data/raw/...", resolved_db)
            build_all(raw_dir=raw_dir, processed_dir=resolved_db.parent)

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        conn = open_connection(application.state.db_path)
        try:
            run_migrations(conn)
        finally:
            conn.close()
        yield

    application = FastAPI(
        title="BeatWise API",
        version="0.3.0",
        description="Field companion API for Tamil Nadu Apple iPhone distribution BDMs.",
        lifespan=lifespan,
    )
    application.state.db_path = resolved_db

    # Ensure migrations run even if TestClient or ASGI caller skips lifespan in edge cases
    if resolved_db.exists():
        conn = open_connection(resolved_db)
        try:
            run_migrations(conn)
        finally:
            conn.close()

    # CORS for localhost development
    application.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost",
            "http://localhost:8000",
            "http://localhost:3000",
            "http://127.0.0.1:8000",
            "http://127.0.0.1:3000",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.middleware("http")
    async def log_requests(request: Request, call_next):
        start = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        logger.info(
            "%s %s -> %s (%.1f ms)",
            request.method,
            request.url.path,
            response.status_code,
            elapsed_ms,
        )
        return response

    @application.exception_handler(ApiError)
    async def api_error_handler(_request: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": exc.code, "message": exc.message}},
        )

    @application.exception_handler(RequestValidationError)
    async def validation_error_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"error": {"code": "validation_error", "message": str(exc.errors())}},
        )

    @application.exception_handler(HTTPException)
    async def http_error_handler(_request: Request, exc: HTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": f"http_{exc.status_code}", "message": str(exc.detail)}},
        )

    @application.get("/api/health", tags=["system"])
    def health(conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
        outlets_cnt = conn.execute("SELECT COUNT(*) FROM outlets").fetchone()[0]
        bdms_cnt = conn.execute("SELECT COUNT(*) FROM bdms").fetchone()[0]
        app_visits_cnt = conn.execute("SELECT COUNT(*) FROM app_visits").fetchone()[0]
        return {
            "status": "ok",
            "db": str(application.state.db_path),
            "as_of": get_as_of_date(),
            "counts": {
                "outlets": outlets_cnt,
                "bdms": bdms_cnt,
                "app_visits": app_visits_cnt,
            },
        }

    application.include_router(bdms.router)
    application.include_router(outlets.router)
    application.include_router(visits.router)
    application.include_router(manager.router)

    static_dir = Path(__file__).resolve().parents[2] / "static"
    if static_dir.exists():
        application.mount("/", StaticFiles(directory=str(static_dir), html=True), name="static")

    return application


app = create_app()
