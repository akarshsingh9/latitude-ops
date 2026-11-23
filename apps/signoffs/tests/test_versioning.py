from decimal import Decimal

import pytest

from apps.signoffs import engine
from apps.signoffs.models import FormVersion, SignOff, SignOffCancellation

pytestmark = pytest.mark.django_db


def sign_two(voucher, officer, manager):
    engine.sign(voucher, "prepared", signer_user=officer, pin="1234")
    engine.sign(voucher, "approved", signer_user=manager, pin="1234")


def test_editing_a_signed_voucher_cancels_signoffs_and_keeps_both_versions(
    voucher, officer, manager
):
    # AT7
    sign_two(voucher, officer, manager)
    voucher.usd_total = Decimal("1100.00")
    voucher.save()

    voucher.refresh_from_db()
    assert voucher.version == 2
    assert engine.active_signoffs(voucher).count() == 0
    # Old rows are kept, not deleted.
    assert SignOff.objects.filter(form_id=voucher.pk).count() == 2
    assert SignOffCancellation.objects.count() == 2
    assert sorted(FormVersion.objects.values_list("version", flat=True)) == [1]
    assert engine.next_step(voucher).name == "prepared"

    # Signing again records version 2 and a second snapshot; version 1 stays.
    engine.sign(voucher, "prepared", signer_user=officer, pin="1234")
    assert sorted(FormVersion.objects.values_list("version", flat=True)) == [1, 2]
    v1 = FormVersion.objects.get(version=1)
    assert v1.content["usd_total"] == "1037.00"


def test_log_shows_signed_and_cancelled_events(voucher, officer, manager):
    sign_two(voucher, officer, manager)
    voucher.usd_total = Decimal("1100.00")
    voucher.save()
    log = engine.signoff_log(voucher)
    assert [e["type"] for e in log] == ["signed", "signed", "cancelled", "cancelled"]
    assert log[2]["reason"] == "Edited (v1 → v2)"
    assert all("content_sha256" not in e for e in log)


def test_editing_without_changing_content_keeps_signoffs(voucher, officer):
    engine.sign(voucher, "prepared", signer_user=officer, pin="1234")
    voucher.save()
    voucher.refresh_from_db()
    assert voucher.version == 1
    assert engine.active_signoffs(voucher).count() == 1


def test_editing_an_unsigned_draft_keeps_version_1(voucher):
    voucher.usd_total = Decimal("5.00")
    voucher.save()
    voucher.refresh_from_db()
    assert voucher.version == 1
    assert not SignOffCancellation.objects.exists()


def test_save_with_update_fields_still_saves_the_new_version(voucher, officer):
    engine.sign(voucher, "prepared", signer_user=officer, pin="1234")
    voucher.usd_total = Decimal("1.00")
    voucher.save(update_fields=["usd_total"])
    voucher.refresh_from_db()
    assert voucher.version == 2
