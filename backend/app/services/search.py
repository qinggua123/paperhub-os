"""Search fan-out across enabled sources, merge, dedup, persist."""
from __future__ import annotations

import asyncio
import re

from app.adapters.registry import SourceRegistry
from app.schemas import PaperRecord
from app.services.dedup import dedup, normalize_doi

_ARXIV_ID_RE = re.compile(r"^(\d{4}\.\d{4,5})(v\d+)?$|^[a-z-]+(\.[A-Z]{2})?/\d{7}$")


def looks_like_arxiv_id(value: str) -> bool:
    return bool(_ARXIV_ID_RE.match(value.strip()))


class SearchService:
    def __init__(self, registry: SourceRegistry, session_factory=None) -> None:
        self._registry = registry
        self._session_factory = session_factory

    async def search(
        self, query: str, limit: int = 20, source: str | None = None
    ) -> tuple[list[PaperRecord], list[dict]]:
        adapters = self._registry.enabled_adapters()
        if source:
            adapters = [a for a in adapters if a.name == source]
        searchable = [a for a in adapters if a.name in ("arxiv", "crossref", "openalex")]
        outcomes = await asyncio.gather(
            *(a.search(query, limit) for a in searchable),
            return_exceptions=True,
        )
        records: list[PaperRecord] = []
        report: list[dict] = []
        for adapter, outcome in zip(searchable, outcomes):
            if isinstance(outcome, Exception):
                report.append(
                    {"name": adapter.name, "ok": False, "error": str(outcome)}
                )
            else:
                report.append(
                    {"name": adapter.name, "ok": True, "count": len(outcome)}
                )
                records.extend(outcome)
        merged = dedup(records)[:limit]
        self._persist(merged)
        return merged, report

    async def resolve(self, identifier: str) -> PaperRecord | None:
        adapters = self._registry.adapters
        record: PaperRecord | None = None
        if looks_like_arxiv_id(identifier):
            arxiv = adapters["arxiv"]
            if arxiv.status().enabled:
                record = await arxiv.resolve_doi(identifier.strip())
        else:
            doi = normalize_doi(identifier)
            if not doi:
                return None
            candidates: list[PaperRecord] = []
            crossref = adapters.get("crossref")
            if crossref is not None and crossref.status().enabled:
                found = await crossref.resolve_doi(doi)
                if found is not None:
                    candidates.append(found)
            openalex = adapters.get("openalex")
            if openalex is not None and openalex.status().enabled:
                found = await openalex.resolve_doi(doi)
                if found is not None:
                    candidates.append(found)
            unpaywall = adapters.get("unpaywall")
            if unpaywall is not None and unpaywall.status().enabled:
                found = await unpaywall.resolve_doi(doi)
                if found is not None:
                    candidates.append(found)
            if candidates:
                record = dedup(candidates)[0]
        if record is not None:
            self._persist([record])
        return record

    def _persist(self, records: list[PaperRecord]) -> None:
        if self._session_factory is None:
            return
        from app.db.session import upsert_record

        with self._session_factory() as session:
            for record in records:
                upsert_record(session, record)
