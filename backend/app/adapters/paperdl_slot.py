"""Paperdl adapter slot.

The paperdl package is not installed in this environment and is not in
requirements.txt. This slot only reports that state honestly. When the
operator installs paperdl on the deployment server, a follow-up work
order wires the real client behind this same status surface, restricted
to OPEN_DOWNLOAD_PLATFORMS.
"""
from __future__ import annotations

import importlib.util

from app.adapters.base import PaperSourceAdapter, SourceStatus
from app.adapters.open_channels import OPEN_DOWNLOAD_PLATFORMS
from app.config import Settings
from app.schemas import PaperRecord

# Platforms a future Paperdl client may use. Anything outside the open
# whitelist is permanently out of scope.
PAPERDL_ALLOWED_PLATFORMS = frozenset(OPEN_DOWNLOAD_PLATFORMS)


def paperdl_installed() -> bool:
    # find_spec locates the package without executing its code.
    try:
        return importlib.util.find_spec("paperdl") is not None
    except (ImportError, ValueError):
        return False


class PaperdlSlotAdapter(PaperSourceAdapter):
    name = "paperdl"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def status(self) -> SourceStatus:
        if not self._settings.enable_paperdl:
            return SourceStatus(self.name, False, "disabled", "ENABLE_PAPERDL=false")
        if not paperdl_installed():
            return SourceStatus(
                self.name,
                False,
                "disabled",
                "paperdl not installed; slot reserved, download engine "
                "uses official open channels",
            )
        return SourceStatus(
            self.name,
            False,
            "not_implemented",
            "paperdl installed; client wiring lands in a follow-up work order",
        )

    async def search(self, query: str, limit: int = 20) -> list[PaperRecord]:
        return []

    async def resolve_doi(self, doi: str) -> PaperRecord | None:
        return None

    async def get_open_access_url(self, paper_id: str) -> str | None:
        return None
