import pytest
from django.db import DatabaseError, connection, transaction

from apps.signoffs import engine
from apps.signoffs.models import FormVersion, SignOff, SignOffCancellation

pytestmark = pytest.mark.django_db

TABLES = ["signoffs_signoff", "signoffs_signoffcancellation", "signoffs_formversion"]
SET_CLAUSE = {
    "signoffs_signoff": "step = 'hacked'",
    "signoffs_signoffcancellation": "reason = 'hacked'",
    "signoffs_formversion": "version = 99",
}


@pytest.fixture
def signed_and_cancelled(voucher, officer):
    engine.sign(voucher, "prepared", signer_user=officer, pin="1234")
    voucher.usd_total = voucher.usd_total + 1
    voucher.save()


@pytest.mark.parametrize("table", TABLES)
def test_raw_update_is_rejected(signed_and_cancelled, table):
    # AT8
    with pytest.raises(DatabaseError, match="insert-only"):
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(f"UPDATE {table} SET {SET_CLAUSE[table]}")


@pytest.mark.parametrize("table", TABLES)
def test_raw_delete_is_rejected(signed_and_cancelled, table):
    with pytest.raises(DatabaseError, match="insert-only"):
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(f"DELETE FROM {table}")


def test_orm_save_and_delete_are_rejected(signed_and_cancelled):
    so = SignOff.objects.get()
    so.step = "hacked"
    with pytest.raises(DatabaseError, match="insert-only"):
        with transaction.atomic():
            so.save()
    with pytest.raises(DatabaseError, match="insert-only"):
        with transaction.atomic():
            SignOffCancellation.objects.all().delete()
    with pytest.raises(DatabaseError, match="insert-only"):
        with transaction.atomic():
            FormVersion.objects.all().delete()
    assert SignOff.objects.get().step == "prepared"
