"""Paper listing filters, batch downloads, BibTeX/CSV export.

Everything runs against a seeded local library. No network.
"""
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db.models import (
    Author,
    DownloadTask,
    Paper,
    PaperAuthor,
    PaperFile,
    PaperSource,
)
from app.db.session import init_db, make_engine
from app.main import create_app
from app.services.dedup import normalize_title
from app.services.export import bibtex_entry_type, render_bibtex, render_csv


@pytest.fixture()
def env(tmp_path):
    settings = Settings(
        database_url=f"sqlite:///{tmp_path}/test.db",
        pdf_dir=str(tmp_path / "pdf"),
        batch_max_items=3,
    )
    session_factory = init_db(make_engine(settings.database_url))
    return settings, session_factory


def seed(session_factory, title, authors=(), sources=(), has_file=False, **kw):
    with session_factory() as session:
        paper = Paper(
            title=title, normalized_title=normalize_title(title), **kw
        )
        session.add(paper)
        session.flush()
        for position, name in enumerate(authors):
            author = Author(name=name)
            session.add(author)
            session.flush()
            session.add(
                PaperAuthor(
                    paper_id=paper.id, author_id=author.id, position=position
                )
            )
        for source in sources:
            session.add(PaperSource(paper_id=paper.id, source=source))
        if has_file:
            session.add(
                PaperFile(
                    paper_id=paper.id,
                    path=f"/tmp/paper-{paper.id}.pdf",
                    sha256="0" * 64,
                    size=1234,
                )
            )
        session.commit()
        return paper.id


@pytest.fixture()
def library(env):
    settings, session_factory = env
    ids = {}
    ids["attention"] = seed(
        session_factory,
        "Attention Is All You Need",
        authors=["Ashish Vaswani", "Noam Shazeer"],
        sources=["arxiv"],
        year=2017,
        arxiv_id="1706.03762",
        pdf_url="https://arxiv.org/pdf/1706.03762",
    )
    ids["bert"] = seed(
        session_factory,
        "BERT: Pre-training of Deep Bidirectional Transformers",
        authors=["Jacob Devlin"],
        sources=["arxiv", "crossref"],
        year=2019,
        arxiv_id="1810.04805",
        doi="10.18653/v1/N19-1423",
    )
    ids["nature"] = seed(
        session_factory,
        "Nanometre-scale thermometry in a living cell",
        authors=["G. Kucsko"],
        sources=["crossref"],
        year=2013,
        doi="10.1038/nature12373",
        has_file=True,
    )
    ids["undated"] = seed(
        session_factory,
        "Undated Workshop Note on Attention",
        sources=["crossref"],
    )
    return settings, session_factory, ids


def client_for(settings):
    return TestClient(create_app(settings))


def test_list_papers_unfiltered_and_fields(library):
    settings, _, ids = library
    body = client_for(settings).get("/api/v1/papers").json()
    assert body["total"] == 4
    assert [p["id"] for p in body["papers"]] == [
        ids["attention"],
        ids["bert"],
        ids["nature"],
        ids["undated"],
    ]
    attention = body["papers"][0]
    assert attention["authors"] == ["Ashish Vaswani", "Noam Shazeer"]
    assert attention["sources"] == ["arxiv"]
    assert attention["has_pdf"] is False
    assert attention["file_id"] is None
    nature = body["papers"][2]
    assert nature["has_pdf"] is True
    assert nature["file_id"] is not None


def test_list_papers_filter_combinations(library):
    settings, _, ids = library
    client = client_for(settings)

    def listed(**params):
        body = client.get("/api/v1/papers", params=params).json()
        return body["total"], [p["id"] for p in body["papers"]]

    assert listed(year_from=2015) == (2, [ids["attention"], ids["bert"]])
    assert listed(year_to=2015) == (1, [ids["nature"]])
    assert listed(year_from=2013, year_to=2017) == (
        2,
        [ids["attention"], ids["nature"]],
    )
    assert listed(source="arxiv") == (2, [ids["attention"], ids["bert"]])
    assert listed(source="crossref") == (
        3,
        [ids["bert"], ids["nature"], ids["undated"]],
    )
    assert listed(has_pdf=True) == (1, [ids["nature"]])
    assert listed(has_pdf=False) == (
        3,
        [ids["attention"], ids["bert"], ids["undated"]],
    )
    # Title keyword is a case-insensitive substring match.
    assert listed(q="attention") == (2, [ids["attention"], ids["undated"]])
    assert listed(q="ATTENTION", source="arxiv") == (1, [ids["attention"]])
    assert listed(q="no such title") == (0, [])
    # LIKE wildcards in q match literally, not as patterns.
    assert listed(q="%") == (0, [])


