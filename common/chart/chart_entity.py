"""
Chart data point entity.

Single source of truth for chart data. Deliberately minimal — presentation
concerns (colours, icons) belong in the frontend, not here. See
docs/CHART_IMPLEMENTATION.md.
"""

from dataclasses import dataclass
from typing import Any


@dataclass
class ChartEntity:
    """One point on a chart: a label, its value, and optionally its source id."""

    label: str
    value: Any
    id: int | None = None
