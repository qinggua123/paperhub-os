"""HTTP API: search, DOI resolve, source status, downloads, tasks, files."""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from app.db.models import DownloadTask, Paper, PaperFile
from app.services.export import render_bibtex, render_csv
from app.services.papers import (
    PaperFilter,
    filtered_paper_ids,
    filtered_papers,
    list_papers,
    paper_detail,
)
from app.workers.download_worker import create_batch_tasks, create_task

router = APIRouter(prefix="/api/v1")


@router.get("/search")
async def search(
    request: Request,
    q: str = Query(..., min_length=1),
    limit: int = Query(20, ge=1, le=100),
    source: str | None = Query(None),
):
    service = request.app.state.search_service
    records, report = await service.search(q, limit=limit, source=source)
    return {
        "query": q,
        "count": len(records),
        "results": [r.to_dict() for r in records],
        "sources": report,
    }


@router.get("/resolve")
async def resolve(request: Request, doi: str = Query(..., min_length=3)):
    service = request.app.state.search_service
    record = await service.resolve(doi)
    if record is None:
        raise HTTPException(status_code=404, detail=f"no paper found for {doi}")
    return record.to_dict()


@router.get("/sources")
async def sources(request: Request):
    registry = request.app.state.registry
    return {"sources": [s.to_dict() for s in registry.statuses()]}


def _paper_filter(
    year_from: int | None,
    year_to: int | None,
    source: str | None,
    has_pdf: bool | None,
    q: str | None,
) -> PaperFilter:
    if year_from is not None and year_to is not None and year_from > year_to:
        raise HTTPException(
            status_code=422, detail="year_from must not exceed year_to"
        )
    return PaperFilter(
        year_from=year_from,
        year_to=year_to,
        source=source,
        has_pdf=has_pdf,
        q=q,
    )


@router.get("/papers")
async def papers(
    request: Request,
    year_from: int | None = Query(None),
    year_to: int | None = Query(None),
    source: str | None = Query(None),
    has_pdf: bool | None = Query(None),
    q: str | None = Query(None),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    flt = _paper_filter(year_from, year_to, source, has_pdf, q)
    total, rows = list_papers(
        request.app.state.session_factory, flt, limit=limit, offset=offset
    )
    return {"total": total, "limit": limit, "offset": offset, "papers": rows}


@router.get("/papers/{paper_id}")
async def paper(request: Request, paper_id: int):
    detail = paper_detail(request.app.state.session_factory, paper_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"paper {paper_id} not found")
    return detail


@router.get("/export")
async def export(
    request: Request,
    format: str = Query(..., pattern="^(bibtex|csv)$"),
    year_from: int | None = Query(None),
    year_to: int | None = Query(None),
    source: str | None = Query(None),
    has_pdf: bool | None = Query(None),
    q: str | None = Query(None),
):
    flt = _paper_filter(year_from, year_to, source, has_pdf, q)
    rows = filtered_papers(request.app.state.session_factory, flt)
    if format == "bibtex":
        content, media_type, filename = (
            render_bibtex(rows),
            "application/x-bibtex; charset=utf-8",
            "paperhub-export.bib",
        )
    else:
        content, media_type, filename = (
            render_csv(rows),
            "text/csv; charset=utf-8",
            "paperhub-export.csv",
        )
    return Response(
        content=content.encode("utf-8"),
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"'
        },
    )


class DownloadRequest(BaseModel):
    paper_id: int | None = None
    doi: str | None = None
    arxiv_id: str | None = None


def _task_dict(task: DownloadTask) -> dict:
    return {
        "id": task.id,
        "paper_id": task.paper_id,
        "status": task.status,
        "retry_count": task.retry_count,
        "error": task.error,
        "source_url": task.source_url,
        "file_id": task.file_id,
        "created_at": task.created_at.isoformat() if task.created_at else None,
        "updated_at": task.updated_at.isoformat() if task.updated_at else None,
    }


