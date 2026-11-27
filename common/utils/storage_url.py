def absolute_storage_url(url: str, request) -> str:
    """
    Local/FileSystemStorage's default_storage.url() returns a relative path
    (e.g. "/media/..."), which needs a request to become absolute. S3/MinIO
    storage (common/storage/backends.py) already returns a fully-qualified
    URL regardless, so leave anything already absolute alone.

    Shared by siteinfo/ (logo/asset URLs) and document/ (thumbnail URLs) —
    one implementation of this host-rewriting judgment call, not two.
    """
    if not url or url.startswith("http://") or url.startswith("https://"):
        return url
    return request.build_absolute_uri(url)
