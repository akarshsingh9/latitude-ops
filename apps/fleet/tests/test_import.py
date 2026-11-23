import io

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.fleet.models import Driver, InterlinkSet, Status, Trailer, Truck

pytestmark = pytest.mark.django_db

TRAILERS = """fleet_no,registration,status
LTF074,CAM2472ZM,active
LTF037,CAK 518ZM,active
LTF044,CAK534.ZM,active
LTF092,CAN2175,active
LTS001,BAK3304ZM,active
LTL001,BAK3038ZM,active
LTF999,???,active
,CAN1111ZM,active
"""

DRIVERS = """Driver Name,Phone Number,Status
Morrice Chilunga,+260 966 063 505,Active
Mulenga Elijah,2600 964 157 296,Active
Isaac Chiyanika,+265 987 470 543,Active
Pratik Co-Pilot,+260 976 211 112,Inactive
,0977000000,Active
"""


def run(command, tmp_path, text, *args):
    path = tmp_path / "data.csv"
    path.write_text(text, encoding="utf-8")
    out = io.StringIO()
    call_command(command, str(path), *args, stdout=out)
    return out.getvalue()


def test_trailers_are_cleaned_flagged_and_paired(tmp_path):
    report = run("import_trailers", tmp_path, TRAILERS)
    assert Trailer.objects.count() == 7
    assert Trailer.objects.get(fleet_no="LTF037").registration == "CAK518ZM"
    assert Trailer.objects.get(fleet_no="LTF044").registration == "CAK534ZM"
    assert Trailer.objects.get(fleet_no="LTF092").registration == "CAN2175ZM"
    assert Trailer.objects.get(fleet_no="LTF037").data_issue == ""
    bad = Trailer.objects.get(fleet_no="LTF999")
    assert bad.registration == "???" and bad.data_issue
    assert Trailer.objects.get(fleet_no="LTS001").kind == Trailer.Kind.SEMI
    assert InterlinkSet.objects.get().number == "001"
    # The report lists the auto-fixes, the row that still needs fixing, and the skipped row.
    assert "CAK 518ZM → CAK518ZM" in report
    assert "LTF999" in report and "Imported but needs fixing" in report
    assert "no fleet number" in report
    assert "7 created" in report and "1 interlink sets paired" in report


def test_reimport_updates_instead_of_duplicating(tmp_path):
    run("import_trailers", tmp_path, TRAILERS)
    report = run("import_trailers", tmp_path, TRAILERS)
    assert Trailer.objects.count() == 7
    assert "0 created, 7 updated" in report
    assert InterlinkSet.objects.count() == 1


def test_dry_run_reports_but_saves_nothing(tmp_path):
    report = run("import_trailers", tmp_path, TRAILERS, "--dry-run")
    assert "dry run" in report and "7 created" in report
    assert Trailer.objects.count() == 0 and InterlinkSet.objects.count() == 0


def test_a_fixed_row_clears_its_old_flag(tmp_path):
    run("import_trucks", tmp_path, "fleet_no,registration\nLT111,CAM\n")
    assert Truck.objects.get().data_issue
    run("import_trucks", tmp_path, "fleet_no,registration\nLT111,CAM2465ZM\n")
    assert Truck.objects.get().data_issue == ""


def test_duplicate_registration_is_flagged_not_fatal(tmp_path):
    run("import_trucks", tmp_path, "fleet_no,registration\nLT111,CAM2465ZM\nLT112,CAM2465ZM\n")
    assert Truck.objects.count() == 2
    assert "Same registration as LT111" in Truck.objects.get(fleet_no="LT112").data_issue


def test_headers_are_matched_by_alias(tmp_path):
    run("import_trucks", tmp_path, "Fleet #,Reg No,Status\nlt111,cam2465zm,Inactive\n")
    truck = Truck.objects.get()
    assert (truck.fleet_no, truck.registration, truck.status) == (
        "LT111",
        "CAM2465ZM",
        Status.INACTIVE,
    )


def test_drivers_phones_fixed_and_flagged(tmp_path):
    report = run("import_drivers", tmp_path, DRIVERS)
    assert Driver.objects.count() == 4
    assert Driver.objects.get(name="Mulenga Elijah").phones == ["+260964157296"]
    assert Driver.objects.get(name="Mulenga Elijah").data_issue == ""
    assert "2600964157296 → +260964157296" in report
    isaac = Driver.objects.get(name="Isaac Chiyanika")
    assert isaac.phones == ["+265987470543"] and "Malawi" in isaac.data_issue
    assert Driver.objects.get(name="Pratik Co-Pilot").status == Status.INACTIVE
    assert Driver.objects.get(name="Morrice Chilunga").phones_display == ["+260 966 063 505"]
    assert "no name" in report


def test_missing_required_column_is_a_clear_error(tmp_path):
    with pytest.raises(CommandError, match="Missing column: registration"):
        run("import_trucks", tmp_path, "fleet_no,colour\nLT111,red\n")


def test_missing_file_is_a_clear_error(tmp_path):
    with pytest.raises(CommandError, match="No such file"):
        call_command("import_trucks", str(tmp_path / "nope.csv"))