@router.post("/downloads", status_code=202)
async def create_download(request: Request, body: DownloadRequest):
    provided = [v for v in (body.paper_id, body.doi, body.arxiv_id) if v]
    if len(provided) != 1:
        raise HTTPException(
            status_code=422,
            detail="provide exactly one of paper_id, doi, arxiv_id",
        )
    session_factory = request.app.state.session_factory
    paper_id = body.paper_id
    if paper_id is None:
        identifier = body.doi or body.arxiv_id
        record = await request.app.state.search_service.resolve(identifier)
        if record is None or record.id is None:
            raise HTTPException(
                status_code=404, detail=f"no paper found for {identifier}"
            )
        paper_id = record.id
    else:
        with session_factory() as session:
            if session.get(Paper, paper_id) is None:
                raise HTTPException(
                    status_code=404, detail=f"paper {paper_id} not found"
                )
    task = create_task(session_factory, paper_id)
    return _task_dict(task)


class BatchFilter(BaseModel):
    year_from: int | None = None
    year_to: int | None = None
    source: str | None = None
    has_pdf: bool | None = None
    q: str | None = None


class BatchDownloadRequest(BaseModel):
    paper_ids: list[int] | None = None
    filter: BatchFilter | None = None


@router.post("/downloads/batch", status_code=202)
async def create_batch_download(request: Request, body: BatchDownloadRequest):
    if (body.paper_ids is None) == (body.filter is None):
        raise HTTPException(
            status_code=422,
            detail="provide exactly one of paper_ids, filter",
        )
    limit = request.app.state.settings.batch_max_items
    session_factory = request.app.state.session_factory
    if body.paper_ids is not None:
        paper_ids = list(dict.fromkeys(body.paper_ids))
        if not paper_ids:
            raise HTTPException(status_code=422, detail="paper_ids is empty")
    else:
        flt = _paper_filter(
            body.filter.year_from,
            body.filter.year_to,
            body.filter.source,
            body.filter.has_pdf,
            body.filter.q,
        )
        paper_ids = filtered_paper_ids(session_factory, flt)
    if len(paper_ids) > limit:
        raise HTTPException(
            status_code=422,
            detail=(
                f"batch of {len(paper_ids)} exceeds BATCH_MAX_ITEMS={limit}; "
                "narrow the selection, nothing was created"
            ),
        )
    results = create_batch_tasks(session_factory, paper_ids)
    created = sum(1 for r in results if r["outcome"] == "created")
    return {
        "total": len(results),
        "created": created,
        "skipped": len(results) - created,
        "results": results,
    }


@router.post("/tasks/{task_id}/ignore")
def ignore_task(request: Request, task_id: int):
    """Mark a failed task as ignored so it is no longer treated as active work."""
    session_factory = request.app.state.session_factory
    with session_factory() as session:
        task = session.get(DownloadTask, task_id)
        if task is None:
            raise HTTPException(status_code=404, detail=f"task {task_id} not found")
        if task.status == "ignored":
            return _task_dict(task)
        if task.status != "failed":
            raise HTTPException(
                status_code=409,
                detail=(
                    f"only failed tasks can be ignored; task {task_id} is {task.status}"
                ),
            )
        task.status = "ignored"
        task.next_attempt_at = None
        session.commit()
        session.refresh(task)
        return _task_dict(task)


@router.get("/tasks/{task_id}")
async def get_task(request: Request, task_id: int):
    with request.app.state.session_factory() as session:
        task = session.get(DownloadTask, task_id)
        if task is None:
            raise HTTPException(status_code=404, detail=f"task {task_id} not found")
        return _task_dict(task)


@router.get("/files/{file_id}")
async def get_file(request: Request, file_id: int):
    with request.app.state.session_factory() as session:
        row = session.get(PaperFile, file_id)
        if row is None:
            raise HTTPException(status_code=404, detail=f"file {file_id} not found")
        path = Path(row.path)
        paper_id = row.paper_id
    if not path.is_file():
        raise HTTPException(
            status_code=404,
            detail=f"file {file_id} has expired or been cleaned from cache",
        )
    return FileResponse(
        path,
        media_type="application/pdf",
        filename=f"paper-{paper_id}.pdf",
    )
