import pytest
from django.urls import reverse

from apps.briefing.models import BriefingOverride
from apps.signoffs import engine
from apps.signoffs.models import SignOff
from apps.trips.models import Trip

pytestmark = pytest.mark.django_db


def mark_all(briefing, mark="valid"):
    for item in briefing.items:
        briefing.set_mark(item["doc"], mark)
    briefing.sop_explained = True
    briefing.save()


def test_briefing_page_shows_documents_without_expiry_dates(tablet_client, make_trip):
    trip = make_trip()
    page = tablet_client.get(reverse("briefing", args=[trip.pk])).content.decode()
    for name in ("White book", "Third-party insurance", "PSV licence", "Passport"):
        assert name in page
    assert "Expires" not in page


def test_marks_are_saved_and_validated(tablet_client, make_trip):
    trip = make_trip()
    briefing = trip.briefing
    doc = briefing.items[0]["doc"]
    url = reverse("briefing-mark", args=[trip.pk])
    assert tablet_client.post(url, {"doc": doc, "mark": "expired"}).status_code == 200
    briefing.refresh_from_db()
    assert briefing.items[0]["mark"] == "expired"
    assert tablet_client.post(url, {"doc": doc, "mark": "maybe"}).status_code == 400
    assert tablet_client.post(url, {"doc": 99999, "mark": "valid"}).status_code == 400


def test_officer_cannot_sign_until_everything_is_marked_and_sop_ticked(make_trip, officer):
    briefing = make_trip().briefing
    with pytest.raises(engine.SignOffRefused, match="Mark every document"):
        engine.sign(briefing, "officer", signer_user=officer, pin="1234")
    for item in briefing.items:
        briefing.set_mark(item["doc"], "na")
    briefing.save()
    with pytest.raises(engine.SignOffRefused, match="SOP"):
        engine.sign(briefing, "officer", signer_user=officer, pin="1234")
    assert not SignOff.objects.exists()


def test_officer_then_driver_sign_and_trip_moves_on(make_trip, officer, png, tablet):
    trip = make_trip()
    briefing = trip.briefing
    mark_all(briefing)
    with pytest.raises(engine.SignOffRefused, match="must sign first"):
        engine.sign(briefing, "driver", signature_png=png)
    engine.sign(briefing, "officer", signer_user=officer, pin="1234", tablet=tablet)
    trip.refresh_from_db()
    assert trip.stage == Trip.Stage.BRIEFING
    engine.sign(briefing, "driver", signature_png=png, signer_name="typed name ignored")
    trip.refresh_from_db()
    assert trip.stage == Trip.Stage.PETTY_CASH
    driver_signoff = SignOff.objects.get(step="driver")
    assert driver_signoff.signer_name == trip.driver.name  # from the trip, not typed


def test_changing_a_mark_after_signing_cancels_signoffs_and_returns_stage(
    tablet_client, make_trip, officer, png
):
    trip = make_trip()
    briefing = trip.briefing
    mark_all(briefing)
    engine.sign(briefing, "officer", signer_user=officer, pin="1234")
    engine.sign(briefing, "driver", signature_png=png)
    url, change = (
        reverse("briefing-mark", args=[trip.pk]),
        {"doc": briefing.items[0]["doc"], "mark": "expired"},
    )
    tablet_client.post(url, change)  # locked: nothing changes, nobody is asked to sign again
    briefing.refresh_from_db()
    assert briefing.version == 1 and engine.active_signoffs(briefing).count() == 2
    briefing.unlock()
    tablet_client.post(url, change)
    briefing.refresh_from_db()
    trip.refresh_from_db()
    assert briefing.version == 2
    assert engine.active_signoffs(briefing).count() == 0
    assert SignOff.objects.count() == 2  # old sign-offs kept, only cancelled
    assert trip.stage == Trip.Stage.BRIEFING


