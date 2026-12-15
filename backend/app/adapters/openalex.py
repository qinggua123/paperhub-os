"""OpenAlex adapter: scholarly search and DOI lookup with an API key.

OpenAlex exposes a free API key with a daily request budget. When the
key is missing this source disables itself and reports that state; no
anonymous request is attempted. Abstract metadata arrives as an inverted
index and is reconstructed into plain text.
"""
from __future__ import annotations

import re
from urllib.parse import quote

import httpx

from app.adapters.base import PaperSourceAdapter, SourceStatus
from app.adapters.http import make_client
from app.config import Settings
from app.schemas import PaperRecord

API_BASE = "https://api.openalex.org"

_DOI_PREFIXES = (
    "https://doi.org/",
    "http://doi.org/",
    "https://dx.doi.org/",
    "http://dx.doi.org/",
    "doi:",
)
_ARXIV_URL_RE = re.compile(r"arxiv\.org/(?:abs|pdf)/([^/?#]+?)(?:\.pdf)?(?:[?#]|$)", re.I)
_ARXIV_DOI_RE = re.compile(r"^10\.48550/arxiv\.(.+)$", re.I)
_VERSION_RE = re.compile(r"v\d+$", re.I)


def clean_doi(value: str | None) -> str | None:
    if not value:
        return None
    text = value.strip().lower()
    for prefix in _DOI_PREFIXES:
        if text.startswith(prefix):
            text = text[len(prefix):]
            break
    return text or None


def reconstruct_abstract(inverted: dict | None) -> str | None:
    if not isinstance(inverted, dict) or not inverted:
        return None
    positions: dict[int, str] = {}
    for word, indexes in inverted.items():
        if not isinstance(indexes, list):
            continue
        for index in indexes:
            if isinstance(index, int):
                positions[index] = word
    if not positions:
        return None
    return " ".join(positions[i] for i in sorted(positions))


def _clean_arxiv_id(value: str | None) -> str | None:
    if not value:
        return None
    text = value.strip()
    if text.lower().startswith("arxiv:"):
        text = text[6:]
    text = _VERSION_RE.sub("", text)
    return text or None


def _arxiv_id_from_url(value: str | None) -> str | None:
    if not value:
        return None
    match = _ARXIV_URL_RE.search(str(value))
    return _clean_arxiv_id(match.group(1)) if match else None


def arxiv_id_for_work(work: dict) -> str | None:
    ids = work.get("ids") or {}
    candidates = [ids.get("arxiv")]
    doi = clean_doi(work.get("doi"))
    if doi:
        match = _ARXIV_DOI_RE.match(doi)
        if match:
            candidates.append(match.group(1))
    for key in ("best_oa_location", "primary_location"):
        location = work.get(key) or {}
        if isinstance(location, dict):
            candidates.extend([location.get("landing_page_url"), location.get("pdf_url")])
    for location in work.get("locations") or []:
        if isinstance(location, dict):
            candidates.extend([location.get("landing_page_url"), location.get("pdf_url")])
    for candidate in candidates:
        found = _arxiv_id_from_url(candidate)
        if found:
            return found
    return None


def work_to_record(work: dict) -> PaperRecord:
    title = " ".join((work.get("title") or work.get("display_name") or "").split())
    authors: list[str] = []
    for authorship in work.get("authorships") or []:
        author = authorship.get("author") if isinstance(authorship, dict) else None
        name = (author or {}).get("display_name") if isinstance(author, dict) else None
        if name and name.strip():
            authors.append(name.strip())

    open_access = work.get("open_access") or {}
    best = work.get("best_oa_location") or {}
    primary = work.get("primary_location") or {}
    if not isinstance(best, dict):
        best = {}
    if not isinstance(primary, dict):
        primary = {}

    pdf_url = best.get("pdf_url")
    if not pdf_url:
        for location in work.get("locations") or []:
            if (
                isinstance(location, dict)
                and location.get("is_oa")
                and location.get("pdf_url")
            ):
                pdf_url = location.get("pdf_url")
                break
    if not pdf_url:
        pdf_url = primary.get("pdf_url")

    is_oa = open_access.get("is_oa")
    if is_oa is None:
        is_oa = best.get("is_oa") if best else None
    year = work.get("publication_year")
    if not isinstance(year, int):
        year = None

    return PaperRecord(
        title=title,
        authors=authors,
        abstract=reconstruct_abstract(work.get("abstract_inverted_index")),
        year=year,
        doi=clean_doi(work.get("doi")),
        arxiv_id=arxiv_id_for_work(work),
        source="openalex",
        is_open_access=bool(is_oa) if is_oa is not None else None,
        license=best.get("license") or primary.get("license"),
        pdf_url=pdf_url,
        landing_url=primary.get("landing_page_url")
        or best.get("landing_page_url")
        or open_access.get("oa_url"),
    )


class OpenAlexAdapter(PaperSourceAdapter):
    name = "openalex"

    def __init__(
        self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self._settings = settings
        self._transport = transport

    def status(self) -> SourceStatus:
        if not self._settings.enable_openalex:
            return SourceStatus(self.name, False, "disabled", "ENABLE_OPENALEX=false")
        if not self._settings.openalex_api_key:
            return SourceStatus(
                self.name,
                False,
                "disabled",
                "OPENALEX_API_KEY not configured",
            )
        detail = "OpenAlex API with API key"
        if self._settings.contact_email:
            detail += "; polite pool via CONTACT_EMAIL"
        return SourceStatus(self.name, True, "ready", detail)

    def _params(self, extra: dict) -> dict:
        params = dict(extra)
        params["api_key"] = self._settings.openalex_api_key
        if self._settings.contact_email:
            params["mailto"] = self._settings.contact_email
        return params

    async def search(self, query: str, limit: int = 20) -> list[PaperRecord]:
        if not self.status().enabled:
            return []
        per_page = max(1, min(int(limit), 200))
        async with make_client(transport=self._transport) as client:
            response = await client.get(
                f"{API_BASE}/works",
                params=self._params({"search": query, "per-page": per_page}),
            )
        response.raise_for_status()
        items = response.json().get("results") or []
        records = [work_to_record(item) for item in items if isinstance(item, dict)]
        return [record for record in records if record.title][:limit]

    async def resolve_doi(self, doi: str) -> PaperRecord | None:
        if not self.status().enabled:
            return None
        normalized = clean_doi(doi)
        if not normalized:
            return None
        url = f"{API_BASE}/works/doi:{quote(normalized, safe='/')}"
        async with make_client(transport=self._transport) as client:
            response = await client.get(url, params=self._params({}))
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return work_to_record(response.json())

    async def get_open_access_url(self, paper_id: str) -> str | None:
        record = await self.resolve_doi(paper_id)
        return record.pdf_url if record else None
