"""Download service, queue state machine, retry, cache cleanup, API.

All network traffic is mocked through httpx.MockTransport plus a fake
DNS resolver. No test here touches the real network.
"""
import asyncio
import hashlib
import io
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from sqlalchemy import select

from app.adapters.registry import SourceRegistry
from app.config import Settings
from app.db.models import DownloadTask, Paper, PaperFile
from app.db.session import init_db, make_engine
from app.main import create_app
from app.services.cache import cleanup_cache
from app.services.dedup import normalize_title
from app.services.download import (
    DownloadService,
    InvalidPdfError,
    NoOpenAccessUrl,
    OversizeError,
    fetch_to_file,
)
from app.services.ssrf import SSRFError
from app.workers.download_worker import (
    claim_next_task,
    create_task,
    process_task,
    recover_stale_running,
    run_once,
)


def run(coro):
    return asyncio.run(coro)


async def public_resolver(hostname):
    return ["93.184.216.34"]


def pdf_bytes() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


@pytest.fixture()
def env(tmp_path):
    settings = Settings(
        database_url=f"sqlite:///{tmp_path}/test.db",
        pdf_dir=str(tmp_path / "pdf"),
        download_retry_base_seconds=0,
        download_max_retries=3,
    )
    engine = make_engine(settings.database_url)
    session_factory = init_db(engine)
    return settings, session_factory


def seed_paper(session_factory, **kwargs) -> int:
    kwargs.setdefault("title", "Attention Is All You Need")
    with session_factory() as session:
        paper = Paper(
            normalized_title=normalize_title(kwargs["title"]),
            **kwargs,
        )
        session.add(paper)
        session.commit()
        return paper.id


def make_service(settings, session_factory, handler) -> DownloadService:
    return DownloadService(
        settings,
        SourceRegistry(settings),
        session_factory,
        transport=httpx.MockTransport(handler),
        resolver=public_resolver,
    )


def ok_handler(calls=None):
    def handler(request):
        if calls is not None:
            calls.append(str(request.url))
        return httpx.Response(200, content=pdf_bytes())

    return handler


def test_download_happy_path_records_sha256_and_size(env):
    settings, session_factory = env
    paper_id = seed_paper(session_factory, arxiv_id="1706.03762")
    service = make_service(settings, session_factory, ok_handler())
    row, source_url = run(service.download_paper(paper_id))
    data = Path(row.path).read_bytes()
    assert source_url == "https://arxiv.org/pdf/1706.03762"
    assert row.size == len(data)
    assert row.sha256 == hashlib.sha256(data).hexdigest()
    with session_factory() as session:
        stored = session.scalar(select(PaperFile).where(PaperFile.id == row.id))
        assert stored is not None and stored.paper_id == paper_id


def test_download_cache_hit_skips_network(env):
    settings, session_factory = env
    paper_id = seed_paper(session_factory, arxiv_id="1706.03762")
    calls = []
    service = make_service(settings, session_factory, ok_handler(calls))
    first, _ = run(service.download_paper(paper_id))
    second, source_url = run(service.download_paper(paper_id))
    assert second.id == first.id
    assert source_url is None
    assert len(calls) == 1


def test_invalid_pdf_rejected_and_removed(env):
    settings, session_factory = env
    paper_id = seed_paper(session_factory, arxiv_id="1706.03762")
    service = make_service(
        settings,
        session_factory,
        lambda request: httpx.Response(200, content=b"this is not a pdf"),
    )
    with pytest.raises(InvalidPdfError):
        run(service.download_paper(paper_id))
    pdf_dir = Path(settings.pdf_dir)
    assert not list(pdf_dir.glob("*")) if pdf_dir.exists() else True
    with session_factory() as session:
        assert session.scalar(select(PaperFile)) is None


