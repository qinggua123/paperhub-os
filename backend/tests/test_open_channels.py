"""Open-platform whitelist, URL rules, and the Paperdl slot."""
from pathlib import Path

from app.adapters.open_channels import (
    OPEN_DOWNLOAD_PLATFORMS,
    platform_for_url,
    resolve_candidate_url,
)
from app.adapters.paperdl_slot import PAPERDL_ALLOWED_PLATFORMS, PaperdlSlotAdapter
from app.adapters.registry import SourceRegistry
from app.config import Settings

EXPECTED = {"arxiv", "openreview", "acl", "biorxiv", "medrxiv", "pmlr", "pmc"}


def test_whitelist_is_exactly_the_seven_open_platforms():
    assert set(OPEN_DOWNLOAD_PLATFORMS) == EXPECTED
    assert set(PAPERDL_ALLOWED_PLATFORMS) == EXPECTED
    forbidden = ["sci" + "hub", "baidu" + "wenku"]
    haystack = " ".join(
        list(OPEN_DOWNLOAD_PLATFORMS)
        + [host for hosts in OPEN_DOWNLOAD_PLATFORMS.values() for host in hosts]
    ).lower()
    for needle in forbidden:
        assert needle not in haystack


def test_platform_for_url_rejects_lookalike_hosts():
    assert platform_for_url("https://arxiv.org/pdf/1706.03762") == "arxiv"
    assert platform_for_url("https://export.arxiv.org/pdf/1706.03762") == "arxiv"
    assert platform_for_url("https://arxiv.org.evil.example/pdf/x") is None
    assert platform_for_url("https://evil-arxiv.org/pdf/x") is None
    assert platform_for_url("https://www.nature.com/articles/x.pdf") is None
    assert platform_for_url("file:///etc/passwd") is None
    assert platform_for_url(None) is None


def test_resolve_candidate_url_order_and_rules():
    # Whitelisted pdf_url wins.
    assert resolve_candidate_url(
        "https://arxiv.org/pdf/1706.03762v7", "1706.03762", None, None
    ) == ("https://arxiv.org/pdf/1706.03762v7", "arxiv")
    # Non-whitelisted pdf_url is skipped in favour of the arXiv direct link.
    assert resolve_candidate_url(
        "https://publisher.example/paper.pdf", "1706.03762", None, None
    ) == ("https://arxiv.org/pdf/1706.03762", "arxiv")
    # arXiv DOI maps to the direct link.
    assert resolve_candidate_url(None, None, "10.48550/arXiv.1706.03762", None) == (
        "https://arxiv.org/pdf/1706.03762",
        "arxiv",
    )
    # Landing page transforms for the other open platforms.
    assert resolve_candidate_url(
        None, None, None, "https://aclanthology.org/2023.acl-long.1/"
    ) == ("https://aclanthology.org/2023.acl-long.1.pdf", "acl")
    assert resolve_candidate_url(
        None, None, None, "https://openreview.net/forum?id=abc123"
    ) == ("https://openreview.net/pdf?id=abc123", "openreview")
    assert resolve_candidate_url(
        None, None, None, "https://www.biorxiv.org/content/10.1101/2024.01.01.123456v1"
    ) == (
        "https://www.biorxiv.org/content/10.1101/2024.01.01.123456v1.full.pdf",
        "biorxiv",
    )
    assert resolve_candidate_url(
        None, None, None, "https://proceedings.mlr.press/v119/author20a.html"
    ) == ("https://proceedings.mlr.press/v119/author20a/author20a.pdf", "pmlr")
    assert resolve_candidate_url(
        None, None, None, "https://pmc.ncbi.nlm.nih.gov/articles/PMC1234567/"
    ) == ("https://pmc.ncbi.nlm.nih.gov/articles/PMC1234567/pdf/", "pmc")
    # Nothing whitelisted: no candidate.
    assert resolve_candidate_url(
        "https://publisher.example/paper.pdf", None, "10.1038/nature12373", None
    ) is None


def test_paperdl_slot_reports_disabled_honestly():
    status = PaperdlSlotAdapter(Settings()).status()
    assert status.name == "paperdl"
    assert status.enabled is False
    assert status.status in ("disabled", "not_implemented")
    registry_status = {s.name: s for s in SourceRegistry(Settings()).statuses()}
    assert registry_status["paperdl"].enabled is False


def test_paperdl_not_in_requirements_and_no_forbidden_references():
    backend = Path(__file__).resolve().parents[1]
    requirements = (backend / "requirements.txt").read_text(encoding="utf-8")
    assert "paperdl" not in requirements.lower()
    forbidden = ["sci" + "hub", "baidu" + "wenku", "百度" + "文库"]
    for path in (backend / "app").rglob("*.py"):
        text = path.read_text(encoding="utf-8").lower()
        for needle in forbidden:
            assert needle not in text, f"{needle} referenced in {path}"
