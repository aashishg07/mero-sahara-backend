"""Document + file routes.

One SimpleRouter for both resources. Previously each of document_data_urls and
file_data_urls built its own DefaultRouter and both were included at api/v1/,
so two `api-root` entries claimed the same name. SimpleRouter emits no
api-root at all; the index is drf-yasg's /api/docs/ (DEBUG-only).

Neither viewset defined list/retrieve/create before, so the router emitted no
collection route and the only list was the extra action documents/list/. The
standard action names restore it.

Retired names, folded into the collection/detail routes by method:
  document-create-document / document-list-documents      -> document-list
  document-get-document / -update-document / -delete-...  -> document-detail
  file-upload-file                                        -> file-list (POST)
  file-get-file / file-delete-file                        -> file-detail
  file-download-file                                      -> file-download
"""

from rest_framework.routers import SimpleRouter

from document.adapter.views.document_data_viewsets import DocumentDataViewSet
from document.adapter.views.file_data_viewsets import FileDataViewSet

router = SimpleRouter()
router.register(r"documents", DocumentDataViewSet, basename="document")
router.register(r"files", FileDataViewSet, basename="file")

urlpatterns = router.urls