def test_oversize_download_aborted(env, tmp_path):
    settings, session_factory = env
    dest = tmp_path / "big.part"
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, content=b"x" * 4096)
    )
    with pytest.raises(OversizeError):
        run(
            fetch_to_file(
                "https://arxiv.org/pdf/1706.03762",
                dest,
                max_bytes=1024,
                transport=transport,
                resolver=public_resolver,
            )
        )
    assert not dest.exists()


def test_redirect_to_private_address_refused(env, tmp_path):
    def handler(request):
        return httpx.Response(
            302, headers={"location": "https://127.0.0.1/admin"}
        )

    with pytest.raises(SSRFError):
        run(
            fetch_to_file(
                "https://arxiv.org/pdf/1706.03762",
                tmp_path / "x.part",
                max_bytes=1024 * 1024,
                transport=httpx.MockTransport(handler),
                resolver=public_resolver,
            )
        )


def test_non_whitelisted_pdf_url_refused(env):
    settings, session_factory = env
    paper_id = seed_paper(
        session_factory,
        doi="10.1038/nature12373",
        pdf_url="https://publisher.example/paper.pdf",
    )
    service = make_service(settings, session_factory, ok_handler())
    with pytest.raises(NoOpenAccessUrl):
        run(service.download_paper(paper_id))


def test_queue_state_machine_and_dedup(env):
    settings, session_factory = env
    paper_id = seed_paper(session_factory, arxiv_id="1706.03762")
    task = create_task(session_factory, paper_id)
    assert task.status == "pending"
    again = create_task(session_factory, paper_id)
    assert again.id == task.id  # active task reused, not duplicated
    assert claim_next_task(session_factory) == task.id
    assert claim_next_task(session_factory) is None  # already claimed
    service = make_service(settings, session_factory, ok_handler())
    assert run(process_task(session_factory, service, settings, task.id)) == "done"
    with session_factory() as session:
        stored = session.get(DownloadTask, task.id)
        assert stored.status == "done"
        assert stored.file_id is not None
        assert stored.source_url == "https://arxiv.org/pdf/1706.03762"
        assert stored.error is None


def test_transient_failure_retries_then_succeeds(env):
    settings, session_factory = env
    paper_id = seed_paper(session_factory, arxiv_id="1706.03762")
    attempts = {"count": 0}

    def flaky(request):
        attempts["count"] += 1
        if attempts["count"] == 1:
            return httpx.Response(503, content=b"busy")
        return httpx.Response(200, content=pdf_bytes())

    service = make_service(settings, session_factory, flaky)
    task = create_task(session_factory, paper_id)
    assert claim_next_task(session_factory) == task.id
    assert run(process_task(session_factory, service, settings, task.id)) == "pending"
    with session_factory() as session:
        stored = session.get(DownloadTask, task.id)
        assert stored.retry_count == 1
        assert "503" in stored.error
    assert claim_next_task(session_factory) == task.id
    assert run(process_task(session_factory, service, settings, task.id)) == "done"


def test_permanent_failure_does_not_retry(env):
    settings, session_factory = env
    paper_id = seed_paper(session_factory, arxiv_id="1706.03762")
    service = make_service(
        settings,
        session_factory,
        lambda request: httpx.Response(200, content=b"not a pdf"),
    )
    task = create_task(session_factory, paper_id)
    claim_next_task(session_factory)
    assert run(process_task(session_factory, service, settings, task.id)) == "failed"
    with session_factory() as session:
        stored = session.get(DownloadTask, task.id)
        assert stored.status == "failed"
        assert stored.retry_count == 0
        assert "InvalidPdfError" in stored.error


def test_http_404_is_permanent_and_does_not_retry(env):
    settings, session_factory = env
    paper_id = seed_paper(session_factory, arxiv_id="2411.12502")
    service = make_service(
        settings,
        session_factory,
        lambda request: httpx.Response(404, content=b"not found"),
    )
    task = create_task(session_factory, paper_id)
    claim_next_task(session_factory)
    assert run(process_task(session_factory, service, settings, task.id)) == "failed"
    with session_factory() as session:
        stored = session.get(DownloadTask, task.id)
        assert stored.status == "failed"
        assert stored.retry_count == 0
        assert "NotFoundError" in stored.error
        assert "404" in stored.error


