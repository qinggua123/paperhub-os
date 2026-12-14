"""Library queries: filter stored papers for listing, batch, export.

One PaperFilter shape drives GET /api/v1/papers, the filter mode of
POST /api/v1/downloads/batch, and GET /api/v1/export, so the three
surfaces can never disagree about what a filter selects.
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import exists, func, select

from app.db.models import Author, Paper, PaperAuthor, PaperFile, PaperSource


@dataclass(frozen=True)
class PaperFilter:
    year_from: int | None = None
    year_to: int | None = None
    source: str | None = None
    has_pdf: bool | None = None
    q: str | None = None


def _conditions(flt: PaperFilter) -> list:
    conditions = []
    if flt.year_from is not None:
        conditions.append(Paper.year >= flt.year_from)
    if flt.year_to is not None:
        conditions.append(Paper.year <= flt.year_to)
    if flt.source:
        conditions.append(
            exists(
                select(PaperSource.id).where(
                    PaperSource.paper_id == Paper.id,
                    PaperSource.source == flt.source,
                )
            )
        )
    if flt.has_pdf is not None:
        has_file = exists(
            select(PaperFile.id).where(PaperFile.paper_id == Paper.id)
        )
        conditions.append(has_file if flt.has_pdf else ~has_file)
    if flt.q:
        escaped = (
            flt.q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        )
        conditions.append(Paper.title.ilike(f"%{escaped}%", escape="\\"))
    return conditions


def _summaries(session, papers: list[Paper]) -> list[dict]:
    """Paper dicts with authors, sources and file state, batch-loaded."""
    if not papers:
        return []
    ids = [p.id for p in papers]
    authors: dict[int, list[str]] = {pid: [] for pid in ids}
    for paper_id, name in session.execute(
        select(PaperAuthor.paper_id, Author.name)
        .join(Author, Author.id == PaperAuthor.author_id)
        .where(PaperAuthor.paper_id.in_(ids))
        .order_by(PaperAuthor.paper_id, PaperAuthor.position)
    ):
        authors[paper_id].append(name)
    sources: dict[int, list[str]] = {pid: [] for pid in ids}
    for paper_id, source in session.execute(
        select(PaperSource.paper_id, PaperSource.source)
        .where(PaperSource.paper_id.in_(ids))
        .order_by(PaperSource.paper_id, PaperSource.id)
    ):
        sources[paper_id].append(source)
    file_ids: dict[int, int] = {}
    for paper_id, file_id in session.execute(
        select(PaperFile.paper_id, PaperFile.id)
        .where(PaperFile.paper_id.in_(ids))
        .order_by(PaperFile.id.desc())
    ):
        file_ids.setdefault(paper_id, file_id)
    return [
        {
            "id": p.id,
            "title": p.title,
            "authors": authors[p.id],
            "abstract": p.abstract,
            "year": p.year,
            "doi": p.doi,
            "arxiv_id": p.arxiv_id,
            "pdf_url": p.pdf_url,
            "sources": sources[p.id],
            "is_open_access": p.is_open_access,
            "license": p.license,
            "has_pdf": p.id in file_ids,
            "file_id": file_ids.get(p.id),
        }
        for p in papers
    ]


def list_papers(
    session_factory, flt: PaperFilter, limit: int = 20, offset: int = 0
) -> tuple[int, list[dict]]:
    conditions = _conditions(flt)
    with session_factory() as session:
        total = session.scalar(
            select(func.count()).select_from(Paper).where(*conditions)
        )
        papers = session.scalars(
            select(Paper)
            .where(*conditions)
            .order_by(Paper.id.asc())
            .limit(limit)
            .offset(offset)
        ).all()
        return total, _summaries(session, papers)


def filtered_papers(session_factory, flt: PaperFilter) -> list[dict]:
    """Every paper matching the filter, unpaginated. Export uses this."""
    with session_factory() as session:
        papers = session.scalars(
            select(Paper).where(*_conditions(flt)).order_by(Paper.id.asc())
        ).all()
        return _summaries(session, papers)


def filtered_paper_ids(session_factory, flt: PaperFilter) -> list[int]:
    with session_factory() as session:
        return list(
            session.scalars(
                select(Paper.id)
                .where(*_conditions(flt))
                .order_by(Paper.id.asc())
            )
        )


def paper_detail(session_factory, paper_id: int) -> dict | None:
    with session_factory() as session:
        paper = session.get(Paper, paper_id)
        if paper is None:
            return None
        return _summaries(session, [paper])[0]
