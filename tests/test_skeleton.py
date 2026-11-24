import pytest
from django.contrib.auth import get_user_model

from config.settings import base


@pytest.mark.django_db
def test_health_is_public_and_reports_db(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "db": "ok"}


@pytest.mark.django_db
def test_pdf_test_requires_staff(client):
    response = client.get("/pdf-test/")
    assert response.status_code == 302
    assert "/admin/login/" in response["Location"]


@pytest.mark.django_db
def test_pdf_test_renders_pdf_for_staff(client):
    user = get_user_model().objects.create_user("staff", password="x", is_staff=True)
    client.force_login(user)
    response = client.get("/pdf-test/")
    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    assert response.content.startswith(b"%PDF")


@pytest.mark.django_db
def test_tablet_home_loads_assets_and_csrf_header(tablet_client):
    html = tablet_client.get("/").content.decode()
    assert "css/app.css" in html
    assert "vendor/htmx.min.js" in html
    assert "vendor/alpine.min.js" in html
    assert "X-CSRFToken" in html
    assert 'id="modal"' in html  # sign-off modals swap into this


@pytest.mark.django_db
def test_dashboard_home_loads_assets_and_csrf_header(dashboard_client):
    html = dashboard_client.get("/dashboard/").content.decode()
    assert "css/app.css" in html
    assert "vendor/htmx.min.js" in html
    assert "X-CSRFToken" in html
    assert 'id="ping-result"' in html


@pytest.mark.django_db
def test_tablet_layout_follows_the_screen_in_both_orientations(tablet_client):
    html = tablet_client.get("/").content.decode()
    # Device-width, so landscape (1280) is as designed and portrait is not zoomed out;
    # no fixed 800px-tall box that would cut the page off when the tablet is rotated.
    assert "width=device-width" in html and "width=1280" not in html
    assert "h-[800px]" not in html and "w-[1280px]" not in html


def test_ping_returns_htmx_fragment_only(client):
    html = client.get("/_ping/").content.decode()
    assert "Server time:" in html
    assert "<html" not in html


def test_core_settings():
    assert base.AUTH_USER_MODEL == "accounts.User"
    assert base.TIME_ZONE == "Africa/Lusaka"
    assert base.USE_TZ is True
    assert base.PASSWORD_HASHERS[0].endswith("Argon2PasswordHasher")


def test_asset_urls_carry_the_file_modified_time():
    # Versioned, so a tablet never keeps a stale copy after a rebuild. Uses a committed file: the
    # built stylesheet (static/css/app.css) is not in git, so it does not exist on the CI runner.
    from apps.dashboard.templatetags.assets import asset

    assert "vendor/htmx.min.js?v=" in asset("vendor/htmx.min.js")
    assert asset("css/does-not-exist.css").endswith("css/does-not-exist.css")
