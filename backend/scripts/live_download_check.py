"""Manual live verification of the download engine against real arXiv.

Not part of the default test set. Run from backend/:
    python scripts/live_download_check.py

Uses a throwaway database and PDF directory unless DATABASE_URL and
PDF_DIR are set in the environment. Resolves a real arXiv paper,
enqueues a download task, runs the worker once, and verifies the PDF
on disk, its sha256 in the database, and the task state.
"""
from __future__ import annotations

import asyncio
import hashlib
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.adapters.registry import SourceRegistry
from app.config import Settings
from app.db.models import DownloadTask, PaperFile
from app.db.session import init_db, make_engine
from app.services.download import DownloadService, validate_pdf
from app.services.search import SearchService
from app.workers.download_worker import create_task, run_cleanup, run_once

ARXIV_ID = "1706.03762"


async def main() -> int:
    settings = Settings.from_env()
    if "DATABASE_URL" not in os.environ or "PDF_DIR" not in os.environ:
        tmp = Path(tempfile.mkdtemp(prefix="paperhub-live-"))
        settings = Settings(
            database_url=f"sqlite:///{tmp}/live.db",
            pdf_dir=str(tmp / "pdf"),
            contact_email=settings.contact_email,
        )
        print(f"using throwaway state under {tmp}")
    engine = make_engine(settings.database_url)
    session_factory = init_db(engine)
    registry = SourceRegistry(settings)
    print("== sources ==")
    for status in registry.statuses():
        print(f"{status.name}: enabled={status.enabled} {status.status} ({status.detail})")

    search = SearchService(registry, session_factory)
    print(f"\n== live resolve arXiv id {ARXIV_ID} ==")
    record = await search.resolve(ARXIV_ID)
    if record is None or record.id is None:
        print("FAIL: arXiv id did not resolve")
        return 1
    print(f"- {record.title} | {record.year} | pdf={record.pdf_url} | paper_id={record.id}")

    task = create_task(session_factory, record.id)
    print(f"\n== download task {task.id} for paper {record.id} ==")
    service = DownloadService(settings, registry, session_factory)
    processed = await run_once(session_factory, service, settings)
    print(f"worker processed={processed}")
    with session_factory() as session:
        stored = session.get(DownloadTask, task.id)
        print(
            f"task status={stored.status} retry_count={stored.retry_count} "
            f"source_url={stored.source_url} error={stored.error}"
        )
        if stored.status != "done" or stored.file_id is None:
            print("FAIL: download task did not finish")
            return 1
        row = session.get(PaperFile, stored.file_id)
        path = Path(row.path)
        data = path.read_bytes()
        pages = validate_pdf(path)
        digest = hashlib.sha256(data).hexdigest()
        print(
            f"file={path} size={row.size} bytes pages={pages} "
            f"sha256={row.sha256}"
        )
        if digest != row.sha256 or row.size != len(data):
            print("FAIL: sha256/size in database do not match the file")
            return 1
    print("cleanup:", run_cleanup(session_factory, service, settings))
    print("\nlive download check OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
