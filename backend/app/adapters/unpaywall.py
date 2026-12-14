"""Unpaywall adapter: open-access version lookup by DOI.

Unpaywall requires a real contact email on every request. When
CONTACT_EMAIL is not configured this source disables itself and reports
that state. A fake address is never sent.
"""
from __future__ import annotations

from urllib.parse import quote

import httpx

from app.adapters.base import PaperSourceAdapter, SourceStatus
from app.adapters.http import make_client
from app.config import Settings
from app.schemas import PaperRecord

API_BASE = "https://api.unpaywall.org/v2"


def payload_to_record(payload: dict) -> PaperRecord:
    best = payload.get("best_oa_location") or {}
    authors = []
    for author in payload.get("z_authors") or []:
        name = " ".join(
            part for part in (author.get("given"), author.get("family")) if part
        ).strip()
        if name:
            authors.append(name)
    return PaperRecord(
        title=" ".join((payload.get("title") or "").split()),
        authors=authors,
        year=payload.get("year"),
        doi=(payload.get("doi") or "").lower() or None,
        source="unpaywall",
        is_open_access=bool(payload.get("is_oa")),
        license=best.get("license"),
        pdf_url=best.get("url_for_pdf"),
        landing_url=best.get("url") or payload.get("doi_url"),
    )


class UnpaywallAdapter(PaperSourceAdapter):
    name = "unpaywall"

    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._settings = settings
        self._transport = transport

    def status(self) -> SourceStatus:
        if not self._settings.enable_unpaywall:
            return SourceStatus(self.name, False, "disabled", "ENABLE_UNPAYWALL=false")
        if not self._settings.contact_email:
            return SourceStatus(
                self.name,
                False,
                "disabled",
                "CONTACT_EMAIL not configured; Unpaywall requires a real contact email",
            )
        return SourceStatus(self.name, True, "ready", "Unpaywall API via CONTACT_EMAIL")

    async def _lookup(self, doi: str) -> dict | None:
        if not self.status().enabled:
            return None
        url = f"{API_BASE}/{quote(doi, safe='')}"
        async with make_client(transport=self._transport) as client:
            response = await client.get(
                url, params={"email": self._settings.contact_email}
            )
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return response.json()

    async def search(self, query: str, limit: int = 20) -> list[PaperRecord]:
        # Unpaywall is a DOI lookup service, not a search engine.
        return []

    async def resolve_doi(self, doi: str) -> PaperRecord | None:
        payload = await self._lookup(doi)
        return payload_to_record(payload) if payload else None

    async def get_open_access_url(self, paper_id: str) -> str | None:
        payload = await self._lookup(paper_id)
        if not payload:
            return None
        best = payload.get("best_oa_location") or {}
        return best.get("url_for_pdf")
