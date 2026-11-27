"""
Health check endpoints.

Two distinct probes, per rules/api.md:

- ``/health/``       liveness  — is the process up? Never touches dependencies,
                                so a flapping DB cannot cause a restart loop.
- ``/health/ready/`` readiness — can this instance actually serve traffic?
                                Checks DB, cache, and object storage.

Both are unauthenticated and unthrottled by design: orchestrators and load
balancers call them without credentials. They return no internal detail
beyond per-check ok/fail, so they are safe to expose.
"""

import logging

from django.conf import settings
from django.core.cache import cache
from django.db import connection
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

logger = logging.getLogger(__name__)


class LivenessView(APIView):
    """GET /health/ — process is alive. No dependency checks."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = []

    def get(self, request):
        """Return 200 as long as the process can serve a request."""
        return Response({"status": "ok"})


class ReadinessView(APIView):
    """GET /health/ready/ — dependencies reachable. 200 if all pass, else 503."""

    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = []

    def get(self, request):
        """Probe DB, cache and object storage; report per-check status."""
        checks = {
            "database": self._check_database(),
            "cache": self._check_cache(),
        }
        if getattr(settings, "OBJECT_STORAGE", None) in ("S3", "MINIO"):
            checks["storage"] = self._check_storage()

        healthy = all(checks.values())
        return Response(
            {
                "status": "ready" if healthy else "not ready",
                "checks": {k: "ok" if v else "fail" for k, v in checks.items()},
            },
            status=200 if healthy else 503,
        )

    def _check_database(self) -> bool:
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                return cursor.fetchone() is not None
        except Exception:
            logger.warning("Readiness: database check failed", exc_info=True)
            return False

    def _check_cache(self) -> bool:
        try:
            # Round-trip a value — a working connection alone is not enough.
            cache.set("health:ready", "1", timeout=10)
            return cache.get("health:ready") == "1"
        except Exception:
            logger.warning("Readiness: cache check failed", exc_info=True)
            return False

    def _check_storage(self) -> bool:
        try:
            from django.core.files.storage import default_storage

            # exists() on a key that need not be present still requires a
            # successful round-trip to the bucket.
            default_storage.exists("health-probe")
            return True
        except Exception:
            logger.warning("Readiness: storage check failed", exc_info=True)
            return False
