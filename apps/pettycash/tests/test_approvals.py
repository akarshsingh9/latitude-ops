import pytest
from django.urls import reverse

from apps.signoffs import engine

pytestmark = pytest.mark.django_db


@pytest.fixture
def prepared(voucher, officer):
    engine.sign(voucher, "prepared", signer_user=officer, pin="1234")
    return voucher


@pytest.fixture
def manager_client(client, manager):
    client.force_login(manager)
    return client


def decide(client, voucher, **data):
    return client.post(reverse("dashboard:voucher_decide", args=[voucher.pk]), data)


def test_queue_lists_the_voucher_and_the_badge_counts_it(manager_client, prepared):
    page = manager_client.get(reverse("dashboard:approvals")).content.decode()
    assert "Petty cash" in page and prepared.trip.manifest_no in page
    assert reverse("dashboard:voucher", args=[prepared.pk]) in page
    assert ">1</span>" in manager_client.get(reverse("dashboard:approvals_badge")).content.decode()


def test_an_unprepared_voucher_is_not_in_the_queue(manager_client, voucher):
    assert "Nothing waiting" in manager_client.get(reverse("dashboard:approvals")).content.decode()


def test_detail_shows_lines_payout_and_signoffs(manager_client, prepared):
    page = manager_client.get(reverse("dashboard:voucher", args=[prepared.pk])).content.decode()
    for text in ("Road tolls", "1,037.00", "1,640.00", "725", "2,365", "Prepared"):
        assert text in page
    assert "Fuel top-up" not in page  # unticked lines are not on the voucher


def test_manager_approves_with_pin(manager_client, prepared):
    response = decide(manager_client, prepared, action="approve", pin="1234")
    assert response.status_code == 302
    assert engine.next_step(prepared).name == "paid_driver"


def test_wrong_pin_does_not_approve(manager_client, prepared):
    response = decide(manager_client, prepared, action="approve", pin="9999")
    assert response.status_code == 400 and "Wrong PIN" in response.content.decode()
    assert engine.next_step(prepared).name == "approved"


def test_preparer_cannot_approve_on_the_dashboard(client, prepared, officer):  # acceptance test 6
    client.force_login(officer)
    response = decide(client, prepared, action="approve", pin="1234")
    assert response.status_code == 403
    assert engine.next_step(prepared).name == "approved"


def test_only_the_manager_sees_the_buttons(client, prepared, dashboard_user):
    client.force_login(dashboard_user)
    page = client.get(reverse("dashboard:voucher", args=[prepared.pk])).content.decode()
    assert "Only the ops manager" in page and 'name="pin"' not in page


def test_send_back_needs_a_reason_and_returns_it_to_the_officer(manager_client, prepared):
    assert decide(manager_client, prepared, action="send_back", note="").status_code == 400
    assert engine.next_step(prepared).name == "approved"
    decide(manager_client, prepared, action="send_back", note="parking should be 3 days")
    prepared.refresh_from_db()
    assert engine.next_step(prepared).name == "prepared"
    assert prepared.sent_back_reason == "parking should be 3 days"
    assert "Nothing waiting" in manager_client.get(reverse("dashboard:approvals")).content.decode()


def test_deciding_twice_is_refused(manager_client, prepared):
    decide(manager_client, prepared, action="approve", pin="1234")
    assert decide(manager_client, prepared, action="approve", pin="1234").status_code == 409


def test_done_tab_lists_approved_vouchers(manager_client, prepared):
    decide(manager_client, prepared, action="approve", pin="1234")
    page = manager_client.get(reverse("dashboard:approvals") + "?tab=done").content.decode()
    assert "Approved by" in page and prepared.trip.manifest_no in page


def test_detail_marks_new_and_optional_lines(manager_client, voucher, officer):
    from apps.pettycash import services

    optional = voucher.lines.get(name="Health fee")
    services.update_line(voucher, optional.pk, included=True)
    services.add_line(voucher, "Tyre repair", "ZMW", "80")
    engine.sign(voucher, "prepared", signer_user=officer, pin="1234")
    page = manager_client.get(reverse("dashboard:voucher", args=[voucher.pk])).content.decode()
    assert page.count("New line") == 1 and page.count("Optional, ticked") == 1
    assert "Road tolls" in page