def test_list_papers_pagination(library):
    settings, _, ids = library
    client = client_for(settings)
    page1 = client.get("/api/v1/papers", params={"limit": 2}).json()
    page2 = client.get(
        "/api/v1/papers", params={"limit": 2, "offset": 2}
    ).json()
    assert page1["total"] == page2["total"] == 4
    assert [p["id"] for p in page1["papers"]] == [ids["attention"], ids["bert"]]
    assert [p["id"] for p in page2["papers"]] == [ids["nature"], ids["undated"]]
    beyond = client.get("/api/v1/papers", params={"offset": 10}).json()
    assert beyond["total"] == 4 and beyond["papers"] == []
    assert client.get("/api/v1/papers", params={"limit": 0}).status_code == 422
    assert (
        client.get(
            "/api/v1/papers", params={"year_from": 2020, "year_to": 2010}
        ).status_code
        == 422
    )


def test_paper_detail_and_404(library):
    settings, _, ids = library
    client = client_for(settings)
    detail = client.get(f"/api/v1/papers/{ids['bert']}").json()
    assert detail["title"].startswith("BERT")
    assert detail["doi"] == "10.18653/v1/N19-1423"
    assert detail["sources"] == ["arxiv", "crossref"]
    assert client.get("/api/v1/papers/999999").status_code == 404


def _tasks(session_factory):
    with session_factory() as session:
        return [
            (t.paper_id, t.status)
            for t in session.query(DownloadTask).order_by(DownloadTask.id)
        ]


def test_batch_four_outcomes(library):
    settings, session_factory, ids = library
    with session_factory() as session:
        session.add(DownloadTask(paper_id=ids["bert"], status="running"))
        session.commit()
    big = Settings(
        database_url=settings.database_url,
        pdf_dir=settings.pdf_dir,
        batch_max_items=100,
    )
    response = client_for(big).post(
        "/api/v1/downloads/batch",
        json={
            "paper_ids": [
                ids["attention"],
                ids["nature"],
                ids["bert"],
                999999,
            ]
        },
    )
    assert response.status_code == 202
    body = response.json()
    assert body["total"] == 4
    assert body["created"] == 1
    assert body["skipped"] == 3
    outcomes = {r["paper_id"]: r for r in body["results"]}
    assert outcomes[ids["attention"]]["outcome"] == "created"
    assert outcomes[ids["attention"]]["task_id"] is not None
    assert outcomes[ids["nature"]]["outcome"] == "skipped_existing_file"
    assert outcomes[ids["bert"]]["outcome"] == "skipped_active_task"
    assert outcomes[ids["bert"]]["task_id"] is not None
    assert outcomes[999999]["outcome"] == "not_found"
    assert (ids["attention"], "pending") in _tasks(session_factory)


def test_batch_by_filter_and_repeat_skips(library):
    settings, session_factory, ids = library
    client = client_for(settings)
    body = client.post(
        "/api/v1/downloads/batch",
        json={"filter": {"source": "arxiv", "has_pdf": False}},
    ).json()
    assert body["created"] == 2
    assert {r["paper_id"] for r in body["results"]} == {
        ids["attention"],
        ids["bert"],
    }
    again = client.post(
        "/api/v1/downloads/batch",
        json={"paper_ids": [ids["attention"], ids["attention"]]},
    ).json()
    # Duplicate ids collapse to one item, now skipped as active.
    assert again["total"] == 1
    assert again["results"][0]["outcome"] == "skipped_active_task"
    assert len(_tasks(session_factory)) == 2


def test_batch_done_task_without_file_recreates(library):
    settings, session_factory, ids = library
    with session_factory() as session:
        session.add(DownloadTask(paper_id=ids["attention"], status="done"))
        session.commit()
    body = client_for(settings).post(
        "/api/v1/downloads/batch", json={"paper_ids": [ids["attention"]]}
    ).json()
    assert body["results"][0]["outcome"] == "created"
    assert _tasks(session_factory) == [
        (ids["attention"], "done"),
        (ids["attention"], "pending"),
    ]


def test_batch_validation_and_limit(library):
    settings, session_factory, ids = library
    client = client_for(settings)  # batch_max_items=3 in the fixture
    assert client.post("/api/v1/downloads/batch", json={}).status_code == 422
    assert (
        client.post(
            "/api/v1/downloads/batch",
            json={"paper_ids": [ids["attention"]], "filter": {}},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/downloads/batch", json={"paper_ids": []}
        ).status_code
        == 422
    )
    over = client.post(
        "/api/v1/downloads/batch",
        json={"paper_ids": list(ids.values())},
    )
    assert over.status_code == 422
    assert "BATCH_MAX_ITEMS=3" in over.json()["detail"]
    over_filter = client.post(
        "/api/v1/downloads/batch", json={"filter": {}}
    )
    assert over_filter.status_code == 422
    # Nothing was created by the rejected batches.
    assert _tasks(session_factory) == []
    empty = client.post(
        "/api/v1/downloads/batch",
        json={"filter": {"q": "no such title"}},
    )
    assert empty.status_code == 202
    assert empty.json() == {"total": 0, "created": 0, "skipped": 0, "results": []}


