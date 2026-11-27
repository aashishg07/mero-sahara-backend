"""S3/MinIO storage backends.

The one non-obvious thing here: MinIO is reached under *two* different hosts.
Django writes to it from inside the compose network (``minio:9000``, or the
nginx alias ``internal.minio.redirect``), while browsers read from it over a
public origin (``DJANGO_SERVERNAME``, or whatever ``MINIO_PUBLIC_ENDPOINT``
names). Generated URLs therefore have to be moved from the internal host to the
public one — and how you do that differs depending on whether the URL carries a
signature.
"""

import os
from functools import lru_cache
from urllib.parse import urlsplit, urlunsplit

import boto3
from botocore.client import Config
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from storages.backends.s3boto3 import S3Boto3Storage
from storages.utils import clean_name

# _normalize_name and clean_name are django-storages internals (private, but
# stable since 1.13.2 and used by every method of S3Storage). We need them to
# build the object key for a presigned URL, since there is no public accessor
# for it. Fail loudly at import if a future upgrade moves them, rather than
# with an AttributeError on the first request that generates a URL.
# Precedent for the churn: _clean_name was a method on the storage class until
# 1.13.2, when it became this module-level function.
if not hasattr(S3Boto3Storage, "_normalize_name"):
    raise ImproperlyConfigured(
        "django-storages internals changed: S3Boto3Storage._normalize_name is gone. "
        "common/storage/backends.py needs updating for this version."
    )


def _internal_host() -> str | None:
    """Host Django writes to, taken from the configured endpoint.

    Previously this was the hardcoded literal "internal.minio.redirect", which
    only exists as a hostname when nginx is in the stack and aliases it. Both
    env samples ship MINIO_ENDPOINT=http://minio:9000, so generated URLs carried
    the host `minio` and the replacement silently never matched — leaving a
    docker-internal hostname in URLs handed to browsers.
    """
    endpoint = getattr(settings, "AWS_S3_ENDPOINT_URL", None)
    if not endpoint:
        return None
    return urlsplit(endpoint).hostname


def _public_origin() -> str:
    """Browser-facing origin for MinIO, as scheme://host[:port].

    MINIO_PUBLIC_ENDPOINT wins when set. It is the only way to express a public
    origin whose *port* differs from the internal one — nginx on 443 in front of
    MinIO on 9000 — because the derived form can only ever reuse the internal
    port. Unset, the fallback reproduces the historical behaviour exactly, so no
    existing deployment changes without opting in.
    """
    explicit = os.environ.get("MINIO_PUBLIC_ENDPOINT")
    if explicit:
        return explicit.rstrip("/")

    parts = urlsplit(getattr(settings, "AWS_S3_ENDPOINT_URL", "") or "")
    host = os.environ.get("DJANGO_SERVERNAME", "127.0.0.1")
    netloc = f"{host}:{parts.port}" if parts.port else host
    return urlunsplit((parts.scheme or "http", netloc, "", "", ""))


@lru_cache(maxsize=1)
def _public_presign_client():
    """boto3 client whose endpoint is the *public* origin, used only to sign.

    SigV4 signs the Host header (every generated URL carries
    X-Amz-SignedHeaders=host). A URL signed against the internal host and then
    string-rewritten to the public one is rejected with SignatureDoesNotMatch,
    because MinIO recomputes the signature from the Host it actually received.
    The only fix is to sign against the host the browser will connect to, which
    is what this client exists to do. It never transfers bytes — writes and
    deletes stay on the internal endpoint, where the public host may not even
    resolve.
    """
    return boto3.client(
        "s3",
        endpoint_url=_public_origin(),
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
        region_name=getattr(settings, "AWS_S3_REGION_NAME", None),
        config=Config(
            signature_version=getattr(settings, "AWS_S3_SIGNATURE_VERSION", "s3v4"),
            s3={"addressing_style": "path"},
        ),
    )


class InternalWriteDjangoDomainReadBaseStorageClass(S3Boto3Storage):
    """Writes over the internal endpoint, reads over the public one."""

    def url(self, name, parameters=None, expire=None, http_method=None):
        if self._signs_urls():
            url = self._presigned_public_url(name, parameters, expire, http_method)
        else:
            # Note the forwarded arguments: this used to call super().url(name)
            # and drop parameters/expire/http_method on the floor, so a
            # caller-supplied expiry was silently replaced by the global default.
            url = super().url(name, parameters=parameters, expire=expire, http_method=http_method)
            url = self._rewrite_host(url)

        if os.getenv("MINIO_OUT_URL_ENFORCE_HTTPS", "False") == "True":
            url = url.replace("http://", "https://", 1)

        return url

    def _signs_urls(self) -> bool:
        return bool(
            settings.OBJECT_STORAGE == "MINIO" and self.querystring_auth and not self.custom_domain
        )

    def _presigned_public_url(self, name, parameters, expire, http_method) -> str:
        # Mirrors S3Storage.url()'s own key building.
        params = parameters.copy() if parameters else {}
        params["Bucket"] = self.bucket_name
        params["Key"] = self._normalize_name(clean_name(name))
        if expire is None:
            expire = self.querystring_expire

        return _public_presign_client().generate_presigned_url(
            "get_object",
            Params=params,
            ExpiresIn=expire,
            HttpMethod=http_method,
        )

    def _rewrite_host(self, url: str) -> str:
        """Swap the internal host for the public one, preserving the port."""
        if settings.OBJECT_STORAGE != "MINIO":
            return url

        internal = _internal_host()
        parts = urlsplit(url)
        if not internal or parts.hostname != internal:
            return url

        public = urlsplit(_public_origin())
        # Take the public scheme too, not just the host: MINIO_PUBLIC_ENDPOINT
        # may be https while the internal endpoint is plain http.
        netloc = public.netloc or public.path
        scheme = public.scheme or parts.scheme
        return urlunsplit((scheme, netloc, parts.path, parts.query, parts.fragment))


class S3StaticStorage(InternalWriteDjangoDomainReadBaseStorageClass):
    location = settings.PUBLIC_MEDIA_LOCATION + "/static"
    default_acl = "public-read"
    file_overwrite = False
    querystring_auth = False


class S3PublicMediaStorage(InternalWriteDjangoDomainReadBaseStorageClass):
    location = settings.PUBLIC_MEDIA_LOCATION
    default_acl = "public-read"
    file_overwrite = False
    querystring_auth = False


class S3PrivateMediaStorage(InternalWriteDjangoDomainReadBaseStorageClass):
    location = settings.PRIVATE_MEDIA_LOCATION
    default_acl = "private"
    file_overwrite = False
