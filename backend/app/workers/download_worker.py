"""SQLite-backed download queue and worker.

Tasks persist in download_tasks, so pending work survives a restart.
Claiming is a single conditional UPDATE, which keeps two workers from
taking the same task. Transient failures retry with exponential
backoff (base * 2**(retry_count-1) seconds); permanent failures
(no open URL, SSRF refusal, oversize, invalid PDF) fail at once.

Run: python -m app.workers.download_worker [--once]
"""
from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update

from app.adapters.registry import SourceRegistry
from app.config import Settings
from app.db.models import DownloadTask, Paper, PaperFile
from app.db.session import init_db, make_engine
from app.services.cache import cleanup_cache
from app.services.download import DownloadError, DownloadService
from app.services.ssrf import SSRFError

_STALE_RUNNING_SECONDS = 1800
_POLL_SECONDS = 2.0
_CLEANUP_INTERVAL_SECONDS = 3600.0


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def create_task(session_factory, paper_id: int) -> DownloadTask:
    """Enqueue a download, reusing an active or completed task."""
    with session_factory() as session:
        existing = session.scalar(
            select(DownloadTask)
            .where(
                DownloadTask.paper_id == paper_id,
                DownloadTask.status.in_(("pending", "running", "done")),
            )
            .order_by(DownloadTask.id.desc())
        )
        if existing is not None:
            return existing
        task = DownloadTask(paper_id=paper_id, status="pending")
        session.add(task)
        session.commit()
        session.refresh(task)
        return task


def create_batch_tasks(session_factory, paper_ids: list[int]) -> list[dict]:
    """Enqueue downloads for many papers, reporting each outcome.

    Per paper, in input order: not_found, skipped_existing_file (a
    validated PDF is already cached), skipped_active_task (pending or
    running), or created. A done task whose file was cleaned from the
    cache does not block a fresh task. Papers without an open-access
    URL still get a task; the worker fails it permanently with the
    reason recorded, same as the single-download endpoint.
    """
    results = []
    with session_factory() as session:
        known = set(
            session.scalars(select(Paper.id).where(Paper.id.in_(paper_ids)))
        )
        with_file = set(
            session.scalars(
                select(PaperFile.paper_id).where(
                    PaperFile.paper_id.in_(paper_ids)
                )
            )
        )
        active: dict[int, int] = {}
        for task in session.scalars(
            select(DownloadTask)
            .where(
                DownloadTask.paper_id.in_(paper_ids),
                DownloadTask.status.in_(("pending", "running")),
            )
            .order_by(DownloadTask.id.asc())
        ):
            active[task.paper_id] = task.id
        created: list[tuple[dict, DownloadTask]] = []
        for paper_id in paper_ids:
            if paper_id not in known:
                results.append(
                    {"paper_id": paper_id, "outcome": "not_found", "task_id": None}
                )
            elif paper_id in with_file:
                results.append(
                    {
                        "paper_id": paper_id,
                        "outcome": "skipped_existing_file",
                        "task_id": None,
                    }
                )
            elif paper_id in active:
                results.append(
                    {
                        "paper_id": paper_id,
                        "outcome": "skipped_active_task",
                        "task_id": active[paper_id],
                    }
                )
            else:
                task = DownloadTask(paper_id=paper_id, status="pending")
                session.add(task)
                entry = {
                    "paper_id": paper_id,
                    "outcome": "created",
                    "task_id": None,
                }
                results.append(entry)
                created.append((entry, task))
                # A repeated id later in the same batch is now active.
                active[paper_id] = -1
        session.commit()
        for entry, task in created:
            entry["task_id"] = task.id
        for entry in results:
            if entry["outcome"] == "skipped_active_task" and entry["task_id"] == -1:
                entry["task_id"] = next(
                    t.id for e, t in created if e["paper_id"] == entry["paper_id"]
                )
    return results


def claim_next_task(session_factory, now: datetime | None = None) -> int | None:
    """Atomically move the oldest due pending task to running."""
    now = now or _now()
    with session_factory() as session:
        candidates = session.scalars(
            select(DownloadTask)
            .where(DownloadTask.status == "pending")
            .order_by(DownloadTask.id.asc())
        ).all()
        for task in candidates:
            due = _aware(task.next_attempt_at)
            if due is not None and due > now:
                continue
            claimed = session.execute(
                update(DownloadTask)
                .where(
                    DownloadTask.id == task.id,
                    DownloadTask.status == "pending",
                )
                .values(status="running", updated_at=now)
            )
            session.commit()
            if claimed.rowcount == 1:
                return task.id
        return None


