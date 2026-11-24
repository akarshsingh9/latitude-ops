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


def test_signed_briefing_is_locked_until_edit_is_confirmed(tablet_client, make_trip, officer, png):
    trip = make_trip()
    briefing = trip.briefing
    mark_all(briefing)
    assert not briefing.is_locked  # a draft is always editable
    engine.sign(briefing, "officer", signer_user=officer, pin="1234")
    assert not briefing.is_locked  # only the officer has signed: still a draft
    engine.sign(briefing, "driver", signature_png=png)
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

    # All trips offers the edit and asks first (in the page itself); only a POST unlocks
    home = tablet_client.get("/").content.decode()
    assert "askEdit(this)" in home and "Edit signed briefing?" in home
    unlock = reverse("briefing-unlock", args=[trip.pk])
    assert tablet_client.get(unlock).status_code == 405
    briefing.refresh_from_db()
    assert briefing.is_locked
    assert tablet_client.post(unlock)["Location"] == f"/trips/{trip.pk}/briefing/"
    briefing.refresh_from_db()
    assert not briefing.is_locked


def test_signing_again_locks_the_form_again(make_trip, officer, png):
    briefing = make_trip().briefing
    mark_all(briefing)
    engine.sign(briefing, "officer", signer_user=officer, pin="1234")
    engine.sign(briefing, "driver", signature_png=png)
    briefing.unlock()
    briefing.set_mark(briefing.items[0]["doc"], "expired")
    briefing.save()  # first change cancels the sign-offs
    briefing.refresh_from_db()
    assert briefing.version == 2 and not briefing.is_locked
    briefing.items[0]["mark"] = "valid"
    briefing.save()
    engine.sign(briefing, "officer", signer_user=officer, pin="1234")
    engine.sign(briefing, "driver", signature_png=png)
    briefing.refresh_from_db()
    assert not briefing.unlocked and briefing.is_locked


def test_unlocked_but_unchanged_is_locked_again_on_all_trips(
    tablet_client, make_trip, officer, png
):
    trip = make_trip()
    briefing = trip.briefing
    mark_all(briefing)
    engine.sign(briefing, "officer", signer_user=officer, pin="1234")
    engine.sign(briefing, "driver", signature_png=png)
    tablet_client.post(reverse("briefing-unlock", args=[trip.pk]))
    briefing.refresh_from_db()
    assert not briefing.is_locked  # unlocked: it can be edited now

    # Nothing changed; going back to All trips: the button is still there and the form is locked
    assert "askEdit(this)" in tablet_client.get("/").content.decode()  # the button
    briefing.refresh_from_db()
    assert briefing.is_locked and briefing.version == 1
    assert engine.active_signoffs(briefing).count() == 2  # the signatures were never cancelled
    page = tablet_client.get(reverse("briefing", args=[trip.pk])).content.decode()
    assert "Signed · locked" in page


def test_unlocked_and_changed_is_not_locked_again(tablet_client, make_trip, officer, png):
    trip = make_trip()
    briefing = trip.briefing
    mark_all(briefing)
    engine.sign(briefing, "officer", signer_user=officer, pin="1234")
    engine.sign(briefing, "driver", signature_png=png)
    tablet_client.post(reverse("briefing-unlock", args=[trip.pk]))
    tablet_client.post(
        reverse("briefing-mark", args=[trip.pk]),
        {"doc": briefing.items[0]["doc"], "mark": "expired"},
    )
    briefing.refresh_from_db()
    assert briefing.version == 2 and engine.active_signoffs(briefing).count() == 0
    tablet_client.get("/")  # a draft again: editable, no Edit signed button for it
    briefing.refresh_from_db()
    assert not briefing.is_locked
    assert "askEdit(this)" not in tablet_client.get("/").content.decode()


def test_drafts_are_never_locked_and_have_no_edit_signed_button(tablet_client, make_trip, officer):
    trip = make_trip()
    briefing = trip.briefing
    assert not briefing.is_locked and "askEdit(this)" not in tablet_client.get("/").content.decode()
    mark_all(briefing)
    engine.sign(briefing, "officer", signer_user=officer, pin="1234")  # officer only: still a draft
    briefing.refresh_from_db()
    assert not briefing.is_locked
    assert "askEdit(this)" not in tablet_client.get("/").content.decode()
    # ...so the marks can still be changed (this cancels the officer's signature)
    tablet_client.post(
        reverse("briefing-mark", args=[trip.pk]),
        {"doc": briefing.items[0]["doc"], "mark": "expired"},
    )
    briefing.refresh_from_db()
    assert briefing.items[0]["mark"] == "expired" and briefing.version == 2


def test_tablet_pages_are_not_cached_so_swiping_back_shows_the_current_state(
    tablet_client, make_trip
):
    trip = make_trip()
    for url in ("/", reverse("briefing", args=[trip.pk]), reverse("start-trip")):
        cache = tablet_client.get(url)["Cache-Control"]
        assert "no-store" in cache and "no-cache" in cache


def test_tablet_pages_reload_themselves_when_restored_by_swiping_back(tablet_client):
    html = tablet_client.get("/").content.decode()
    assert "pageshow" in html and "back_forward" in html and "event.persisted" in html
