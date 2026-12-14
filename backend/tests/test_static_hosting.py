"""Static frontend hosting: SPA fallback without touching the API."""
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def _client(tmp_path, dist):
    settings = Settings(
        database_url=f"sqlite:///{tmp_path}/test.db",
        contact_email="",
        frontend_dist=str(dist),
    )
    return TestClient(create_app(settings))


def _make_dist(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text(
        "<!doctype html><title>PaperHub</title><div id=app></div>",
        encoding="utf-8",
    )
    (dist / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    return dist


def test_root_and_unknown_route_serve_index(tmp_path):
    client = _client(tmp_path, _make_dist(tmp_path))
    for path in ("/", "/library", "/some/deep/route"):
        response = client.get(path)
        assert response.status_code == 200
        assert "text/html" in response.headers["content-type"]
        assert "PaperHub" in response.text


def test_assets_served(tmp_path):
    client = _client(tmp_path, _make_dist(tmp_path))
    response = client.get("/assets/app.js")
    assert response.status_code == 200
    assert "console.log" in response.text


def test_api_and_health_unaffected(tmp_path):
    client = _client(tmp_path, _make_dist(tmp_path))
    assert client.get("/health").json()["status"] == "ok"
    sources = client.get("/api/v1/sources")
    assert sources.status_code == 200
    assert sources.json()["sources"]


def test_unknown_api_path_stays_404_json(tmp_path):
    client = _client(tmp_path, _make_dist(tmp_path))
    response = client.get("/api/v1/nope")
    assert response.status_code == 404
    assert "text/html" not in response.headers["content-type"]


def test_path_traversal_not_served(tmp_path):
    client = _client(tmp_path, _make_dist(tmp_path))
    (tmp_path / "secret.txt").write_text("secret", encoding="utf-8")
    response = client.get("/../secret.txt")
    assert "secret" not in response.text


def test_no_dist_means_api_only(tmp_path):
    client = _client(tmp_path, tmp_path / "missing-dist")
    assert client.get("/").status_code == 404
    assert client.get("/health").json()["status"] == "ok"
    assert client.get("/api/v1/sources").status_code == 200
