from django.db import migrations

TABLES = ["signoffs_signoff", "signoffs_signoffcancellation", "signoffs_formversion"]

CREATE_FUNCTION = """
CREATE FUNCTION signoffs_reject_change() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'sign-off records are insert-only (% on %)', TG_OP, TG_TABLE_NAME;
END;
$$ LANGUAGE plpgsql;
"""


def forwards_sql():
    statements = [CREATE_FUNCTION]
    for table in TABLES:
        statements.append(
            f"CREATE TRIGGER {table}_insert_only BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION signoffs_reject_change();"
        )
    return statements


def backwards_sql():
    statements = [f"DROP TRIGGER {table}_insert_only ON {table};" for table in TABLES]
    statements.append("DROP FUNCTION signoffs_reject_change();")
    return statements


class Migration(migrations.Migration):
    dependencies = [("signoffs", "0001_initial")]

    operations = [migrations.RunSQL(forwards_sql(), reverse_sql=backwards_sql())]
