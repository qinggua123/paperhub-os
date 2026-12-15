"""Config slots and source-status honesty."""
from app.adapters.registry import SourceRegistry
from app.config import Settings


def test_settings_defaults_have_all_key_slots_empty():
    settings = Settings()
    assert settings.contact_email == ""
    assert settings.openalex_api_key == ""
    assert settings.semantic_scholar_api_key == ""
    assert settings.enable_openalex is False
    assert settings.max_batch_size == 20
    assert settings.max_cache_size_mb == 5120


def test_settings_from_env(monkeypatch):
    monkeypatch.setenv("CONTACT_EMAIL", "researcher@university.edu")
    monkeypatch.setenv("OPENALEX_API_KEY", "test-key")
    monkeypatch.setenv("ENABLE_OPENALEX", "true")
    monkeypatch.setenv("DOWNLOAD_CONCURRENCY", "3")
    settings = Settings.from_env()
    assert settings.contact_email == "researcher@university.edu"
    assert settings.openalex_api_key == "test-key"
    assert settings.enable_openalex is True
    assert settings.download_concurrency == 3


def test_openalex_slot_states():
    off = SourceRegistry(Settings(enable_openalex=False))
    status = {s.name: s for s in off.statuses()}["openalex"]
    assert status.enabled is False and status.status == "disabled"

    no_key = SourceRegistry(Settings(enable_openalex=True, openalex_api_key=""))
    status = {s.name: s for s in no_key.statuses()}["openalex"]
    assert status.enabled is False
    assert "OPENALEX_API_KEY" in status.detail

    with_key = SourceRegistry(Settings(enable_openalex=True, openalex_api_key="k"))
    status = {s.name: s for s in with_key.statuses()}["openalex"]
    assert status.enabled is True
    assert status.status == "ready"
    assert "OpenAlex" in status.detail
