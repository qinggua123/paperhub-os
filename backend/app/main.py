"""PaperHub backend entry point."""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.adapters.registry import SourceRegistry
from app.api.routes import router
from app.config import Settings
from app.db.session import init_db, make_engine
from app.services.download import DownloadService
from app.services.search import SearchService


def _frontend_dist(settings: Settings) -> Path | None:
    """Built frontend directory, or None when no build exists.

    FRONTEND_DIST wins when set; otherwise <repo>/frontend/dist next to
    the backend package. No index.html means API-only mode.
    """
    if settings.frontend_dist:
        dist = Path(settings.frontend_dist)
    else:
        dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    return dist if (dist / "index.html").is_file() else None


def _mount_frontend(app: FastAPI, dist: Path) -> None:
    assets = dist / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")
    index = dist / "index.html"

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa_fallback(full_path: str):
        # API and health paths keep their own 404s; only frontend
        # routes fall back to index.html.
        if full_path == "health" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="not found")
        candidate = (dist / full_path).resolve()
        if full_path and candidate.is_file() and dist.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(index)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    app = FastAPI(title=settings.app_name, version="0.1.0")
    engine = make_engine(settings.database_url)
    session_factory = init_db(engine)
    registry = SourceRegistry(settings)
    app.state.settings = settings
    app.state.registry = registry
    app.state.session_factory = session_factory
    app.state.search_service = SearchService(registry, session_factory)
    app.state.download_service = DownloadService(settings, registry, session_factory)

    @app.get("/health")
    async def health():
        return {
            "status": "ok",
            "app": settings.app_name,
            "env": settings.app_env,
            "version": "0.1.0",
        }

    app.include_router(router)
    dist = _frontend_dist(settings)
    if dist is not None:
        _mount_frontend(app, dist)
    return app


app = create_app()
