"""Crossref adapter: keyword search and DOI resolution.

Crossref needs no key. When CONTACT_EMAIL is configured it is sent as the
mailto parameter and in the User-Agent, which joins Crossref's polite pool.
Without it, requests go to the public pool and the source status says so.
No placeholder address is ever sent.
"""
from __future__ import annotations

import re
from urllib.parse import quote

import httpx

from app.adapters.base import PaperSourceAdapter, SourceStatus
from app.adapters.http import make_client
from app.config import Settings
from app.schemas import PaperRecord

API_BASE = "https://api.crossref.org"
_TAG_RE = re.compile(r"<[^>]+>")


def _clean_abstract(raw: str | None) -> str | None:
    if not raw:
        return None
    text = " ".join(_TAG_RE.sub(" ", raw).split())
    return text or None


def _year(item: dict) -> int | None:
    for key in ("published", "published-print", "published-online", "issued"):
        parts = (item.get(key) or {}).get("date-parts") or []
        if parts and parts[0] and isinstance(parts[0][0], int):
            return parts[0][0]
    return None


def item_to_record(item: dict) -> PaperRecord:
    authors = []
    for author in item.get("author") or []:
        name = " ".join(
            part for part in (author.get("given"), author.get("family")) if part
        ).strip()
        if name:
            authors.append(name)
    licenses = item.get("license") or []
    license_url = licenses[0].get("URL") if licenses else None
    titles = item.get("title") or []
    return PaperRecord(
        title=" ".join(titles[0].split()) if titles else "",
        authors=authors,
        abstract=_clean_abstract(item.get("abstract")),
        year=_year(item),
        doi=(item.get("DOI") or "").lower() or None,
        source="crossref",
        license=license_url,
        landing_url=item.get("URL"),
    )


class CrossrefAdapter(PaperSourceAdapter):
    name = "crossref"

    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._settings = settings
        self._transport = transport

    def status(self) -> SourceStatus:
        if not self._settings.enable_crossref:
            return SourceStatus(self.name, False, "disabled", "ENABLE_CROSSREF=false")
        if self._settings.contact_email:
            detail = "Crossref API, polite pool via CONTACT_EMAIL"
        else:
            detail = "Crossref API, public pool (CONTACT_EMAIL not configured)"
        return SourceStatus(self.name, True, "ready", detail)

    def _headers(self) -> dict:
        ua = "PaperHub/0.1"
        if self._settings.contact_email:
            ua += f" (mailto:{self._settings.contact_email})"
        return {"User-Agent": ua}

    def _params(self, extra: dict) -> dict:
        params = dict(extra)
        if self._settings.contact_email:
            params["mailto"] = self._settings.contact_email
        return params

    async def search(self, query: str, limit: int = 20) -> list[PaperRecord]:
        params = self._params(
            {
                "query.bibliographic": query,
                "rows": limit,
                "select": "DOI,title,author,abstract,published,license,URL,type",
            }
        )
        async with make_client(
            transport=self._transport, headers=self._headers()
        ) as client:
            response = await client.get(f"{API_BASE}/works", params=params)
            response.raise_for_status()
        items = response.json().get("message", {}).get("items", [])
        return [item_to_record(item) for item in items if item.get("title")]

    async def resolve_doi(self, doi: str) -> PaperRecord | None:
        url = f"{API_BASE}/works/{quote(doi, safe='')}"
        async with make_client(
            transport=self._transport, headers=self._headers()
        ) as client:
            response = await client.get(url, params=self._params({}))
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return item_to_record(response.json().get("message", {}))

    async def get_open_access_url(self, paper_id: str) -> str | None:
        # Crossref metadata does not reliably carry a legal PDF URL.
        # Open-access location lookup belongs to the Unpaywall adapter.
        return None
