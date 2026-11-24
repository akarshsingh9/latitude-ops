from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("pettycash", "0001_initial")]
    operations = [
        migrations.RunSQL(
            "CREATE SEQUENCE pettycash_voucher_number_seq START 1",
            "DROP SEQUENCE pettycash_voucher_number_seq",
        )
    ]
