"""Lean {id, label} projections for dropdowns and typeaheads.

Every resource that can appear in a picker exposes the same
`GET /api/v1/{resource}/lookup/?search=` contract, so a client needs one
generic <Select> adapter rather than one per resource. Two rows per resource is
all a picker needs; the full list endpoint stays for tables.

Implemented once here rather than per module for the same reason
UserRepo._apply_search was extracted: the alternative is N copies that drift.
Pagination reuses Paginator.paginate_queryset, so the envelope cannot diverge
from every other list endpoint in the project.

This is infrastructure — it builds ORM expressions — so repositories call it and
the domain layer only sees the resulting dict.
"""

from django.db.models import F, Q

from common.utils.pagination import DEFAULT_PAGE_SIZE, Paginator


def lookup_page(
    queryset,
    *,
    label,
    page: int = 1,
    page_size: int = DEFAULT_PAGE_SIZE,
    search: str | None = None,
    search_fields: tuple[str, ...] | None = None,
    id_field: str = "id",
) -> dict:
    """Project `queryset` to {id, label} rows and paginate.

    Args:
        queryset: any queryset for the resource.
        label: the field name to use as the label, or a Django expression when
            the label has to be derived (Ward has no name — see WardEntity).
        page, page_size: standard pagination, via Paginator.
        search: optional substring filter.
        search_fields: which fields `search` applies to. Substring matching
            (icontains) rather than trigram: these are small tables and a
            dropdown wants "contains", not fuzzy ranking. Where a resource
            already has a better search — users have a three-tier trigram
            ladder — the repository applies its own and leaves this unset.
        id_field: the column carrying the resource's public id. UserProfile's
            API identity is `user_id`, not its own pk.

    Returns:
        The standard pagination envelope, with `results` a list of {id, label}.
    """
    if search and search_fields:
        matches = Q()
        for field in search_fields:
            matches |= Q(**{f"{field}__icontains": search})
        queryset = queryset.filter(matches)

    expression = F(label) if isinstance(label, str) else label

    # Ordered by label then id: pagination over an unordered queryset can repeat
    # or skip rows between pages, and label alone is not unique.
    queryset = (
        queryset.annotate(label=expression).order_by("label", id_field).values(id_field, "label")
    )

    paginated = Paginator.paginate_queryset(queryset, page, page_size)

    # Rename on the page only (at most page_size rows). Aliasing to `id` in
    # .values() is not possible when the model already has an `id` field —
    # Django rejects an annotation that collides with a real column.
    if id_field != "id":
        for row in paginated["results"]:
            row["id"] = row.pop(id_field)

    return paginated
