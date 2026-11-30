"""Decimal helpers for money and hours.

Every monetary value in the platform is a Decimal quantized to 2 places with
ROUND_HALF_UP. Floats never touch money: the SRS requires financial records to
be exact and reproducible (§12 rules 9, 10, 15).
"""

from decimal import ROUND_HALF_UP, Decimal

TWO_PLACES = Decimal("0.01")
ZERO = Decimal("0.00")


def money(value) -> Decimal:
    """Quantize to 2 decimal places, half-up."""
    return Decimal(value).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def seconds_to_hours(seconds: int | Decimal) -> Decimal:
    """Convert seconds to hours at 2 decimal places (half-up)."""
    return (Decimal(seconds) / Decimal(3600)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
