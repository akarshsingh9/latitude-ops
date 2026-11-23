import hashlib
import json
from datetime import date, datetime
from decimal import Decimal


def _normalise(value):
    # bool is an int subclass, so it needs no special case. Floats are refused outright:
    # money is Decimal, and a float in a form would make the fingerprint depend on rounding.
    if value is None or isinstance(value, bool | int | str):
        return value
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): _normalise(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_normalise(item) for item in value]
    raise TypeError(f"Can't fingerprint a {type(value).__name__}: {value!r}")


def canonical_json(content):
    return json.dumps(
        _normalise(content), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )


def fingerprint(content):
    return hashlib.sha256(canonical_json(content).encode()).hexdigest()
