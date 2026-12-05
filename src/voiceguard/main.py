from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select

from voiceguard import __version__
from voiceguard.api.routes import router
from voiceguard.config import get_settings
from voiceguard.core.exceptions import VoiceGuardError
from voiceguard.core.logging import configure_logging, get_logger
from voiceguard.db.base import Base
from voiceguard.db.session import get_engine, get_session_factory
from voiceguard.models import Conversation
from voiceguard.services.demo_loader import load_sample_dataset
from voiceguard.services.policy_service import seed_policies

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)

    engine = get_engine()
    Base.metadata.create_all(bind=engine)

    SessionLocal = get_session_factory()
    with SessionLocal() as db:
        seed_policies(db)
        if settings.auto_seed_demo:
            existing_count = int(db.scalar(select(func.count()).select_from(Conversation)) or 0)
            if existing_count == 0:
                logger.info("Auto-seeding initial demonstration conversations...")
                load_sample_dataset(db)

    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="VoiceGuard API",
        description="AI Voice Agent Safety & Invariant Verification Platform",
        version=__version__,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(VoiceGuardError)
    async def voiceguard_error_handler(request: Request, exc: VoiceGuardError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": exc.code, "message": exc.message}},
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "Invalid request payload",
                    "details": exc.errors(),
                }
            },
        )

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled API exception on %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content={"error": {"code": "INTERNAL_ERROR", "message": "An unexpected internal error occurred"}},
        )

    app.include_router(router)

    # Serve compiled React SPA when bundled (e.g. standalone Docker image)
    static_dir = Path(__file__).resolve().parents[2] / "static"
    if not static_dir.exists():
        static_dir = Path("static")
    index_file = static_dir / "index.html"
    if index_file.exists():
        assets_dir = static_dir / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa(full_path: str):
            if full_path.startswith(("api/", "health", "docs", "openapi.json", "redoc")):
                raise HTTPException(status_code=404, detail="Not found")
            candidate = static_dir / full_path
            if full_path and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(index_file)

    return app


app = create_app()
