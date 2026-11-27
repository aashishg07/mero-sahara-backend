"""Parsing for size values written in nginx's own syntax.

Lives here rather than in ``common/utils`` because ``config/settings.py`` is its
only caller, and settings cannot import from ``common.utils``: that package
pulls in ``rest_framework.serializers``, which resolves DRF settings, which
imports the auth classes — a circular import while settings is still being
evaluated. No Django imports in this module for the same reason.
"""

_SUFFIX_MULTIPLIERS = {"k": 1024, "m": 1024 * 1024, "g": 1024 * 1024 * 1024}


def parse_nginx_size(value: str) -> int | None:
    """Bytes for an nginx size literal.

    Accepts a bare byte count ("104857600") or a ``k``/``m``/``g`` suffix, in
    either case (``55m``, ``100M``). Returns ``None`` for ``0``, which nginx
    reads as "no limit" rather than "reject everything" — callers comparing
    against an application cap must treat that as unbounded, not as zero.

    Raises:
        ValueError: the string is not a size nginx would accept.
    """
    text = value.strip().lower()
    if not text:
        raise ValueError("empty size value")

    multiplier = _SUFFIX_MULTIPLIERS.get(text[-1])
    digits = text[:-1] if multiplier else text
    if not digits.isdigit():
        raise ValueError(f"{value!r} is not an nginx size (expected e.g. '55m', '1024k', '5000')")

    size = int(digits) * (multiplier or 1)
    return None if size == 0 else size
