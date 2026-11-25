import json

import pytest
from django.contrib.staticfiles import finders

pytestmark = pytest.mark.django_db


def test_manifest_describes_an_installable_app(client):
    response = client.get("/manifest.webmanifest")
    assert response.status_code == 200
    assert response["Content-Type"].startswith("application/manifest+json")
    manifest = json.loads(response.content)
    assert manifest["start_url"] == "/"
    assert manifest["scope"] == "/"
    assert manifest["display"] == "standalone"
    assert manifest["orientation"] == "any"
    sizes = {icon["sizes"] for icon in manifest["icons"]}
    assert {"192x192", "512x512"} <= sizes
    assert any(icon.get("purpose") == "maskable" for icon in manifest["icons"])
    for icon in manifest["icons"]:
        path = icon["src"].split("?")[0].removeprefix("/static/")
        assert finders.find(path), icon["src"]


def test_service_worker_caches_static_files_only(client):
    response = client.get("/sw.js")
    assert response.status_code == 200
    assert response["Content-Type"].startswith("text/javascript")
    assert "no-cache" in response["Cache-Control"]
    js = response.content.decode()
    assert "/static/css/app.css" in js
    assert "/static/vendor/htmx.min.js" in js
    assert 'const STATIC_PREFIX = "/static/"' in js
    assert "latitude-static-" in js


def test_cache_name_changes_when_a_static_file_changes(client, monkeypatch):
    from config import views

    first = client.get("/sw.js").content.decode()
    monkeypatch.setattr(views, "asset", lambda path: f"/static/{path}?v=changed")
    second = client.get("/sw.js").content.decode()

    def cache_name(js):
        return js.split('const CACHE = "')[1].split('"')[0]

    assert cache_name(first) != cache_name(second)


def test_tablet_pages_link_the_manifest_and_register_the_worker(tablet_client):
    html = tablet_client.get("/").content.decode()
    assert '<link rel="manifest" href="/manifest.webmanifest">' in html
    assert 'serviceWorker.register("/sw.js")' in html
