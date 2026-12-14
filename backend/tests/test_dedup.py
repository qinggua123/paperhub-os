from app.schemas import PaperRecord
from app.services.dedup import dedup, normalize_doi, normalize_title


def test_normalize_doi_strips_prefix_and_case():
    assert normalize_doi("https://doi.org/10.1038/Nature12373") == "10.1038/nature12373"
    assert normalize_doi("doi:10.1000/XYZ") == "10.1000/xyz"
    assert normalize_doi(None) is None
    assert normalize_doi("") is None


def test_normalize_title_ignores_case_and_punctuation():
    a = normalize_title("Attention Is All You Need")
    b = normalize_title("attention is all you need!")
    assert a == b == "attention is all you need"


def test_dedup_merges_same_doi_across_sources():
    crossref = PaperRecord(
        title="Nanometre-scale thermometry in a living cell",
        authors=["Georg Kucsko"],
        doi="10.1038/nature12373",
        source="crossref",
        year=2013,
    )
    unpaywall = PaperRecord(
        title="Nanometre-scale thermometry in a living cell",
        doi="https://doi.org/10.1038/nature12373",
        source="unpaywall",
        is_open_access=True,
        pdf_url="https://arxiv.org/pdf/1304.1068",
    )
    merged = dedup([crossref, unpaywall])
    assert len(merged) == 1
    record = merged[0]
    assert record.sources == ["crossref", "unpaywall"]
    assert record.pdf_url == "https://arxiv.org/pdf/1304.1068"
    assert record.is_open_access is True
    assert record.download_status == "pending"
    assert record.year == 2013


def test_dedup_merges_by_title_when_doi_missing_on_one_side():
    arxiv = PaperRecord(
        title="Attention Is All You Need",
        arxiv_id="1706.03762",
        source="arxiv",
        pdf_url="https://arxiv.org/pdf/1706.03762",
    )
    crossref = PaperRecord(
        title="Attention is all you need",
        doi="10.48550/arxiv.1706.03762",
        source="crossref",
    )
    merged = dedup([arxiv, crossref])
    assert len(merged) == 1
    assert merged[0].arxiv_id == "1706.03762"
    assert merged[0].doi == "10.48550/arxiv.1706.03762"
    assert set(merged[0].sources) == {"arxiv", "crossref"}


def test_dedup_keeps_distinct_papers():
    records = [
        PaperRecord(title="Paper One", doi="10.1000/one", source="crossref"),
        PaperRecord(title="Paper Two", doi="10.1000/two", source="crossref"),
    ]
    assert len(dedup(records)) == 2
