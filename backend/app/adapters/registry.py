"""Source registry. One table drives adapter construction and status reports.

OpenAlex and Semantic Scholar exist here as configuration slots only.
Their adapters land in a later work order once API keys are provided.
"""
from __future__ import annotations

from app.adapters.arxiv_adapter import ArxivAdapter
from app.adapters.base import PaperSourceAdapter, SourceStatus
from app.adapters.crossref import CrossrefAdapter
from app.adapters.paperdl_slot import PaperdlSlotAdapter
from app.adapters.unpaywall import UnpaywallAdapter
from app.config import Settings


class SourceRegistry:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self.adapters: dict[str, PaperSourceAdapter] = {
            "arxiv": ArxivAdapter(settings),
            "crossref": CrossrefAdapter(settings),
            "unpaywall": UnpaywallAdapter(settings),
            "paperdl": PaperdlSlotAdapter(settings),
        }

    def enabled_adapters(self) -> list[PaperSourceAdapter]:
        return [a for a in self.adapters.values() if a.status().enabled]

    def statuses(self) -> list[SourceStatus]:
        rows = [a.status() for a in self.adapters.values()]
        rows.append(self._openalex_status())
        rows.append(self._semantic_scholar_status())
        return rows

    def _openalex_status(self) -> SourceStatus:
        s = self._settings
        if not s.enable_openalex:
            return SourceStatus(
                "openalex", False, "disabled",
                "ENABLE_OPENALEX=false; adapter pending API key",
            )
        if not s.openalex_api_key:
            return SourceStatus(
                "openalex", False, "disabled",
                "OPENALEX_API_KEY not configured; anonymous search is paused upstream",
            )
        return SourceStatus(
            "openalex", False, "not_implemented",
            "API key configured; adapter lands in a later work order",
        )

    def _semantic_scholar_status(self) -> SourceStatus:
        if self._settings.semantic_scholar_api_key:
            detail = "API key configured; adapter lands in a later work order"
        else:
            detail = "SEMANTIC_SCHOLAR_API_KEY not configured; adapter pending"
        return SourceStatus("semantic_scholar", False, "not_implemented", detail)
