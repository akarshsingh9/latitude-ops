from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from apps.signoffs.fingerprint import canonical_json, fingerprint


def test_key_order_does_not_matter():
    assert canonical_json({"b": 1, "a": 2}) == canonical_json({"a": 2, "b": 1})
    assert fingerprint({"b": 1, "a": 2}) == fingerprint({"a": 2, "b": 1})


def test_canonical_form_is_compact_and_sorted():
    assert canonical_json({"b": [1, 2], "a": "é"}) == '{"a":"é","b":[1,2]}'


def test_decimals_keep_their_exact_text():
    assert canonical_json({"usd": Decimal("1037.00")}) == '{"usd":"1037.00"}'
    assert fingerprint({"usd": Decimal("1037.00")}) != fingerprint({"usd": Decimal("1037.0")})


def test_floats_are_refused_because_money_is_decimal():
    with pytest.raises(TypeError):
        canonical_json({"usd": 1037.0})
    with pytest.raises(TypeError):
        canonical_json({"nested": [{"x": 0.1}]})


def test_dates_are_iso_and_unknown_types_refused():
    assert canonical_json({"d": date(2026, 11, 23)}) == '{"d":"2026-11-23"}'
    assert canonical_json({"t": datetime(2026, 11, 23, 8, 0, tzinfo=UTC)}) == (
        '{"t":"2026-11-23T08:00:00+00:00"}'
    )
    with pytest.raises(TypeError):
        canonical_json({"s": {1, 2}})


def test_fingerprint_is_sha256_hex():
    assert len(fingerprint({"a": 1})) == 64
    assert fingerprint({"a": 1}) != fingerprint({"a": 2})