def test_retry_exhaustion_fails_task(env):
    settings, session_factory = env
    settings = Settings(
        database_url=settings.database_url,
        pdf_dir=settings.pdf_dir,
        download_retry_base_seconds=0,
        download_max_retries=2,
    )
    paper_id = seed_paper(session_factory, arxiv_id="1706.03762")
    service = make_service(
        settings,
        session_factory,
        lambda request: httpx.Response(500, content=b"err"),
    )
    task = create_task(session_factory, paper_id)
    for _ in range(3):
        assert claim_next_task(session_factory) == task.id
        result = run(process_task(session_factory, service, settings, task.id))
    assert result == "failed"
    with session_factory() as session:
        assert session.get(DownloadTask, task.id).retry_count == 2


def test_pending_task_survives_restart_and_stale_running_recovers(env):
    settings, session_factory = env
    paper_id = seed_paper(session_factory, arxiv_id="1706.03762")
    task = create_task(session_factory, paper_id)
    # Simulate a restart: brand-new engine and factory on the same file.
    factory2 = init_db(make_engine(settings.database_url))
    assert claim_next_task(factory2) == task.id
    # Simulate a crashed worker: running since long ago.
    with factory2() as session:
        stored = session.get(DownloadTask, task.id)
        stored.updated_at = datetime.now(timezone.utc) - timedelta(hours=2)
        session.commit()
    assert recover_stale_running(factory2) == 1
    assert claim_next_task(factory2) == task.id


def _seed_file(session_factory, pdf_dir: Path, paper_id, size, age_hours):
    pdf_dir.mkdir(parents=True, exist_ok=True)
    path = pdf_dir / f"paper-{paper_id}-{age_hours}.pdf"
    path.write_bytes(b"x" * size)
    with session_factory() as session:
        row = PaperFile(
            paper_id=paper_id,
            path=str(path),
            sha256="0" * 64,
            size=size,
            created_at=datetime.now(timezone.utc) - timedelta(hours=age_hours),
        )
        session.add(row)
        session.commit()
        return row.id, path


def test_cache_cleanup_ttl_and_capacity(env):
    settings, session_factory = env
    pdf_dir = Path(settings.pdf_dir)
    p1 = seed_paper(session_factory, title="Old Paper", arxiv_id="1111.11111")
    p2 = seed_paper(session_factory, title="Mid Paper", arxiv_id="2222.22222")
    p3 = seed_paper(session_factory, title="New Paper", arxiv_id="3333.33333")
    old_id, old_path = _seed_file(session_factory, pdf_dir, p1, 100, age_hours=48)
    mid_id, mid_path = _seed_file(session_factory, pdf_dir, p2, 100, age_hours=2)
    new_id, new_path = _seed_file(session_factory, pdf_dir, p3, 100, age_hours=1)
    # A done task pointing at the expired file must lose its file_id.
    with session_factory() as session:
        task = DownloadTask(paper_id=p1, status="done", file_id=old_id)
        session.add(task)
        session.commit()
        task_id = task.id
    # Orphan temp files: old one goes, fresh one stays.
    stale_part = pdf_dir / "paper-9.part"
    stale_part.write_bytes(b"partial")
    old_time = time.time() - 48 * 3600
    os.utime(stale_part, (old_time, old_time))
    fresh_part = pdf_dir / "paper-10.part"
    fresh_part.write_bytes(b"partial")

    result = cleanup_cache(
        session_factory, pdf_dir, ttl_hours=24, max_cache_bytes=150
    )
    assert result["expired"] == 1
    assert result["evicted"] == 1  # mid evicted, newest kept under 150 bytes
    assert result["orphan_parts"] == 1
    assert not old_path.exists() and not mid_path.exists()
    assert new_path.exists() and fresh_part.exists() and not stale_part.exists()
    with session_factory() as session:
        assert session.get(PaperFile, old_id) is None
        assert session.get(PaperFile, mid_id) is None
        assert session.get(PaperFile, new_id) is not None
        assert session.get(DownloadTask, task_id).file_id is None


