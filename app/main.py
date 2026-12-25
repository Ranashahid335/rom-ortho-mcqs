"""Main FastAPI entrypoint for ROM – RANA'S Ortho MCQs."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.config import get_settings
from app.database import Base, check_db_health, get_session_factory, init_engine
from app.routers import admin, analytics, auth, categories, exams, mcqs, pdf_upload
from app.seed import seed_database
from app.services.pdf_extractor import is_ocr_available

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("rom.main")

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"
TEMPLATES_DIR = BASE_DIR / "templates"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    logger.info("Starting %s (env=%s)", settings.app_name, settings.environment)

    # Attempt PostgreSQL/Supabase schema creation & idempotent seed on startup
    engine = init_engine()
    if engine is not None:
        health = check_db_health()
        if health["connected"]:
            try:
                if settings.auto_create_tables:
                    Base.metadata.create_all(bind=engine)
                    logger.info("PostgreSQL tables verified/created.")
                if settings.auto_seed_data:
                    sf = get_session_factory()
                    with sf() as db:
                        seed_database(db, seed_mcqs=True)
            except Exception as exc:
                logger.error("Startup schema/seed step failed: %s", exc)
        else:
            logger.warning("PostgreSQL not yet reachable at startup: %s", health["error"])
    else:
        logger.warning("DATABASE_URL not configured cleanly — check /api/health for details.")

    yield
    logger.info("Shutting down %s", settings.app_name)


def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(
        title=settings.app_name,
        description="Full-stack Orthopaedic MCQ Bank, Practice & Mock Exam Platform backed by PostgreSQL/Supabase.",
        version="1.0.0",
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Mount static assets
    application.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    # API routers
    application.include_router(auth.router)
    application.include_router(categories.router)
    application.include_router(mcqs.router)
    application.include_router(exams.router)
    application.include_router(pdf_upload.router)
    application.include_router(analytics.router)
    application.include_router(admin.router)

    templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

    @application.get("/api/health", tags=["system"])
    def health_check() -> JSONResponse:
        db_status = check_db_health()
        payload = {
            "status": "ok" if db_status["connected"] else "degraded",
            "app": settings.app_name,
            "database": db_status,
            "ocr_available": is_ocr_available(),
        }
        return JSONResponse(content=payload, status_code=200)

    # PWA root-scope endpoints (required for Android APK / TWA packaging)
    @application.get("/manifest.json", include_in_schema=False)
    def manifest_json() -> FileResponse:
        return FileResponse(
            STATIC_DIR / "manifest.json",
            media_type="application/manifest+json",
            headers={"Cache-Control": "public, max-age=3600"},
        )

        @application.get("/.well-known/assetlinks.json", include_in_schema=False)
    def assetlinks_json() -> FileResponse:
        return FileResponse(
            STATIC_DIR / ".well-known" / "assetlinks.json",
            media_type="application/json",
        )

    def service_worker() -> FileResponse:
        return FileResponse(
            STATIC_DIR / "sw.js",
            media_type="application/javascript",
            headers={
                "Service-Worker-Allowed": "/",
                "Cache-Control": "no-cache",
            },
        )

    @application.get("/.well-known/assetlinks.json", include_in_schema=False)
    def digital_asset_links() -> JSONResponse:
        """Android Trusted Web Activity (TWA) verification file driven by env vars."""
        fingerprints = [
            fp.strip()
            for fp in (settings.android_sha256_fingerprints or "").split(",")
            if fp.strip()
        ]
        if not fingerprints:
            return JSONResponse(content=[], status_code=200)
        return JSONResponse(
            content=[
                {
                    "relation": ["delegate_permission/common.handle_all_urls"],
                    "target": {
                        "namespace": "android_app",
                        "package_name": settings.android_package_name,
                        "sha256_cert_fingerprints": fingerprints,
                    },
                }
            ]
        )

    # Graceful handler if a route tries to access DB before DATABASE_URL is configured
    @application.exception_handler(RuntimeError)
    async def runtime_error_handler(_request: Request, exc: RuntimeError):
        msg = str(exc)
        if "DATABASE_URL" in msg or "SQLite" in msg or "PostgreSQL" in msg:
            return JSONResponse(status_code=503, content={"detail": msg})
        raise exc

    # SPA routes
    spa_routes = [
        "/",
        "/login",
        "/practice",
        "/exam",
        "/bank",
        "/upload",
        "/analytics",
        "/admin",
    ]

    def _render_spa(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(
            request=request,
            name="index.html",
            context={
                "app_name": settings.app_name,
                "app_short_name": settings.app_short_name,
            },
        )

    for route_path in spa_routes:
        application.add_api_route(
            route_path,
            _render_spa,
            methods=["GET"],
            response_class=HTMLResponse,
            include_in_schema=False,
        )

    return application


app = create_app()
