"""arXiv adapter, built on the open-source arxiv.py package (PyPI: arxiv).

The package is synchronous, so calls run in a worker thread. Its client
enforces arXiv's requested delay between API calls.
"""
from __future__ import annotations

import asyncio
import re

import arxiv

from app.adapters.base import PaperSourceAdapter, SourceStatus
from app.config import Settings
from app.schemas import PaperRecord

_ARXIV_ID_RE = re.compile(r"arxiv\.org/abs/([^v\s]+)")


def arxiv_id_from_entry(entry_id: str) -> str | None:
    match = _ARXIV_ID_RE.search(entry_id or "")
    return match.group(1) if match else None


def result_to_record(result: arxiv.Result) -> PaperRecord:
    return PaperRecord(
        title=" ".join((result.title or "").split()),
        authors=[a.name for a in result.authors],
        abstract=" ".join((result.summary or "").split()) or None,
        year=result.published.year if result.published else None,
        doi=result.doi,
        arxiv_id=arxiv_id_from_entry(result.entry_id),
        source="arxiv",
        is_open_access=True,
        pdf_url=result.pdf_url,
        landing_url=result.entry_id,
    )


class ArxivAdapter(PaperSourceAdapter):
    name = "arxiv"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client = arxiv.Client(page_size=10, delay_seconds=3.0, num_retries=3)

    def status(self) -> SourceStatus:
        if not self._settings.enable_arxiv:
            return SourceStatus(self.name, False, "disabled", "ENABLE_ARXIV=false")
        return SourceStatus(self.name, True, "ready", "arXiv API, no key required")

    def _search_sync(self, query: str, limit: int) -> list[PaperRecord]:
        search = arxiv.Search(
            query=query,
            max_results=limit,
            sort_by=arxiv.SortCriterion.Relevance,
        )
        return [result_to_record(r) for r in self._client.results(search)]

    async def search(self, query: str, limit: int = 20) -> list[PaperRecord]:
        return await asyncio.to_thread(self._search_sync, query, limit)

    def _resolve_sync(self, arxiv_id: str) -> PaperRecord | None:
        search = arxiv.Search(id_list=[arxiv_id])
        for result in self._client.results(search):
            return result_to_record(result)
        return None

    async def resolve_doi(self, doi: str) -> PaperRecord | None:
        # arXiv is keyed by arXiv id, not DOI. The search service routes
        # arXiv ids here and DOIs to Crossref.
        return await asyncio.to_thread(self._resolve_sync, doi)

    async def get_open_access_url(self, paper_id: str) -> str | None:
        record = await self.resolve_doi(paper_id)
        return record.pdf_url if record else None
