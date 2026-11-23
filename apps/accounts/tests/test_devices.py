from datetime import timedelta

import pytest
from django.test import Client
from django.utils import timezone

from apps.accounts import devices
from apps.accounts.decorators import tablet_required
from apps.accounts.models import Tablet

pytestmark = pytest.mark.django_db


def test_home_needs_a_registered_tablet(client):
    response = client.get("/")
    assert response.status_code == 302
    assert response["Location"] == "/tablet/enrol/"


def test_registered_tablet_is_recognised_and_shown_in_the_header(tablet_client):
    response = tablet_client.get("/")
    assert response.status_code == 200
    assert "Ops desk tablet · TAB-01" in response.content.decode()


def test_enrolment_sets_a_long_lived_cookie_and_the_code_is_single_use(client):
    tablet, code = devices.create_tablet("TAB-02", "Ops desk tablet")
    response = client.post("/tablet/enrol/", {"code": code.lower()})
    assert response.status_code == 302
    cookie = response.cookies[devices.COOKIE]
    assert cookie["httponly"] and cookie["max-age"] >= 60 * 60 * 24 * 365
    assert client.get("/").status_code == 200

    other = Client().post("/tablet/enrol/", {"code": code})
    assert other.status_code == 200
    assert "Code not recognised" in other.content.decode()
    assert devices.COOKIE not in other.cookies


def test_wrong_and_expired_codes_are_refused(client):
    tablet, code = devices.create_tablet("TAB-03")
    assert devices.enrol("WRONGCODE") is None
    Tablet.objects.filter(pk=tablet.pk).update(
        enrolment_expires_at=timezone.now() - timedelta(minutes=1)
    )
    assert devices.enrol(code) is None


def test_token_and_code_are_stored_hashed(tablet):
    tablet.refresh_from_db()
    assert tablet.token not in (tablet.token_hash, tablet.enrolment_code_hash)
    assert tablet.enrolment_code_hash == ""


def test_revoked_tablet_is_sent_back_to_enrol(tablet, tablet_client):
    Tablet.objects.filter(pk=tablet.pk).update(revoked_at=timezone.now())
    assert tablet_client.get("/").status_code == 302


def test_unknown_cookie_is_ignored(client):
    client.cookies[devices.COOKIE] = "garbage"
    assert client.get("/").status_code == 302


def test_last_seen_is_recorded(tablet, tablet_client):
    tablet_client.get("/")
    tablet.refresh_from_db()
    assert tablet.last_seen_at is not None


def test_htmx_requests_without_a_tablet_get_a_redirect_header(rf):
    @tablet_required
    def view(request):
        raise AssertionError("must not run")

    request = rf.get("/x", HTTP_HX_REQUEST="true")
    request.tablet = None
    response = view(request)
    assert response.status_code == 401
    assert response["HX-Redirect"] == "/tablet/enrol/"
