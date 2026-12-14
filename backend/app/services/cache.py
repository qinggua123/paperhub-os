"""PDF cache cleanup: TTL expiry first, then oldest-first eviction."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select, update

from app.db.models import DownloadTask, PaperFile


def _aware(value: datetime) -> datetime:
    # SQLite returns naive datetimes; stored values are UTC.
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def cleanup_cache(
    session_factory,
    pdf_dir: Path,
    ttl_hours: int,
    max_cache_bytes: int,
    now: datetime | None = None,
) -> dict:
    """Delete expired files, then evict oldest until under the size cap.

    Returns counts: expired, evicted, orphan_parts, bytes_freed.
    """
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=ttl_hours)
    result = {"expired": 0, "evicted": 0, "orphan_parts": 0, "bytes_freed": 0}

    with session_factory() as session:
        rows = list(
            session.scalars(select(PaperFile).order_by(PaperFile.created_at.asc()))
        )
        survivors: list[PaperFile] = []
        for row in rows:
            if _aware(row.created_at) < cutoff:
                _delete_row(session, row, result)
                result["expired"] += 1
            else:
                survivors.append(row)
        total = sum(row.size for row in survivors)
        for row in survivors:
            if total <= max_cache_bytes:
                break
            total -= row.size
            _delete_row(session, row, result)
            result["evicted"] += 1
        session.commit()

    if pdf_dir.is_dir():
        for part in pdf_dir.glob("*.part"):
            modified = datetime.fromtimestamp(part.stat().st_mtime, timezone.utc)
            if modified < cutoff:
                result["bytes_freed"] += part.stat().st_size
                part.unlink(missing_ok=True)
                result["orphan_parts"] += 1
    return result


def _delete_row(session, row: PaperFile, result: dict) -> None:
    Path(row.path).unlink(missing_ok=True)
    result["bytes_freed"] += row.size
    session.execute(
        update(DownloadTask)
        .where(DownloadTask.file_id == row.id)
        .values(file_id=None)
    )
    session.delete(row)
