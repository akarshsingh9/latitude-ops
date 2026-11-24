import pytest
from django.urls import reverse

from apps.signoffs import engine

pytestmark = pytest.mark.django_db


def url(voucher, step):
    return reverse("signoff-modal", args=[voucher.FORM_TYPE, voucher.pk, step])


def test_modal_needs_a_tablet_or_a_login(client, voucher):
    assert client.get(url(voucher, "prepared")).status_code == 403


def test_modal_lists_only_eligible_signers(tablet_client, voucher, officer, manager, make_user):
    make_user("nopin", pin=None)
    make_user("nospecimen", specimen=False)
    html = tablet_client.get(url(voucher, "prepared")).content.decode()
    assert "Sign as preparer" in html
    assert f'value="{officer.pk}"' in html
    assert f'value="{manager.pk}"' not in html
    assert "Nopin" not in html and "Nospecimen" not in html
    assert "USD 1037.00" in html  # summary card


def test_wrong_pin_shows_tries_left_and_keeps_the_modal(tablet_client, voucher, officer):
    response = tablet_client.post(url(voucher, "prepared"), {"signer": officer.pk, "pin": "0000"})
    html = response.content.decode()
    assert response.status_code == 200
    assert "Wrong PIN" in html and "4 tries left" in html
    assert "HX-Trigger" not in response
    assert engine.active_signoffs(voucher).count() == 0


def test_correct_pin_signs_and_closes_the_modal(tablet_client, tablet, voucher, officer):
    response = tablet_client.post(url(voucher, "prepared"), {"signer": officer.pk, "pin": "1234"})
    assert response.status_code == 200
    assert response.content == b""
    assert response["HX-Trigger"] == "signoff-done"
    so = engine.active_signoffs(voucher).get()
    assert so.tablet == tablet
    assert so.device_label == "Ops desk tablet · TAB-01"


def test_tablet_cannot_sign_as_someone_with_the_wrong_role(tablet_client, voucher, manager):
    response = tablet_client.post(url(voucher, "prepared"), {"signer": manager.pk, "pin": "1234"})
    assert engine.active_signoffs(voucher).count() == 0
    assert "Choose who is signing" in response.content.decode()


def test_dashboard_manager_signs_as_themselves(client, voucher, officer, manager):
    engine.sign(voucher, "prepared", signer_user=officer, pin="1234")
    client.force_login(manager)
    html = client.get(url(voucher, "approved")).content.decode()
    assert "Mwansa Test" in html and "<select" not in html
    # A posted "signer" field is ignored: the logged-in user is the signer.
    response = client.post(url(voucher, "approved"), {"signer": officer.pk, "pin": "1234"})
    assert response["HX-Trigger"] == "signoff-done"
    so = engine.active_signoffs(voucher).get(step="approved")
    assert so.signer_user == manager and so.device_label == "Dashboard"


def test_modal_is_not_offered_for_signature_steps(tablet_client, voucher):
    assert tablet_client.get(url(voucher, "paid_driver")).status_code == 404


def test_unknown_form_or_step_is_404(tablet_client, voucher):
    assert tablet_client.get(url(voucher, "nope")).status_code == 404
    bad = reverse("signoff-modal", args=["nothing", 1, "prepared"])
    assert tablet_client.get(bad).status_code == 404


def test_tablet_still_picks_a_signer_when_the_browser_is_logged_in_to_the_dashboard(
    tablet_client, voucher, officer, manager
):
    tablet_client.force_login(manager)  # same browser: device cookie + dashboard session
    html = tablet_client.get(url(voucher, "prepared")).content.decode()
    assert "<select" in html and f'value="{officer.pk}"' in html
    response = tablet_client.post(url(voucher, "prepared"), {"signer": officer.pk, "pin": "1234"})
    assert response["HX-Trigger"] == "signoff-done"
    so = engine.active_signoffs(voucher).get(step="prepared")
    assert so.signer_user == officer and so.device_label != "Dashboard"
