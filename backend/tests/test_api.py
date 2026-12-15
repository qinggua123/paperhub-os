"""API behavior with stub adapters. No network here."""
import pytest
from fastapi.testclient import TestClient

from app.adapters.base import PaperSourceAdapter, SourceStatus
from app.config import Settings
from app.main import create_app
from app.schemas import PaperRecord


class StubAdapter(PaperSourceAdapter):
    def __init__(self, name, records, resolved=None):
        self.name = name
        self._records = records
        self._resolved = resolved

    def status(self):
        return SourceStatus(self.name, True, "ready", "stub")

    async def search(self, query, limit=20):
        return list(self._records)

    async def resolve_doi(self, doi):
        return self._resolved

    async def get_open_access_url(self, paper_id):
        return None


@pytest.fixture()
def client(tmp_path):
    settings = Settings(
        database_url=f"sqlite:///{tmp_path}/test.db",
        contact_email="",
    )
    app = create_app(settings)
    shared = PaperRecord(
        title="Attention Is All You Need",
        authors=["Ashish Vaswani"],
        arxiv_id="1706.03762",
        source="arxiv",
        is_open_access=True,
        pdf_url="https://arxiv.org/pdf/1706.03762",
        year=2017,
    )
    crossref_copy = PaperRecord(
        title="Attention is all you need",
        authors=["Ashish Vaswani", "Noam Shazeer"],
        doi="10.48550/arxiv.1706.03762",
        source="crossref",
        year=2017,
    )
    resolved = PaperRecord(
        title="Nanometre-scale thermometry in a living cell",
        authors=["Georg Kucsko"],
        doi="10.1038/nature12373",
        source="crossref",
        year=2013,
    )
    app.state.registry.adapters["arxiv"] = StubAdapter("arxiv", [shared])
    app.state.registry.adapters["crossref"] = StubAdapter(
        "crossref", [crossref_copy], resolved=resolved
    )
    return TestClient(app)


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_search_merges_and_dedups_across_sources(client):
    response = client.get("/api/v1/search", params={"q": "attention"})
    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 1
    record = body["results"][0]
    assert record["arxiv_id"] == "1706.03762"
    assert record["doi"] == "10.48550/arxiv.1706.03762"
    assert set(record["sources"]) == {"arxiv", "crossref"}
    assert record["id"] is not None  # persisted to SQLite
    assert {row["name"] for row in body["sources"]} == {"arxiv", "crossref"}


def test_resolve_doi(client):
    response = client.get("/api/v1/resolve", params={"doi": "10.1038/nature12373"})
    assert response.status_code == 200
    body = response.json()
    assert body["title"] == "Nanometre-scale thermometry in a living cell"
    assert body["year"] == 2013


def test_sources_reports_disabled_slots_honestly(client):
    response = client.get("/api/v1/sources")
    assert response.status_code == 200
    by_name = {row["name"]: row for row in response.json()["sources"]}
    assert by_name["arxiv"]["enabled"] is True
    assert by_name["crossref"]["enabled"] is True
    # No CONTACT_EMAIL in this fixture: Unpaywall must report disabled.
    assert by_name["unpaywall"]["enabled"] is False
    assert "CONTACT_EMAIL" in by_name["unpaywall"]["detail"]
    # Default Settings keep OpenAlex disabled without a key.
    assert by_name["openalex"]["enabled"] is False
    assert by_name["semantic_scholar"]["enabled"] is False


def test_search_and_resolve_include_openalex_when_enabled(tmp_path):
    settings = Settings(
        database_url=f"sqlite:///{tmp_path}/oa.db",
        enable_openalex=True,
        openalex_api_key="test-key",
    )
    app = create_app(settings)
    app.state.registry.adapters["arxiv"] = StubAdapter("arxiv", [])
    app.state.registry.adapters["crossref"] = StubAdapter("crossref", [])
    app.state.registry.adapters["unpaywall"] = StubAdapter("unpaywall", [])
    openalex_record = PaperRecord(
        title="OpenAlex Attention Paper",
        authors=["Ada Lovelace"],
        doi="10.1000/openalex-one",
        source="openalex",
        year=2024,
        is_open_access=True,
        pdf_url="https://arxiv.org/pdf/2401.00001",
    )
    app.state.registry.adapters["openalex"] = StubAdapter(
        "openalex", [openalex_record], resolved=openalex_record
    )
    client = TestClient(app)

    body = client.get("/api/v1/search", params={"q": "attention"}).json()
    report = {row["name"]: row for row in body["sources"]}
    assert {"arxiv", "crossref", "openalex"} <= set(report)
    assert report["openalex"]["ok"] is True and report["openalex"]["count"] == 1
    assert body["count"] == 1
    assert "openalex" in body["results"][0]["sources"]

    resolved = client.get("/api/v1/resolve", params={"doi": "10.1000/openalex-one"})
    assert resolved.status_code == 200
    assert "openalex" in resolved.json()["sources"]