def recover_stale_running(session_factory, now: datetime | None = None) -> int:
    """Return long-running tasks (presumed crashed) to pending."""
    now = now or _now()
    cutoff = now - timedelta(seconds=_STALE_RUNNING_SECONDS)
    recovered = 0
    with session_factory() as session:
        for task in session.scalars(
            select(DownloadTask).where(DownloadTask.status == "running")
        ):
            if _aware(task.updated_at) < cutoff:
                task.status = "pending"
                task.next_attempt_at = now
                recovered += 1
        session.commit()
    return recovered


async def process_task(
    session_factory,
    service: DownloadService,
    settings: Settings,
    task_id: int,
) -> str:
    """Run one claimed task. Returns its final status for this attempt."""
    with session_factory() as session:
        task = session.get(DownloadTask, task_id)
        if task is None:
            return "missing"
        paper_id = task.paper_id
    try:
        paper_file, source_url = await service.download_paper(paper_id)
    except (DownloadError, SSRFError) as exc:
        permanent = isinstance(exc, SSRFError) or getattr(exc, "permanent", False)
        return _record_failure(session_factory, settings, task_id, exc, permanent)
    except Exception as exc:  # network errors and the unexpected: retryable
        return _record_failure(session_factory, settings, task_id, exc, False)
    with session_factory() as session:
        task = session.get(DownloadTask, task_id)
        task.status = "done"
        task.file_id = paper_file.id
        task.source_url = source_url or task.source_url
        task.error = None
        task.next_attempt_at = None
        session.commit()
    return "done"


def _record_failure(session_factory, settings, task_id, exc, permanent) -> str:
    with session_factory() as session:
        task = session.get(DownloadTask, task_id)
        task.error = f"{type(exc).__name__}: {exc}"
        if permanent or task.retry_count >= settings.download_max_retries:
            task.status = "failed"
            task.next_attempt_at = None
            session.commit()
            return "failed"
        task.retry_count += 1
        delay = settings.download_retry_base_seconds * (2 ** (task.retry_count - 1))
        task.status = "pending"
        task.next_attempt_at = _now() + timedelta(seconds=delay)
        session.commit()
        return "pending"


async def run_once(
    session_factory, service: DownloadService, settings: Settings
) -> int:
    """Claim and process up to download_concurrency tasks. Returns count."""
    recover_stale_running(session_factory)
    task_ids = []
    for _ in range(max(1, settings.download_concurrency)):
        task_id = claim_next_task(session_factory)
        if task_id is None:
            break
        task_ids.append(task_id)
    if not task_ids:
        return 0
    await asyncio.gather(
        *(process_task(session_factory, service, settings, tid) for tid in task_ids)
    )
    return len(task_ids)


def run_cleanup(session_factory, service: DownloadService, settings: Settings) -> dict:
    return cleanup_cache(
        session_factory,
        service.pdf_dir,
        ttl_hours=settings.cache_ttl_hours,
        max_cache_bytes=settings.max_cache_size_mb * 1024 * 1024,
    )


async def run_forever(
    session_factory, service: DownloadService, settings: Settings
) -> None:
    last_cleanup = 0.0
    loop = asyncio.get_running_loop()
    while True:
        processed = await run_once(session_factory, service, settings)
        if loop.time() - last_cleanup >= _CLEANUP_INTERVAL_SECONDS:
            run_cleanup(session_factory, service, settings)
            last_cleanup = loop.time()
        if processed == 0:
            await asyncio.sleep(_POLL_SECONDS)


def main() -> int:
    parser = argparse.ArgumentParser(description="PaperHub download worker")
    parser.add_argument(
        "--once",
        action="store_true",
        help="process currently due tasks once, clean the cache, then exit",
    )
    args = parser.parse_args()
    settings = Settings.from_env()
    engine = make_engine(settings.database_url)
    session_factory = init_db(engine)
    registry = SourceRegistry(settings)
    service = DownloadService(settings, registry, session_factory)
    if args.once:
        processed = asyncio.run(run_once(session_factory, service, settings))
        cleaned = run_cleanup(session_factory, service, settings)
        print(f"processed={processed} cleanup={cleaned}")
        return 0
    asyncio.run(run_forever(session_factory, service, settings))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
