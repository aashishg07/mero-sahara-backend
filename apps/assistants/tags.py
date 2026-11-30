"""Specialty tags.

Stored as ONE text field (comma-separated, lower-case) so operations can read and
edit it as plain text, and queried with substring matches. The API accepts a
string or a list and always returns both forms.
"""

import re

from common.exceptions import InvalidInputException

MAX_TAGS = 20
MAX_TAG_LEN = 40
_SPLIT = re.compile(r"[,\n;|]+")


def normalize_tags(value) -> str:
    """'Hospital Visits, hospital visits ,Elderly Care' -> 'hospital visits, elderly care'."""
    if value is None:
        return ""
    parts = value if isinstance(value, (list, tuple)) else _SPLIT.split(str(value))
    seen, out = set(), []
    for p in parts:
        tag = re.sub(r"\s+", " ", str(p)).strip().lower()
        if not tag or tag in seen:
            continue
        if len(tag) > MAX_TAG_LEN:
            raise InvalidInputException(
                f"A specialty tag can be at most {MAX_TAG_LEN} characters: '{tag[:20]}…'"
            )
        seen.add(tag)
        out.append(tag)
    if len(out) > MAX_TAGS:
        raise InvalidInputException(f"At most {MAX_TAGS} specialty tags are allowed")
    return ", ".join(out)


def tag_list(text: str) -> list[str]:
    return [t for t in (text or "").split(", ") if t]


def match_tags(assistant_tags: list[str], wanted: set[str]) -> list[str]:
    """Assistant tags that equal, contain, or are contained in a wanted keyword (min 3 chars)."""
    hits = []
    for tag in assistant_tags:
        for w in wanted:
            if len(w) >= 3 and (tag == w or w in tag or (len(tag) >= 3 and tag in w)):
                hits.append(tag)
                break
    return hits


def keywords_for_service(service) -> set[str]:
    """Admin-defined service tags plus the words of the service and category names."""
    words = set(tag_list(service.specialty_tags))
    for name in (service.name, service.category.name):
        words.update(w for w in re.findall(r"[a-zA-Z]{3,}", name.lower()) if w not in _STOP)
    return words


_STOP = {
    "and",
    "the",
    "for",
    "with",
    "other",
    "local",
    "general",
    "assistance",
    "services",
    "service",
    "visits",
    "approved",
}
