import pytest
from django.urls import reverse

from apps.briefing.models import BriefingOverride

pytestmark = pytest.mark.django_db


@pytest.fixture
def request_override(make_trip, tablet_client):
    """A trip whose first document is Expired with an override requested from the tablet."""
    trip = make_trip()
    doc = trip.briefing.items[0]["doc"]
    tablet_client.post(reverse("briefing-mark", args=[trip.pk]), {"doc": doc, "mark": "expired"})
    tablet_client.post(
        reverse("briefing-override", args=[trip.pk, doc]), {"reason": "Disc to follow"}
    )
    return trip, doc, BriefingOverride.objects.get()


@pytest.fixture
def manager_client(client, manager):
    client.force_login(manager)
    return client


def test_approvals_needs_login(client):
    assert client.get(reverse("dashboard:approvals")).status_code == 302


def test_queue_lists_the_request_and_the_tab_shows_a_count(manager_client, request_override):
    _, _, override = request_override
    page = manager_client.get(reverse("dashboard:approvals")).content.decode()
    assert "Briefing override" in page and "Disc to follow" in page
    assert f"/dashboard/approvals/overrides/{override.pk}/" in page
    assert 'id="approvals-badge"' in page and ">1</span>" in page
    badge = manager_client.get(reverse("dashboard:approvals_badge")).content.decode()
    assert ">1</span>" in badge


def test_empty_queue_has_no_badge_count(manager_client, db):
    assert "Nothing waiting" in manager_client.get(reverse("dashboard:approvals")).content.decode()
    assert (
        ">0</span>" not in manager_client.get(reverse("dashboard:approvals_badge")).content.decode()
    )


def test_manager_approves_with_pin(manager_client, manager, tablet_client, request_override):
    trip, _, override = request_override
    url = reverse("dashboard:override_decide", args=[override.pk])
    wrong = manager_client.post(url, {"action": "approve", "pin": "9999"})
    assert "Wrong PIN" in wrong.content.decode()
    override.refresh_from_db()
    assert override.status == "pending"

    response = manager_client.post(url, {"action": "approve", "pin": "1234"})
    assert response.status_code == 302
    override.refresh_from_db()
    assert override.status == "approved" and override.decided_by == manager
    assert override.decided_at is not None
    page = tablet_client.get(reverse("briefing", args=[trip.pk])).content.decode()
    assert "Override approved by" in page and "override approved" in page
    assert BriefingOverride.open_requests() == []


def test_five_wrong_pins_lock_the_manager(manager_client, request_override):
    _, _, override = request_override
    url = reverse("dashboard:override_decide", args=[override.pk])
    for _ in range(5):
        response = manager_client.post(url, {"action": "approve", "pin": "0000"})
    assert "PIN locked" in response.content.decode()
    assert (
        "PIN locked"
        in manager_client.post(url, {"action": "approve", "pin": "1234"}).content.decode()
    )
    override.refresh_from_db()
    assert override.status == "pending"


def test_send_back_needs_a_reason_and_officer_can_ask_again(
    manager_client, tablet_client, request_override
):
    trip, doc, override = request_override
    url = reverse("dashboard:override_decide", args=[override.pk])
    assert (
        "Give a reason"
        in manager_client.post(url, {"action": "send_back", "note": " "}).content.decode()
    )
    manager_client.post(url, {"action": "send_back", "note": "Bring the disc first"})
    override.refresh_from_db()
    assert override.status == "refused" and override.decision_note == "Bring the disc first"
    page = tablet_client.get(reverse("briefing", args=[trip.pk])).content.decode()
    assert "Sent back: Bring the disc first" in page and "Request override" in page
    # A new request is allowed after a send back, but not while one is open
    ask = reverse("briefing-override", args=[trip.pk, doc])
    tablet_client.post(ask, {"reason": "Disc brought"})
    assert BriefingOverride.objects.filter(status="pending").count() == 1
    assert tablet_client.post(ask, {"reason": "again"}).status_code == 404


def test_only_the_ops_manager_can_decide(client, officer, request_override):
    _, _, override = request_override
    client.force_login(officer)
    assert (
        "Only the ops manager"
        in client.get(reverse("dashboard:override", args=[override.pk])).content.decode()
    )
    response = client.post(
        reverse("dashboard:override_decide", args=[override.pk]),
        {"action": "approve", "pin": "1234"},
    )
    assert response.status_code == 403
    override.refresh_from_db()
    assert override.status == "pending"


def test_request_drops_out_when_the_item_is_re_marked(
    manager_client, tablet_client, request_override
):
    trip, doc, override = request_override
    tablet_client.post(reverse("briefing-mark", args=[trip.pk]), {"doc": doc, "mark": "valid"})
    assert BriefingOverride.open_requests() == []
    response = manager_client.post(
        reverse("dashboard:override_decide", args=[override.pk]),
        {"action": "approve", "pin": "1234"},
    )
    assert response.status_code == 409
    override.refresh_from_db()
    assert override.status == "pending"
