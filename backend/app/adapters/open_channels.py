"""Open-access download channels: the platform whitelist and URL rules.

Only the seven open platforms below may serve a PDF to the download
engine. A candidate URL from any source (paper record, direct-link rule,
Unpaywall) must land on a whitelisted host or it is refused. Paywalled
or aggregator hosts are never fetched.
"""
from __future__ import annotations

import re
from urllib.parse import parse_qs, urlparse

# Platform name -> host suffixes allowed to serve its PDFs.
OPEN_DOWNLOAD_PLATFORMS: dict[str, tuple[str, ...]] = {
    "arxiv": ("arxiv.org",),
    "openreview": ("openreview.net",),
    "acl": ("aclanthology.org",),
    "biorxiv": ("biorxiv.org",),
    "medrxiv": ("medrxiv.org",),
    "pmlr": ("proceedings.mlr.press",),
    "pmc": ("pmc.ncbi.nlm.nih.gov", "ncbi.nlm.nih.gov"),
}

_ARXIV_DOI_RE = re.compile(r"^10\.48550/arxiv\.(.+)$", re.IGNORECASE)
_PMC_ID_RE = re.compile(r"(PMC\d+)", re.IGNORECASE)


def platform_for_url(url: str | None) -> str | None:
    """Whitelisted platform serving this URL, or None when refused."""
    if not url:
        return None
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return None
    host = (parsed.hostname or "").lower()
    if not host:
        return None
    for platform, suffixes in OPEN_DOWNLOAD_PLATFORMS.items():
        for suffix in suffixes:
            if host == suffix or host.endswith("." + suffix):
                return platform
    return None


def is_whitelisted_url(url: str | None) -> bool:
    return platform_for_url(url) is not None


def arxiv_pdf_url(arxiv_id: str) -> str:
    return f"https://arxiv.org/pdf/{arxiv_id.strip()}"


def _from_landing_url(landing_url: str) -> str | None:
    """Derive the public PDF address from a whitelisted landing page."""
    platform = platform_for_url(landing_url)
    if platform is None:
        return None
    parsed = urlparse(landing_url)
    path = parsed.path.rstrip("/")
    if platform == "arxiv":
        match = re.search(r"/abs/(.+)$", path)
        return arxiv_pdf_url(match.group(1)) if match else None
    if platform == "openreview":
        note_id = parse_qs(parsed.query).get("id", [None])[0]
        return f"https://openreview.net/pdf?id={note_id}" if note_id else None
    if platform == "acl":
        return f"https://aclanthology.org{path}.pdf" if path else None
    if platform in ("biorxiv", "medrxiv"):
        if path.endswith(".full.pdf"):
            return landing_url
        return f"https://www.{platform}.org{path}.full.pdf" if path else None
    if platform == "pmlr":
        # Landing: /v119/author20a.html -> PDF: /v119/author20a/author20a.pdf
        match = re.match(r"^(/v\d+)/([^/]+)\.html$", path)
        if match:
            return (
                f"https://proceedings.mlr.press{match.group(1)}"
                f"/{match.group(2)}/{match.group(2)}.pdf"
            )
        return None
    if platform == "pmc":
        match = _PMC_ID_RE.search(path)
        if match:
            return (
                f"https://pmc.ncbi.nlm.nih.gov/articles/"
                f"{match.group(1).upper()}/pdf/"
            )
        return None
    return None


def resolve_candidate_url(
    pdf_url: str | None,
    arxiv_id: str | None,
    doi: str | None,
    landing_url: str | None,
) -> tuple[str, str] | None:
    """Pick the open PDF URL for a paper. Returns (url, platform).

    Order per WO-002: the paper record's pdf_url, then direct-link rules
    for the open platforms, then the landing page transform. Every
    candidate must pass the whitelist. Unpaywall is consulted by the
    caller afterwards and its answer passes the same whitelist.
    """
    platform = platform_for_url(pdf_url)
    if pdf_url and platform:
        return pdf_url, platform
    if arxiv_id:
        return arxiv_pdf_url(arxiv_id), "arxiv"
    if doi:
        match = _ARXIV_DOI_RE.match(doi.strip())
        if match:
            return arxiv_pdf_url(match.group(1)), "arxiv"
    if landing_url:
        derived = _from_landing_url(landing_url)
        platform = platform_for_url(derived)
        if derived and platform:
            return derived, platform
    return None
