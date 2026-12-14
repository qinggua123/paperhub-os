"""Manual live verification of batch download and export (WO-003).

Not part of the default test set. Run from backend/:
    python scripts/live_batch_export_check.py

Uses a throwaway database and PDF directory unless DATABASE_URL and
PDF_DIR are set. Searches real sources, stores the batch, filters the
library, batch-creates download tasks for up to three arXiv papers,
runs the worker until they settle, then exports BibTeX and CSV and
checks the entry counts against the library listing.
"""
from __future__ import annotations

import asyncio
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient

from app.adapters.registry import SourceRegistry
from app.config import Settings
from app.db.models import DownloadTask
from app.db.session import init_db, make_engine
from app.main import create_app
from app.services.download import DownloadService
from app.services.search import SearchService
from app.workers.download_worker import run_once

QUERY = "attention transformer"
MAX_DOWNLOADS = 3


async def main() -> int:
    settings = Settings.from_env()
    if "DATABASE_URL" not in os.environ or "PDF_DIR" not in os.environ:
        tmp = Path(tempfile.mkdtemp(prefix="paperhub-live-batch-"))
        settings = Settings(
            database_url=f"sqlite:///{tmp}/live.db",
            pdf_dir=str(tmp / "pdf"),
            contact_email=settings.contact_email,
        )
        print(f"using throwaway state under {tmp}")
    engine = make_engine(settings.database_url)
    session_factory = init_db(engine)
    registry = SourceRegistry(settings)

    search = SearchService(registry, session_factory)
    print(f"\n== live search: {QUERY!r} ==")
    records, report = await search.search(QUERY, limit=20)
    print("sources:", report)
    print(f"stored {len(records)} papers")
    for record in records[:5]:
        print(f"- [{record.id}] {record.title} | {record.year} | {record.sources}")
    if not records:
        print("FAIL: live search stored nothing")
        return 1

    app = create_app(settings)
    client = TestClient(app)

    print("\n== filter: source=arxiv, has_pdf=false ==")
    listing = client.get(
        "/api/v1/papers",
        params={"source": "arxiv", "has_pdf": False, "limit": 100},
    ).json()
    print(f"total={listing['total']}")
    batch_ids = [p["id"] for p in listing["papers"][:MAX_DOWNLOADS]]
    if not batch_ids:
        print("no arXiv papers without PDF; batch step skipped")
    else:
        print(f"\n== batch create tasks for papers {batch_ids} ==")
        response = client.post(
            "/api/v1/downloads/batch", json={"paper_ids": batch_ids}
        )
        print(f"status={response.status_code} body={response.json()}")
        if response.status_code != 202:
            print("FAIL: batch create rejected")
            return 1

        service = DownloadService(settings, registry, session_factory)
        print("\n== worker until tasks settle ==")
        for _ in range(10):
            processed = await run_once(session_factory, service, settings)
            if processed == 0:
                break
            print(f"worker processed={processed}")
        with session_factory() as session:
            for task in session.query(DownloadTask).order_by(DownloadTask.id):
                print(
                    f"task {task.id} paper={task.paper_id} "
                    f"status={task.status} file_id={task.file_id} "
                    f"error={task.error}"
                )

    print("\n== export ==")
    total = client.get("/api/v1/papers", params={"limit": 1}).json()["total"]
    bib = client.get("/api/v1/export", params={"format": "bibtex"})
    bib_text = bib.content.decode("utf-8")
    bib_entries = bib_text.count("\n@") + (1 if bib_text.startswith("@") else 0)
    print(
        f"bibtex: status={bib.status_code} bytes={len(bib.content)} "
        f"entries={bib_entries} library_total={total}"
    )
    print(bib_text.split("\n\n")[0])
    csv_response = client.get("/api/v1/export", params={"format": "csv"})
    csv_lines = csv_response.content.decode("utf-8").splitlines()
    print(
        f"csv: status={csv_response.status_code} "
        f"bytes={len(csv_response.content)} rows={len(csv_lines) - 1} "
        f"library_total={total}"
    )
    print(csv_lines[0])
    if bib_entries != total or len(csv_lines) - 1 != total:
        print("FAIL: export counts do not match the library total")
        return 1
    print("\nlive batch/export check OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
