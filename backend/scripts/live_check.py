"""Manual live verification against the real arXiv and Crossref APIs.

Not part of the default test set. Run from backend/:
    python scripts/live_check.py
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.adapters.registry import SourceRegistry
from app.config import Settings
from app.services.search import SearchService


async def main() -> int:
    settings = Settings.from_env()
    registry = SourceRegistry(settings)
    print("== sources ==")
    for status in registry.statuses():
        print(f"{status.name}: enabled={status.enabled} {status.status} ({status.detail})")

    service = SearchService(registry)
    print("\n== live search: attention is all you need ==")
    records, report = await service.search("attention is all you need", limit=5)
    print("source report:", report)
    for record in records:
        print(
            f"- {record.title} | {', '.join(record.authors[:3])} | "
            f"{record.year} | sources={record.sources} | pdf={record.pdf_url}"
        )
    if not records:
        print("FAIL: live search returned nothing")
        return 1

    print("\n== live resolve DOI 10.1038/nature12373 ==")
    record = await service.resolve("10.1038/nature12373")
    if record is None:
        print("FAIL: DOI did not resolve")
        return 1
    print(
        f"- {record.title} | {', '.join(record.authors[:3])} | {record.year} | "
        f"doi={record.doi} | sources={record.sources}"
    )

    print("\n== live resolve arXiv id 1706.03762 ==")
    record = await service.resolve("1706.03762")
    if record is None:
        print("FAIL: arXiv id did not resolve")
        return 1
    print(
        f"- {record.title} | {', '.join(record.authors[:3])} | {record.year} | "
        f"arxiv_id={record.arxiv_id} | pdf={record.pdf_url}"
    )
    print("\nlive check OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