def test_download_api_flow(env):
    settings, session_factory = env
    app = create_app(settings)
    paper_id = seed_paper(session_factory, arxiv_id="1706.03762")
    # Swap in a mock-transport service; the API only enqueues.
    app.state.download_service = make_service(
        settings, session_factory, ok_handler()
    )
    client = TestClient(app)

    response = client.post("/api/v1/downloads", json={"paper_id": paper_id})
    assert response.status_code == 202
    task = response.json()
    assert task["status"] == "pending"

    assert run(run_once(session_factory, app.state.download_service, settings)) == 1

    response = client.get(f"/api/v1/tasks/{task['id']}")
    assert response.status_code == 200
    done = response.json()
    assert done["status"] == "done"
    assert done["file_id"] is not None

    response = client.get(f"/api/v1/files/{done['file_id']}")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.content == pdf_bytes() or response.content.startswith(b"%PDF")

    assert client.get("/api/v1/files/999999").status_code == 404
    assert client.get("/api/v1/tasks/999999").status_code == 404
    assert (
        client.post("/api/v1/downloads", json={"paper_id": 999999}).status_code
        == 404
    )
    assert client.post("/api/v1/downloads", json={}).status_code == 422

    # Ignoring a failed task is idempotent; non-failed tasks are rejected.
    with session_factory() as session:
        failed = DownloadTask(paper_id=paper_id, status="failed", error="HTTP 404")
        pending = DownloadTask(paper_id=paper_id, status="pending")
        session.add_all([failed, pending])
        session.commit()
        failed_id, pending_id = failed.id, pending.id
    ignored = client.post(f"/api/v1/tasks/{failed_id}/ignore")
    assert ignored.status_code == 200
    assert ignored.json()["status"] == "ignored"
    assert client.post(f"/api/v1/tasks/{failed_id}/ignore").json()["status"] == "ignored"
    assert client.post(f"/api/v1/tasks/{pending_id}/ignore").status_code == 409
    assert client.post("/api/v1/tasks/999999/ignore").status_code == 404

    sources = client.get("/api/v1/sources").json()["sources"]
    by_name = {row["name"]: row for row in sources}
    assert by_name["paperdl"]["enabled"] is False


def test_init_db_migrates_wo001_database(tmp_path):
    # A WO-001-era database lacks the WO-002 task columns; init_db adds
    # them without dropping existing rows.
    import sqlite3

    from sqlalchemy import inspect

    db_path = tmp_path / "old.db"
    connection = sqlite3.connect(db_path)
    connection.execute(
        "CREATE TABLE download_tasks (id INTEGER PRIMARY KEY, "
        "paper_id INTEGER, status VARCHAR(32), retry_count INTEGER, "
        "error TEXT, created_at DATETIME, updated_at DATETIME)"
    )
    connection.execute(
        "INSERT INTO download_tasks VALUES (1, 1, 'pending', 0, NULL, "
        "'2026-12-14 00:00:00', '2026-12-14 00:00:00')"
    )
    connection.commit()
    connection.close()

    engine = make_engine(f"sqlite:///{db_path}")
    init_db(engine)
    columns = {c["name"] for c in inspect(engine).get_columns("download_tasks")}
    assert {"source_url", "file_id", "next_attempt_at"} <= columns
    with engine.connect() as conn:
        rows = conn.exec_driver_sql("SELECT id, status FROM download_tasks").all()
    assert rows == [(1, "pending")]
