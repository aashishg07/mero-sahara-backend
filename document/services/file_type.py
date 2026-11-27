"""Upload type detection from file bytes.

The upload endpoint used to validate `file_obj.content_type`, which is just the
`Content-Type` the client put in its own multipart part. It is trivially forged,
so a payload could be uploaded, stored and served under any allowed type — the
classic vector being an SVG (or HTML) carrying script, declared as `image/png`
or `text/plain` and later served from the storage domain.

Detection reads magic bytes instead. `filetype` is pure Python, so this costs no
system library in the image; the tradeoff is that it only recognises formats
with a binary signature, which is why plain text needs the explicit branch
below.
"""

import filetype

# Enough for every signature filetype checks, including the zip central-directory
# probing it uses to tell OOXML formats apart from a plain archive.
SNIFF_BYTES = 8192

# A text file has no magic number, so "no signature" is the only evidence we get
# that something *might* be text. These prefixes are the cases where that
# reasoning is unsafe: markup is also signature-less, and an <svg> or <html>
# payload stored as text/plain is exactly the stored-XSS case this module exists
# to stop.
_MARKUP_PREFIXES = (b"<?xml", b"<!doctype", b"<html", b"<svg", b"<")


def _looks_like_plain_text(head: bytes) -> bool:
    """True when the bytes decode as UTF-8 text and are not markup."""
    if b"\x00" in head:
        return False
    try:
        head.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return not head.lstrip()[:16].lower().startswith(_MARKUP_PREFIXES)


def detect_mime(file_obj, declared: str | None = None) -> str | None:
    """Return the MIME type implied by the file's own bytes, or None.

    Args:
        file_obj: An uploaded file. Read position is restored before returning.
        declared: The client-supplied Content-Type. Used only to decide whether
            a signature-less file may be treated as text/plain — never trusted
            on its own.

    Returns:
        The detected MIME type, or None when the bytes match no known signature
        and cannot be justified as plain text. Callers must treat None as
        "not allowed", never as "assume what the client said".
    """
    head = file_obj.read(SNIFF_BYTES)
    file_obj.seek(0)

    kind = filetype.guess(head)
    if kind is not None:
        return kind.mime

    if declared == "text/plain" and _looks_like_plain_text(head):
        return "text/plain"

    return None
