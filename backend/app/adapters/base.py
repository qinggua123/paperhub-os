"""Adapter interface. Upper layers never talk to a third-party API directly."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from app.schemas import PaperRecord


@dataclass
class SourceStatus:
    name: str
    enabled: bool
    status: str  # "ready" | "disabled" | "not_implemented"
    detail: str

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "enabled": self.enabled,
            "status": self.status,
            "detail": self.detail,
        }


class PaperSourceAdapter(ABC):
    name: str = ""

    @abstractmethod
    def status(self) -> SourceStatus:
        """Report whether this source can serve requests right now."""

    @abstractmethod
    async def search(self, query: str, limit: int = 20) -> list[PaperRecord]:
        """Keyword or title search. Returns unified records."""

    @abstractmethod
    async def resolve_doi(self, doi: str) -> PaperRecord | None:
        """Exact DOI lookup. None when this source has no such paper."""

    @abstractmethod
    async def get_open_access_url(self, paper_id: str) -> str | None:
        """Legal open-access PDF URL for a DOI or arXiv id, if one exists."""
