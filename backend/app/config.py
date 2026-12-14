"""Runtime configuration. Every slot comes from the environment.

Real values live only in the deployment machine's .env file. Nothing secret
is hardcoded here. A source whose key or contact email is missing disables
itself and reports that state honestly through /api/v1/sources.
"""
from __future__ import annotations

import os
from dataclasses import dataclass


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return int(raw)


def _env_str(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


@dataclass(frozen=True)
class Settings:
    app_name: str = "PaperHub"
    app_env: str = "development"
    database_url: str = "sqlite:///./data/db/paperhub.db"

    # Contact email for Crossref / Unpaywall polite pools. Empty means the
    # Unpaywall source stays disabled. Never fill this with a fake address.
    contact_email: str = ""

    # API key slots. Empty means the source is not connected.
    openalex_api_key: str = ""
    semantic_scholar_api_key: str = ""

    download_concurrency: int = 2
    max_batch_size: int = 20
    # Cap on papers per POST /api/v1/downloads/batch call (WO-003).
    # MAX_BATCH_SIZE above is the legacy SPEC slot; this one governs.
    batch_max_items: int = 100
    max_pdf_size_mb: int = 50
    max_cache_size_mb: int = 5120
    cache_ttl_hours: int = 24
    # Directory holding downloaded PDFs, relative to the backend working
    # directory unless absolute. Deployment sets this via PDF_DIR.
    pdf_dir: str = "./data/pdf"
    # A failed task retries up to this many times with exponential backoff
    # of download_retry_base_seconds * 2**retry_count between attempts.
    download_max_retries: int = 3
    download_retry_base_seconds: int = 30
    # Built frontend directory (frontend/dist). Empty means auto-detect
    # <repo>/frontend/dist; when no build exists the backend serves the
    # API only. Deployment may point this at the copied dist directory.
    frontend_dist: str = ""

    enable_ai: bool = False
    enable_paperdl: bool = True
    enable_arxiv: bool = True
    enable_crossref: bool = True
    enable_unpaywall: bool = True
    enable_openalex: bool = False

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            app_name=_env_str("APP_NAME", "PaperHub"),
            app_env=_env_str("APP_ENV", "development"),
            database_url=_env_str("DATABASE_URL", "sqlite:///./data/db/paperhub.db"),
            contact_email=_env_str("CONTACT_EMAIL"),
            openalex_api_key=_env_str("OPENALEX_API_KEY"),
            semantic_scholar_api_key=_env_str("SEMANTIC_SCHOLAR_API_KEY"),
            download_concurrency=_env_int("DOWNLOAD_CONCURRENCY", 2),
            max_batch_size=_env_int("MAX_BATCH_SIZE", 20),
            batch_max_items=_env_int("BATCH_MAX_ITEMS", 100),
            max_pdf_size_mb=_env_int("MAX_PDF_SIZE_MB", 50),
            max_cache_size_mb=_env_int("MAX_CACHE_SIZE_MB", 5120),
            cache_ttl_hours=_env_int("CACHE_TTL_HOURS", 24),
            pdf_dir=_env_str("PDF_DIR", "./data/pdf"),
            download_max_retries=_env_int("DOWNLOAD_MAX_RETRIES", 3),
            download_retry_base_seconds=_env_int("DOWNLOAD_RETRY_BASE_SECONDS", 30),
            frontend_dist=_env_str("FRONTEND_DIST"),
            enable_ai=_env_bool("ENABLE_AI", False),
            enable_paperdl=_env_bool("ENABLE_PAPERDL", True),
            enable_arxiv=_env_bool("ENABLE_ARXIV", True),
            enable_crossref=_env_bool("ENABLE_CROSSREF", True),
            enable_unpaywall=_env_bool("ENABLE_UNPAYWALL", True),
            enable_openalex=_env_bool("ENABLE_OPENALEX", False),
        )
