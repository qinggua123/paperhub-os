"""Download engine: resolve an open PDF URL, fetch it safely, verify it.

Address resolution order (WO-002): the paper record's pdf_url, then
direct-link rules for the whitelisted open platforms, then Unpaywall
when configured. Every candidate must pass the platform whitelist and
the SSRF guard. Files land in a .part temp file first, are validated
with pypdf, then atomically renamed into the cache directory.
"""
from __future__ import annotations

import asyncio
import hashlib
import os
from pathlib import Path
from urllib.parse import urljoin

import httpx
from pypdf import PdfReader
from sqlalchemy import select

from app.adapters.http import make_client, proxy_from_env
from app.adapters.open_channels import is_whitelisted_url, resolve_candidate_url
from app.adapters.registry import SourceRegistry
from app.config import Settings
from app.db.models import Paper, PaperFile
from app.services.ssrf import Resolver, SSRFError, validate_public_url

_MAX_REDIRECTS = 5
_CHUNK = 64 * 1024


class DownloadError(Exception):
    """Base class. Permanent errors fail the task without retry."""

    permanent = False


class NotFoundError(DownloadError):
    """Upstream returned 404: retrying the same URL cannot succeed."""

    permanent = True


class NoOpenAccessUrl(DownloadError):
    permanent = True


class OversizeError(DownloadError):
    permanent = True


class InvalidPdfError(DownloadError):
    permanent = True


def validate_pdf(path: Path) -> int:
    """Return the page count, or raise InvalidPdfError."""
    try:
        reader = PdfReader(str(path))
        if reader.is_encrypted:
            reader.decrypt("")
        pages = len(reader.pages)
    except Exception as exc:
        raise InvalidPdfError(f"not a readable PDF: {exc}") from exc
    if pages <= 0:
        raise InvalidPdfError("PDF has no pages")
    return pages


async def fetch_to_file(
    url: str,
    dest: Path,
    max_bytes: int,
    transport: httpx.AsyncBaseTransport | None = None,
    resolver: Resolver | None = None,
) -> tuple[int, str, str]:
    """Stream url to dest with SSRF checks per hop and a hard size cap.

    Returns (size, sha256, final_url). The initial URL must already be
    whitelisted by the caller; redirect hops may leave the whitelist
    (platform CDNs) but must still resolve to public addresses.
    """
    current = url
    # With a proxy configured, the proxy resolves and connects; local
    # DNS answers do not describe the destination (see ssrf.py).
    via_proxy = transport is None and proxy_from_env() is not None
    async with make_client(transport=transport, timeout=120.0) as client:
        for _hop in range(_MAX_REDIRECTS + 1):
            await validate_public_url(
                current, resolver=resolver, via_proxy=via_proxy
            )
            async with client.stream(
                "GET", current, follow_redirects=False
            ) as response:
                if response.status_code in (301, 302, 303, 307, 308):
                    location = response.headers.get("location")
                    if not location:
                        raise DownloadError(
                            f"redirect without Location from {current}"
                        )
                    current = urljoin(current, location)
                    continue
                if response.status_code == 404:
                    raise NotFoundError(f"HTTP 404 fetching {current}")
                if response.status_code != 200:
                    raise DownloadError(
                        f"HTTP {response.status_code} fetching {current}"
                    )
                declared = response.headers.get("content-length")
                if declared and declared.isdigit() and int(declared) > max_bytes:
                    raise OversizeError(
                        f"declared size {declared} exceeds cap {max_bytes}"
                    )
                digest = hashlib.sha256()
                size = 0
                dest.parent.mkdir(parents=True, exist_ok=True)
                with open(dest, "wb") as handle:
                    async for chunk in response.aiter_bytes(_CHUNK):
                        size += len(chunk)
                        if size > max_bytes:
                            handle.close()
                            dest.unlink(missing_ok=True)
                            raise OversizeError(
                                f"download exceeded cap {max_bytes} bytes"
                            )
                        digest.update(chunk)
                        handle.write(chunk)
                return size, digest.hexdigest(), current
    raise DownloadError(f"too many redirects fetching {url}")


