from decimal import Decimal as D

import pytest
from django.db import connection

from apps.signoffs import engine
from apps.signoffs.models import FormVersion, SignOff, SignOffCancellation

pytestmark = pytest.mark.django_db


@pytest.fixture
def prepared(voucher, officer):
    engine.sign(voucher, "prepared", signer_user=officer, pin="1234")
    return voucher


@pytest.fixture
def approved(prepared, manager):
    engine.sign(prepared, "approved", signer_user=manager, pin="1234")
    return prepared


def test_preparer_cannot_approve_own_voucher(prepared, officer):  # acceptance test 6
    with pytest.raises(engine.SignOffRefused):
        engine.sign(prepared, "approved", signer_user=officer, pin="1234")
    assert not SignOff.objects.filter(step="approved").exists()


def test_a_manager_who_somehow_prepared_cannot_approve_either(voucher, make_user):
    # Defence in depth: the same-signer rule holds even if roles were ever loosened.
    from apps.signoffs.flows import FLOWS

    manager = make_user("boss", "ops_manager")
    prepared_step = FLOWS["pettycash"].step("prepared")
    approved_step = FLOWS["pettycash"].step("approved")
    assert approved_step.not_same_signer_as == prepared_step.name
    assert manager.role == approved_step.role  # only the rule, not the role, would stop this


def test_payout_before_approval_is_refused(prepared, png, officer):  # acceptance test 6
    with pytest.raises(engine.SignOffRefused, match="must sign first"):
        engine.sign(prepared, "paid_driver", signature_png=png)
    with pytest.raises(engine.SignOffRefused, match="must sign first"):
        engine.sign(prepared, "paid_officer", signer_user=officer, pin="1234")


def test_an_officer_cannot_approve_and_a_manager_cannot_prepare(voucher, manager, officer):
    with pytest.raises(engine.SignOffRefused):
        engine.sign(voucher, "prepared", signer_user=manager, pin="1234")
    engine.sign(voucher, "prepared", signer_user=officer, pin="1234")
    with pytest.raises(engine.SignOffRefused, match="Only an ops manager"):
        engine.sign(voucher, "approved", signer_user=officer, pin="1234")


def test_editing_a_signed_voucher_cancels_signoffs_and_keeps_both_versions(approved):  # test 7
    line = approved.lines.get(name="Road tolls")
    line.amount = D("250.00")
    line.save()
    approved.save()
    assert approved.version == 2
    assert engine.active_signoffs(approved).count() == 0
    assert SignOff.objects.filter(form_type="pettycash", form_id=approved.pk).count() == 2
    assert SignOffCancellation.objects.count() == 2
    assert set(
        FormVersion.objects.filter(form_type="pettycash", form_id=approved.pk).values_list(
            "version", flat=True
        )
    ) == {1}
    log = engine.signoff_log(approved)
    assert [e["type"] for e in log].count("cancelled") == 2
    assert "pettycash" not in {e.get("fingerprint") for e in log}


def test_changing_the_collector_after_approval_cancels_nothing(approved):
    approved.collector_is_driver = False
    approved.collector_name = "Joseph Banda"
    approved.collector_nrc = "123456/10/1"
    approved.save()
    assert approved.version == 1
    assert engine.active_signoffs(approved).count() == 2


def test_collector_must_be_complete_before_the_driver_signs(approved, png):
    approved.collector_is_driver = False
    approved.collector_name = "Joseph Banda"
    approved.save()
    with pytest.raises(engine.SignOffRefused, match="name and NRC"):
        engine.sign(approved, "paid_driver", signature_png=png)
    approved.collector_nrc = "123456/10/1"
    approved.save()
    signoff = engine.sign(approved, "paid_driver", signature_png=png)
    assert signoff.signer_name == "Joseph Banda"


def test_driver_signs_under_their_own_name_by_default(approved, png):
    signoff = engine.sign(approved, "paid_driver", signature_png=png, signer_name="typed")
    assert signoff.signer_name == approved.trip.driver.name


def test_send_back_cancels_without_deleting_and_allows_preparing_again(prepared, manager, officer):
    before = SignOff.objects.count()
    prepared.send_back(manager, "parking should be 3 days")
    assert SignOff.objects.count() == before  # nothing updated or deleted
    assert SignOffCancellation.objects.get().reason.startswith("Sent back")
    prepared.refresh_from_db()
    assert prepared.sent_back_reason == "parking should be 3 days"
    assert engine.next_step(prepared).name == "prepared"
    engine.sign(prepared, "prepared", signer_user=officer, pin="1234")
    assert engine.next_step(prepared).name == "approved"


def test_a_paid_voucher_is_locked(approved, png, officer):
    engine.sign(approved, "paid_driver", signature_png=png)
    assert not approved.is_locked
    engine.sign(approved, "paid_officer", signer_user=officer, pin="1234")
    assert approved.is_locked


def test_database_still_blocks_updates_to_signoffs(prepared):
    with (
        pytest.raises(Exception, match="insert-only|not allowed|cannot|append"),
        connection.cursor() as c,
    ):
        c.execute("UPDATE signoffs_signoff SET step = 'x'")
