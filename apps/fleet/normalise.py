"""Clean-up rules for registrations and phone numbers (SPEC.md section 3, data-quality fixes).

Both functions keep what they can't fix and say why, so no data is lost: the caller stores the
issue text on the row and the dashboard shows it for someone to fix by hand.
"""

import re

REGISTRATION = re.compile(r"^[A-Z]{3}\d{2,4}ZM$")
_REGISTRATION_NO_ZM = re.compile(r"^[A-Z]{3}\d{2,4}$")
_PHONE_NOISE = re.compile(r"[\s\-().]")
_PHONE_SPLIT = re.compile(r"[/,;]")


def normalise_registration(raw):
    """Return (registration, issue). issue is "" when the result is a good registration."""
    text = (raw or "").strip()
    if not text:
        return "", "Missing registration"
    squeezed = re.sub(r"[\s.\-]", "", text).upper()
    if REGISTRATION.match(squeezed):
        return squeezed, ""
    if _REGISTRATION_NO_ZM.match(squeezed):
        return squeezed + "ZM", ""
    return text, f"Registration '{text}' doesn't look like ABC1234ZM"


def _normalise_one_phone(part):
    cleaned = _PHONE_NOISE.sub("", part)
    digits = cleaned.lstrip("+")
    if not digits.isdigit():
        return part.strip(), f"Unrecognised phone number '{part.strip()}'"
    if digits.startswith("2600") and len(digits) == 13:  # "2600 964 …": extra 0 after 260
        digits = "260" + digits[4:]
    if digits.startswith("260") and len(digits) == 12:
        return "+" + digits, ""
    if digits.startswith("265") and len(digits) == 12:
        return "+" + digits, "Malawi code, not Zambia"
    if digits.startswith("0") and len(digits) == 10:
        return "+260" + digits[1:], ""
    if len(digits) == 9 and digits[0] in "79":
        return "+260" + digits, ""
    return part.strip(), f"Unrecognised phone number '{part.strip()}'"


def normalise_phones(raw):
    """Return (phones, issues, fixes).

    phones: normalised numbers as +260XXXXXXXXX (unfixable ones kept as typed).
    issues: what is still wrong, for the dashboard "look wrong" list.
    fixes: "old → new" for every number the clean-up actually changed, for the import report.
    """
    phones, issues, fixes = [], [], []
    for part in _PHONE_SPLIT.split(raw or ""):
        if not part.strip():
            continue
        value, issue = _normalise_one_phone(part)
        phones.append(value)
        if issue:
            issues.append(issue)
        else:
            before = _PHONE_NOISE.sub("", part)
            if value.lstrip("+") != before.lstrip("+"):  # adding a leading + is not worth reporting
                fixes.append(f"{before} → {value}")
    return phones, issues, fixes


def format_phone(value):
    """+260966063505 -> +260 966 063 505 (display only; stored form stays compact)."""
    match = re.fullmatch(r"\+(\d{3})(\d{3})(\d{3})(\d{3})", value or "")
    return "+" + " ".join(match.groups()) if match else value
