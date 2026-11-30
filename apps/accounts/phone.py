import re

from common.exceptions import InvalidInputException

_E164 = re.compile(r"^\+[1-9][0-9]{7,14}$")


def normalize_phone(raw: str, default_country_code: str = "+977") -> str:
    """Return E.164. International numbers must carry their own '+'; a bare
    Nepali mobile (10 digits starting 9, optionally 0-prefixed) gets +977."""
    value = re.sub(r"[\s\-()]", "", (raw or "").strip())
    if value.startswith("00"):
        value = "+" + value[2:]
    if not value.startswith("+"):
        digits = value.lstrip("0")
        if len(digits) == 10 and digits.startswith("9"):
            value = f"{default_country_code}{digits}"
        else:
            raise InvalidInputException(
                "Phone number must be international format, e.g. +9779800000000"
            )
    if not _E164.match(value):
        raise InvalidInputException("Invalid phone number")
    return value
