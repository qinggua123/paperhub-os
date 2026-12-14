"""Cross-source deduplication.

Identity order: DOI first, then arXiv id, then normalized title.
Merging keeps the richest fields and unions the source list, so no
provenance is lost when two sources describe the same paper.
"""
from __future__ import annotations

import re
import unicodedata

from app.schemas import PaperRecord

_DOI_PREFIXES = ("https://doi.org/", "http://doi.org/", "doi:")
_PUNCT_RE = re.compile(r"[^\w\s]", re.UNICODE)
_SPACE_RE = re.compile(r"\s+")


def normalize_doi(doi: str | None) -> str | None:
    if not doi:
        return None
    value = doi.strip().lower()
    for prefix in _DOI_PREFIXES:
        if value.startswith(prefix):
            value = value[len(prefix):]
    return value or None


def normalize_title(title: str) -> str:
    text = unicodedata.normalize("NFKC", title or "").lower()
    text = _PUNCT_RE.sub(" ", text)
    return _SPACE_RE.sub(" ", text).strip()


def identity_key(record: PaperRecord) -> str:
    doi = normalize_doi(record.doi)
    if doi:
        return f"doi:{doi}"
    if record.arxiv_id:
        return f"arxiv:{record.arxiv_id.lower()}"
    return f"title:{normalize_title(record.title)}"


def _merge_into(base: PaperRecord, other: PaperRecord) -> PaperRecord:
    base.doi = normalize_doi(base.doi) or normalize_doi(other.doi)
    base.arxiv_id = base.arxiv_id or other.arxiv_id
    if len(other.authors) > len(base.authors):
        base.authors = other.authors
    if len(other.abstract or "") > len(base.abstract or ""):
        base.abstract = other.abstract
    base.year = base.year or other.year
    if base.is_open_access is None:
        base.is_open_access = other.is_open_access
    elif other.is_open_access:
        base.is_open_access = True
    base.license = base.license or other.license
    base.pdf_url = base.pdf_url or other.pdf_url
    base.landing_url = base.landing_url or other.landing_url
    for name in other.sources:
        if name not in base.sources:
            base.sources.append(name)
    if base.pdf_url and base.download_status in ("unknown", "not_open_access"):
        base.download_status = "pending"
    return base


def dedup(records: list[PaperRecord]) -> list[PaperRecord]:
    merged: dict[str, PaperRecord] = {}
    title_index: dict[str, str] = {}
    for record in records:
        record.doi = normalize_doi(record.doi)
        key = identity_key(record)
        title_key = normalize_title(record.title)
        if key not in merged and title_key and title_key in title_index:
            key = title_index[title_key]
        if key in merged:
            _merge_into(merged[key], record)
        else:
            merged[key] = record
            if title_key:
                title_index[title_key] = key
    return list(merged.values())
