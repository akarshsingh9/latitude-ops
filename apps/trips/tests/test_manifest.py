import pytest

from apps.catalog.models import TripType
from apps.trips.manifest import ManifestError, parse_manifest

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    "text, code",
    [("F26795", "F"), ("FL26506", "FL"), ("EO12345", "EO"), (" f 26795 ", "F"), ("LV100", "LV")],
)
def test_prefix_is_matched_exactly(text, code):
    number, trip_type = parse_manifest(text)
    assert trip_type.code == code
    assert number == text.replace(" ", "").upper()


def test_unknown_type_is_refused():
    with pytest.raises(ManifestError, match="Unknown trip type 'XY'. Ask the admin to add it"):
        parse_manifest("XY12345")


def test_inactive_type_is_refused():
    TripType.objects.filter(code="EO").update(active=False)
    with pytest.raises(ManifestError, match="Unknown trip type 'EO'"):
        parse_manifest("EO12345")


@pytest.mark.parametrize("text", ["", "F", "26795", "F-26795", "F26795A"])
def test_bad_shapes_are_refused(text):
    with pytest.raises(ManifestError):
        parse_manifest(text)