def test_signature_modal_posts_a_driver_signature(tablet_client, make_trip, officer, png):
    import base64

    trip = make_trip()
    briefing = trip.briefing
    mark_all(briefing)
    engine.sign(briefing, "officer", signer_user=officer, pin="1234")
    url = reverse("signature-modal", args=["briefing", briefing.pk, "driver"])
    assert tablet_client.get(url).status_code == 200
    empty = tablet_client.post(url, {"signature": ""})
    assert "signature is missing" in empty.content.decode()
    data_url = "data:image/png;base64," + base64.b64encode(png).decode()
    response = tablet_client.post(url, {"signature": data_url})
    assert response["HX-Trigger"] == "signoff-done"
    assert SignOff.objects.filter(step="driver").exists()


def test_signature_modal_is_tablet_only(client, make_trip):
    briefing = make_trip().briefing
    url = reverse("signature-modal", args=["briefing", briefing.pk, "driver"])
    assert client.get(url).status_code == 403


def test_override_request_is_recorded_and_shown(tablet_client, make_trip):
    trip = make_trip()
    briefing = trip.briefing
    doc = briefing.items[3]["doc"]
    url = reverse("briefing-override", args=[trip.pk, doc])
    assert tablet_client.get(url).status_code == 404  # only for Expired items
    tablet_client.post(reverse("briefing-mark", args=[trip.pk]), {"doc": doc, "mark": "expired"})
    assert "Request override" in tablet_client.get(url).content.decode()
    assert "Give a reason" in tablet_client.post(url, {"reason": " "}).content.decode()
    response = tablet_client.post(url, {"reason": "Renewal paid, disc to follow"})
    page = response.content.decode()
    override = BriefingOverride.objects.get()
    assert override.status == "pending" and override.tablet is not None
    assert "override pending" in page and "Renewal paid" in page


def test_signed_briefing_is_locked_until_edit_is_confirmed(tablet_client, make_trip, officer):
    trip = make_trip()
    briefing = trip.briefing
    mark_all(briefing)
    assert not briefing.is_locked  # a draft is always editable
    engine.sign(briefing, "officer", signer_user=officer, pin="1234")
    page = tablet_client.get(reverse("briefing", args=[trip.pk])).content.decode()
    assert "Signed · locked" in page and "Edit trip details" not in page
    for name, data in (
        ("briefing-details", {"sop_changed": "1"}),
        ("briefing-override", None),
    ):
        url = reverse(name, args=[trip.pk] + ([briefing.items[0]["doc"]] if data is None else []))
        response = tablet_client.post(url, data or {})
        assert response.status_code in (200, 404)
    briefing.refresh_from_db()
    assert briefing.sop_explained and briefing.version == 1

    # All trips offers the edit; the modal asks first, only a POST unlocks
    assert "Edit signed form" in tablet_client.get("/").content.decode()
    unlock = reverse("briefing-unlock", args=[trip.pk])
    assert "Edit signed briefing?" in tablet_client.get(unlock).content.decode()
    briefing.refresh_from_db()
    assert briefing.is_locked
    assert tablet_client.post(unlock)["HX-Redirect"] == f"/trips/{trip.pk}/briefing/"
    briefing.refresh_from_db()
    assert not briefing.is_locked


def test_signing_again_locks_the_form_again(make_trip, officer):
    briefing = make_trip().briefing
    mark_all(briefing)
    engine.sign(briefing, "officer", signer_user=officer, pin="1234")
    briefing.unlock()
    briefing.set_mark(briefing.items[0]["doc"], "expired")
    briefing.save()  # first change cancels the sign-offs
    briefing.refresh_from_db()
    assert briefing.version == 2 and not briefing.is_locked
    briefing.items[0]["mark"] = "valid"
    briefing.save()
    engine.sign(briefing, "officer", signer_user=officer, pin="1234")
    briefing.refresh_from_db()
    assert not briefing.unlocked and briefing.is_locked
