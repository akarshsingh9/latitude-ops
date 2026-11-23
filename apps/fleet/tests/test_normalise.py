import pytest

from apps.fleet.normalise import format_phone, normalise_phones, normalise_registration


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("CAK 518ZM", "CAK518ZM"),  # space
        ("CAK534.ZM", "CAK534ZM"),  # full stop
        ("CAK530.ZM", "CAK530ZM"),
        ("CAN2175", "CAN2175ZM"),  # missing ZM
        ("CAN1619", "CAN1619ZM"),
        ("CAN1613", "CAN1613ZM"),
        ("cam2465zm", "CAM2465ZM"),  # lower case
        ("  BAK3304ZM ", "BAK3304ZM"),  # already fine
        ("CAK-518-ZM", "CAK518ZM"),
    ],
)
def test_registration_is_fixed_without_an_issue(raw, expected):
    assert normalise_registration(raw) == (expected, "")


@pytest.mark.parametrize("raw", ["ABC", "12345", "CAK5ZM", "CAK12345ZM", "Lusaka truck"])
def test_unfixable_registration_is_kept_and_flagged(raw):
    value, issue = normalise_registration(raw)
    assert value == raw.strip()
    assert issue


def test_missing_registration_is_flagged():
    assert normalise_registration("") == ("", "Missing registration")
    assert normalise_registration(None) == ("", "Missing registration")


def test_extra_zero_after_260_is_fixed():
    # From the Myca driver list: "2600 964 157 296" and "2600 977 194 916".
    assert normalise_phones("2600 964 157 296") == (
        ["+260964157296"],
        [],
        ["2600964157296 → +260964157296"],
    )
    assert normalise_phones("2600977194916")[0] == ["+260977194916"]


def test_good_zambian_number_is_unchanged_and_reports_no_fix():
    assert normalise_phones("+260 966 063 505") == (["+260966063505"], [], [])


@pytest.mark.parametrize("raw", ["0966063505", "966063505", "260966063505"])
def test_other_zambian_spellings_become_plus_260(raw):
    phones, issues, _ = normalise_phones(raw)
    assert phones == ["+260966063505"]
    assert issues == []


def test_malawi_number_is_kept_and_flagged():
    phones, issues, fixes = normalise_phones("+265 987 470 543")
    assert phones == ["+265987470543"]
    assert issues == ["Malawi code, not Zambia"]
    assert fixes == []


def test_several_numbers_split_on_slash_comma_semicolon():
    phones, issues, _ = normalise_phones("0966063505 / 0977194916, 0955123456;")
    assert phones == ["+260966063505", "+260977194916", "+260955123456"]
    assert issues == []


def test_garbage_phone_is_kept_and_flagged():
    phones, issues, _ = normalise_phones("call the office")
    assert phones == ["call the office"]
    assert len(issues) == 1


def test_empty_phone_gives_nothing():
    assert normalise_phones("") == ([], [], [])
    assert normalise_phones(None) == ([], [], [])


def test_format_phone_groups_zambian_numbers():
    assert format_phone("+260966063505") == "+260 966 063 505"
    assert format_phone("+265987470543") == "+265 987 470 543"
    assert format_phone("call the office") == "call the office"


def test_adding_a_leading_plus_is_not_reported_as_a_fix():
    assert normalise_phones("260966063505") == (["+260966063505"], [], [])
    assert normalise_phones("0966063505")[2] == ["0966063505 → +260966063505"]
