"""The unified paper record every adapter returns and the API serves."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class PaperRecord:
    title: str
    authors: list[str] = field(default_factory=list)
    abstract: str | None = None
    year: int | None = None
    doi: str | None = None
    arxiv_id: str | None = None
    source: str = ""
    sources: list[str] = field(default_factory=list)
    is_open_access: bool | None = None
    license: str | None = None
    pdf_url: str | None = None
    landing_url: str | None = None
    download_status: str = "unknown"
    id: int | None = None

    def __post_init__(self) -> None:
        if self.source and self.source not in self.sources:
            self.sources.insert(0, self.source)
        if self.download_status == "unknown":
            if self.pdf_url:
                self.download_status = "pending"
            elif self.is_open_access is False:
                self.download_status = "not_open_access"

    def to_dict(self) -> dict:
        return asdict(self)