class DownloadService:
    def __init__(
        self,
        settings: Settings,
        registry: SourceRegistry,
        session_factory,
        transport: httpx.AsyncBaseTransport | None = None,
        resolver: Resolver | None = None,
    ) -> None:
        self._settings = settings
        self._registry = registry
        self._session_factory = session_factory
        self._transport = transport
        self._resolver = resolver

    @property
    def pdf_dir(self) -> Path:
        return Path(self._settings.pdf_dir)

    def cached_file(self, paper_id: int) -> PaperFile | None:
        with self._session_factory() as session:
            row = session.scalar(
                select(PaperFile)
                .where(PaperFile.paper_id == paper_id)
                .order_by(PaperFile.id.desc())
            )
            if row is not None and Path(row.path).is_file():
                return row
            return None

    async def _resolve_url(self, paper: Paper) -> tuple[str, str]:
        landing = next((s.url for s in paper.sources if s.url), None)
        candidate = resolve_candidate_url(
            paper.pdf_url, paper.arxiv_id, paper.doi, landing
        )
        if candidate is not None:
            return candidate
        unpaywall = self._registry.adapters.get("unpaywall")
        if paper.doi and unpaywall is not None and unpaywall.status().enabled:
            url = await unpaywall.get_open_access_url(paper.doi)
            if url and is_whitelisted_url(url):
                from app.adapters.open_channels import platform_for_url

                return url, platform_for_url(url) or "unpaywall"
            if url:
                raise NoOpenAccessUrl(
                    f"Unpaywall OA URL is outside the open-platform "
                    f"whitelist: {url}"
                )
        if paper.pdf_url:
            raise NoOpenAccessUrl(
                f"paper pdf_url is outside the open-platform whitelist: "
                f"{paper.pdf_url}"
            )
        raise NoOpenAccessUrl(
            "no open-access PDF URL on a whitelisted platform for this paper"
        )

    async def download_paper(self, paper_id: int) -> tuple[PaperFile, str | None]:
        """Download (or return the cached) PDF for a paper.

        Returns (paper_file row, source_url). source_url is None on a
        cache hit where nothing was fetched.
        """
        cached = self.cached_file(paper_id)
        if cached is not None:
            return cached, None
        with self._session_factory() as session:
            paper = session.get(Paper, paper_id)
            if paper is None:
                raise NoOpenAccessUrl(f"paper {paper_id} not found")
            # Load source rows before the session closes.
            _ = [s.url for s in paper.sources]
            session.expunge(paper)
        url, _platform = await self._resolve_url(paper)
        max_bytes = self._settings.max_pdf_size_mb * 1024 * 1024
        part_path = self.pdf_dir / f"paper-{paper_id}.part"
        try:
            size, sha256, final_url = await fetch_to_file(
                url,
                part_path,
                max_bytes,
                transport=self._transport,
                resolver=self._resolver,
            )
            await asyncio.to_thread(validate_pdf, part_path)
        except BaseException:
            part_path.unlink(missing_ok=True)
            raise
        final_path = self.pdf_dir / f"paper-{paper_id}-{sha256[:16]}.pdf"
        os.replace(part_path, final_path)
        with self._session_factory() as session:
            for old in session.scalars(
                select(PaperFile).where(PaperFile.paper_id == paper_id)
            ):
                if old.path != str(final_path):
                    Path(old.path).unlink(missing_ok=True)
                session.delete(old)
            row = PaperFile(
                paper_id=paper_id, path=str(final_path), sha256=sha256, size=size
            )
            session.add(row)
            paper_row = session.get(Paper, paper_id)
            if paper_row is not None and not paper_row.pdf_url:
                paper_row.pdf_url = url
            session.commit()
            session.refresh(row)
            return row, final_url


__all__ = [
    "DownloadError",
    "DownloadService",
    "InvalidPdfError",
    "NoOpenAccessUrl",
    "NotFoundError",
    "OversizeError",
    "SSRFError",
    "fetch_to_file",
    "validate_pdf",
]
