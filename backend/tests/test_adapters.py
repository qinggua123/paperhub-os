"""Adapter parsing against recorded real responses. No network here."""
import asyncio
from datetime import datetime, timezone

import arxiv
import httpx

from app.adapters.arxiv_adapter import result_to_record
from app.adapters.crossref import CrossrefAdapter, item_to_record
from app.adapters.unpaywall import UnpaywallAdapter, payload_to_record
from app.config import Settings
from tests.conftest import load_fixture


def _arxiv_result(row: dict) -> arxiv.Result:
    return arxiv.Result(
        entry_id=row["entry_id"],
        updated=datetime.fromisoformat(row["updated"]),
        published=datetime.fromisoformat(row["published"]),
        title=row["title"],
        authors=[arxiv.Result.Author(name) for name in row["authors"]],
        summary=row["summary"],
        doi=row["doi"],
        primary_category=row["primary_category"],
        categories=row["categories"],
        links=[
            arxiv.Result.Link(
                href=link["href"],
                title=link["title"],
                rel=link["rel"],
                content_type=link["content_type"],
            )
            for link in row["links"]
        ],
    )


def test_arxiv_recorded_results_parse_to_records():
    rows = load_fixture("arxiv_results.json")
    records = [result_to_record(_arxiv_result(row)) for row in rows]
    assert len(records) == 3
    for record, row in zip(records, rows):
        assert record.title
        assert record.authors == row["authors"]
        assert record.arxiv_id
        assert record.pdf_url and "arxiv.org/pdf/" in record.pdf_url
        assert record.is_open_access is True
        assert record.source == "arxiv"
        assert record.year == datetime.fromisoformat(row["published"]).year


def test_crossref_recorded_search_items_parse():
    payload = load_fixture("crossref_search.json")
    items = payload["message"]["items"]
    records = [item_to_record(item) for item in items]
    assert len(records) == 3
    assert all(r.title for r in records)
    assert all(r.source == "crossref" for r in records)


def test_crossref_recorded_doi_resolves_to_known_paper():
    payload = load_fixture("crossref_doi.json")
    record = item_to_record(payload["message"])
    assert record.doi == "10.1038/nature12373"
    assert record.title == "Nanometre-scale thermometry in a living cell"
    assert record.year == 2013
    assert "G. Kucsko" in record.authors
    assert len(record.authors) == 8


def test_crossref_adapter_uses_recorded_response_over_mock_transport():
    payload = load_fixture("crossref_doi.json")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/works/10.1038/nature12373"
        assert "mailto" not in request.url.params  # no fake email is ever sent
        return httpx.Response(200, json=payload)

    adapter = CrossrefAdapter(
        Settings(contact_email=""), transport=httpx.MockTransport(handler)
    )
    record = asyncio.run(adapter.resolve_doi("10.1038/nature12373"))
    assert record is not None
    assert record.title == "Nanometre-scale thermometry in a living cell"


def test_unpaywall_sample_parses_open_access_location():
    payload = load_fixture("unpaywall_sample.json")
    record = payload_to_record(payload)
    assert record.doi == "10.1038/nature12373"
    assert record.is_open_access is True
    assert record.pdf_url == "https://arxiv.org/pdf/1304.1068"
    assert record.download_status == "pending"


def test_unpaywall_disabled_without_contact_email():
    adapter = UnpaywallAdapter(Settings(contact_email=""))
    status = adapter.status()
    assert status.enabled is False
    assert status.status == "disabled"
    assert "CONTACT_EMAIL" in status.detail
    # Disabled means no lookup is attempted at all.
    assert asyncio.run(adapter.resolve_doi("10.1038/nature12373")) is None
    assert asyncio.run(adapter.get_open_access_url("10.1038/nature12373")) is None


def test_unpaywall_ready_with_contact_email():
    adapter = UnpaywallAdapter(Settings(contact_email="researcher@university.edu"))
    assert adapter.status().enabled is True