def test_bibtex_escaping_and_fields():
    rows = [
        {
            "id": 1,
            "title": "R&D at 100%: {Braces} $5 #tag under_score ~tilde ^caret",
            "authors": ["Jane Doe", "Smith, John"],
            "year": 2024,
            "doi": "10.1000/xyz_1",
            "arxiv_id": "2401.00001",
            "pdf_url": "https://arxiv.org/pdf/2401.00001",
            "abstract": "Line one.\nLine   two.",
            "sources": ["arxiv"],
            "has_pdf": False,
        }
    ]
    out = render_bibtex(rows)
    assert out.startswith("@misc{doe2024braces,")
    assert r"title = {R\&D at 100\%: \{Braces\} \$5 \#tag under\_score" in out
    assert r"\textasciitilde{}tilde \textasciicircum{}caret" in out
    assert "author = {Jane Doe and Smith, John}" in out
    assert "year = {2024}" in out
    assert r"doi = {10.1000/xyz\_1}" in out
    assert "eprint = {2401.00001}" in out
    assert "archivePrefix = {arXiv}" in out
    assert "abstract = {Line one. Line two.}" in out


def test_bibtex_missing_fields_omitted_and_entry_type():
    sparse = {"id": 2, "title": "Only a Title", "authors": [], "sources": []}
    out = render_bibtex([sparse])
    assert out.startswith("@misc{anonndonly,")
    for absent in ("author", "year", "doi", "eprint", "url", "abstract"):
        assert absent not in out
    assert bibtex_entry_type(sparse) == "misc"
    with_journal = dict(sparse, journal="Nature")
    assert bibtex_entry_type(with_journal) == "article"
    assert "journal = {Nature}" in render_bibtex([with_journal])
    assert render_bibtex([]) == ""


def test_bibtex_citekey_collision_suffixes():
    row = {
        "title": "Attention Mechanisms Survey",
        "authors": ["Ashish Vaswani"],
        "year": 2017,
        "sources": ["arxiv"],
    }
    out = render_bibtex([dict(row, id=1), dict(row, id=2), dict(row, id=3)])
    assert "@misc{vaswani2017attention," in out
    assert "@misc{vaswani2017attentionb," in out
    assert "@misc{vaswani2017attentionc," in out
    # Accented names fold to ASCII in the key (ł has no decomposition
    # and drops out).
    accented = render_bibtex(
        [{"title": "Étude", "authors": ["Marie Curie-Skłodowska"], "year": 1903}]
    )
    assert "@misc{curieskodowska1903etude," in accented


def test_csv_fields_quoting_and_empty():
    rows = [
        {
            "id": 1,
            "title": 'Title, with "quotes"',
            "authors": ["Jane Doe", "John Smith"],
            "year": 2024,
            "doi": "10.1000/xyz",
            "arxiv_id": None,
            "sources": ["arxiv", "crossref"],
            "pdf_url": None,
            "has_pdf": True,
        },
        {"id": 2, "title": "Sparse", "authors": [], "sources": []},
    ]
    lines = render_csv(rows).splitlines()
    assert lines[0] == "id,title,authors,year,doi,arxiv_id,sources,pdf_url,has_pdf"
    assert lines[1] == (
        '1,"Title, with ""quotes""",Jane Doe; John Smith,2024,'
        "10.1000/xyz,,arxiv;crossref,,true"
    )
    assert lines[2] == "2,Sparse,,,,,,,false"


def test_export_endpoint_filter_and_download_headers(library):
    settings, _, ids = library
    client = client_for(settings)

    bib = client.get(
        "/api/v1/export", params={"format": "bibtex", "source": "arxiv"}
    )
    assert bib.status_code == 200
    assert bib.headers["content-type"].startswith("application/x-bibtex")
    assert 'filename="paperhub-export.bib"' in bib.headers[
        "content-disposition"
    ]
    text = bib.content.decode("utf-8")
    assert text.count("@misc{") == 2
    assert "@misc{vaswani2017attention," in text
    assert "thermometry" not in text  # crossref-only paper filtered out

    csv_response = client.get(
        "/api/v1/export", params={"format": "csv", "has_pdf": True}
    )
    assert csv_response.headers["content-type"].startswith("text/csv")
    assert 'filename="paperhub-export.csv"' in csv_response.headers[
        "content-disposition"
    ]
    lines = csv_response.content.decode("utf-8").splitlines()
    assert len(lines) == 2  # header plus the one paper with a file
    assert lines[1].startswith(f"{ids['nature']},")
    assert lines[1].endswith(",true")

    assert (
        client.get("/api/v1/export", params={"format": "ris"}).status_code
        == 422
    )
    assert client.get("/api/v1/export").status_code == 422
