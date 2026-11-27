"""
Chart formatting utilities.

Repositories aggregate with ``label``/``value`` aliases; these functions turn
that into the shape each chart type expects. Every value passes through
``ChartEntity`` first, so a repo that forgets an alias fails loudly here rather
than silently emitting a malformed payload.

Usage (see docs/CHART_IMPLEMENTATION.md):

    queryset = UserRepository.get_status_distribution()   # values(label=..., value=...)
    return APIResponse.success(pie_chart(queryset))
"""

from collections.abc import Iterable
from typing import Any

from .chart_entity import ChartEntity


def _to_entities(queryset: Iterable[Any]) -> list[ChartEntity]:
    """
    Normalise an aggregated queryset (or list of dicts) into ChartEntity objects.

    Accepts ``.values()`` dicts and plain objects with label/value attributes.

    Raises:
        KeyError: If a row is missing the required ``label``/``value`` alias.
    """
    entities: list[ChartEntity] = []
    for row in queryset:
        if isinstance(row, dict):
            if "label" not in row or "value" not in row:
                raise KeyError(
                    "Chart rows must expose 'label' and 'value' aliases; "
                    f"got keys {sorted(row)}. Alias them in the repository "
                    "aggregation (e.g. .values(label=F(...)).annotate(value=Count(...)))."
                )
            entities.append(ChartEntity(label=row["label"], value=row["value"], id=row.get("id")))
        else:
            entities.append(
                ChartEntity(
                    label=row.label,
                    value=row.value,
                    id=getattr(row, "id", None),
                )
            )
    return entities


def pie_chart(queryset: Iterable[Any]) -> list[dict[str, Any]]:
    """Format as ``[{"label": str, "value": Any}]``."""
    return [{"label": str(e.label), "value": e.value} for e in _to_entities(queryset)]


def bar_chart(queryset: Iterable[Any]) -> list[dict[str, Any]]:
    """Format as ``[{"label": str, "data": Any}]`` (``data`` is the Y-axis value)."""
    return [{"label": str(e.label), "data": e.value} for e in _to_entities(queryset)]


def line_chart(queryset: Iterable[Any]) -> list[dict[str, Any]]:
    """Format as ``[{"label": str, "data": Any}]``, ordered as the queryset is."""
    return [{"label": str(e.label), "data": e.value} for e in _to_entities(queryset)]
