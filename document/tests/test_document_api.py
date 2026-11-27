"""HTTP coverage for DocumentDataViewSet and FileDataViewSet.

The module had entity unit tests and two narrow regression suites, but no
systematic API coverage: no 401, no 403, no 404, no 409. Every action on both
viewsets is RBAC-gated, and the gates were entirely unexercised.
"""

import pytest
from django.urls import reverse

from document.models import DocumentData, DocumentFile, FileData


def _url(name, **kwargs):
    return reverse(name, kwargs=kwargs) if kwargs else reverse(name)


@pytest.mark.django_db
class TestDocumentCreate:
    def test_unauthenticated_returns_401(self, api_client):
        response = api_client.post(_url("document-list"), {"name": "D"})

        assert response.status_code == 401
        assert not DocumentData.objects.exists()

    def test_without_permission_returns_403(self, api_client, test_user):
        api_client.force_authenticate(user=test_user)

        response = api_client.post(_url("document-list"), {"name": "D"})

        assert response.status_code == 403
        assert not DocumentData.objects.exists()

    def test_with_permission_returns_201(self, api_client, test_user, document_create_permission):
        api_client.force_authenticate(user=test_user)

        response = api_client.post(
            _url("document-list"),
            {"name": "Annual report", "title": "2026", "description": "d"},
        )

        assert response.status_code == 201
        assert DocumentData.objects.filter(name="Annual report").exists()

    def test_missing_name_returns_400(self, api_client, test_user, document_create_permission):
        api_client.force_authenticate(user=test_user)

        response = api_client.post(_url("document-list"), {"title": "no name"})

        assert response.status_code == 400

    def test_duplicate_name_returns_409(
        self, api_client, test_user, document_create_permission, sample_document
    ):
        """DocumentData.name carries a UniqueConstraint across the whole table."""
        api_client.force_authenticate(user=test_user)

        response = api_client.post(_url("document-list"), {"name": sample_document.name})

        assert response.status_code == 409


@pytest.mark.django_db
class TestDocumentRead:
    def test_list_unauthenticated_returns_401(self, api_client):
        assert api_client.get(_url("document-list")).status_code == 401

    def test_list_without_permission_returns_403(self, api_client, test_user):
        api_client.force_authenticate(user=test_user)

        assert api_client.get(_url("document-list")).status_code == 403

    def test_list_returns_pagination_envelope(
        self, api_client, test_user, document_view_permission, sample_document
    ):
        api_client.force_authenticate(user=test_user)

        response = api_client.get(_url("document-list"))

        assert response.status_code == 200
        for key in ("links", "total_pages", "count", "current_page", "page_size", "results"):
            assert key in response.data

    def test_detail_returns_200(
        self, api_client, test_user, document_view_permission, sample_document
    ):
        api_client.force_authenticate(user=test_user)

        response = api_client.get(_url("document-detail", pk=sample_document.id))

        assert response.status_code == 200

    def test_detail_of_missing_document_returns_404(
        self, api_client, test_user, document_view_permission
    ):
        api_client.force_authenticate(user=test_user)

        response = api_client.get(_url("document-detail", pk=999999))

        assert response.status_code == 404

    def test_view_permission_does_not_grant_delete(
        self, api_client, test_user, document_view_permission, sample_document
    ):
        api_client.force_authenticate(user=test_user)

        response = api_client.delete(_url("document-detail", pk=sample_document.id))

        assert response.status_code == 403
        assert DocumentData.objects.filter(id=sample_document.id).exists()


@pytest.mark.django_db
class TestFileEndpoints:
    def test_upload_unauthenticated_returns_401(self, api_client):
        assert api_client.post(_url("file-list")).status_code == 401

    def test_upload_without_permission_returns_403(self, api_client, test_user):
        api_client.force_authenticate(user=test_user)

        assert api_client.post(_url("file-list")).status_code == 403

    def test_detail_unauthenticated_returns_401(self, api_client, sample_file):
        assert api_client.get(_url("file-detail", pk=sample_file.id)).status_code == 401

    def test_detail_without_permission_returns_403(self, api_client, test_user, sample_file):
        api_client.force_authenticate(user=test_user)

        assert api_client.get(_url("file-detail", pk=sample_file.id)).status_code == 403

    def test_detail_returns_200(self, api_client, test_user, document_view_permission, sample_file):
        api_client.force_authenticate(user=test_user)

        response = api_client.get(_url("file-detail", pk=sample_file.id))

        assert response.status_code == 200

    def test_detail_of_missing_file_returns_404(
        self, api_client, test_user, document_view_permission
    ):
        api_client.force_authenticate(user=test_user)

        response = api_client.get(_url("file-detail", pk=999999))

        assert response.status_code == 404

    def test_view_permission_does_not_grant_delete(
        self, api_client, test_user, document_view_permission, sample_file
    ):
        api_client.force_authenticate(user=test_user)

        response = api_client.delete(_url("file-detail", pk=sample_file.id))

        assert response.status_code == 403


@pytest.mark.django_db
class TestFileAttachment:
    def test_attach_requires_edit_permission(
        self, api_client, test_user, document_view_permission, sample_document, sample_file
    ):
        api_client.force_authenticate(user=test_user)

        response = api_client.post(
            _url("document-attach-file", pk=sample_document.id), {"file_id": sample_file.id}
        )

        assert response.status_code == 403
        assert not DocumentFile.objects.exists()

    def test_attach_missing_file_returns_404(self, api_client, test_user, sample_document):
        from document.tests.conftest import _grant

        _grant(test_user, "document_can_edit", "Can edit documents")
        api_client.force_authenticate(user=test_user)

        response = api_client.post(
            _url("document-attach-file", pk=sample_document.id), {"file_id": 999999}
        )

        assert response.status_code == 404

    def test_attach_then_remove(self, api_client, test_user, sample_document, sample_file):
        from document.tests.conftest import _grant

        _grant(test_user, "document_can_edit", "Can edit documents")
        api_client.force_authenticate(user=test_user)

        attach = api_client.post(
            _url("document-attach-file", pk=sample_document.id), {"file_id": sample_file.id}
        )
        assert attach.status_code in (200, 201)
        assert DocumentFile.objects.filter(
            document_id=sample_document.id, file_id=sample_file.id
        ).exists()

        remove = api_client.delete(
            reverse(
                "document-remove-file",
                kwargs={"pk": sample_document.id, "file_id": sample_file.id},
            )
        )
        assert remove.status_code in (200, 204)
        assert not DocumentFile.objects.filter(
            document_id=sample_document.id, file_id=sample_file.id
        ).exists()

    def test_attaching_the_same_file_twice_is_idempotent(
        self, api_client, test_user, sample_document, sample_file
    ):
        """Attach is deliberately idempotent (get_or_create in the repository),
        so a repeated call succeeds rather than 409-ing — but it must not create
        a second row, which DocumentFile's (document, file) uniqueness also
        guarantees at the database level."""
        from document.tests.conftest import _grant

        _grant(test_user, "document_can_edit", "Can edit documents")
        api_client.force_authenticate(user=test_user)
        url = _url("document-attach-file", pk=sample_document.id)
        assert api_client.post(url, {"file_id": sample_file.id}).status_code in (200, 201)

        response = api_client.post(url, {"file_id": sample_file.id})

        assert response.status_code in (200, 201)
        assert (
            DocumentFile.objects.filter(
                document_id=sample_document.id, file_id=sample_file.id
            ).count()
            == 1
        )


@pytest.mark.django_db
class TestSoftDelete:
    def test_deleted_document_leaves_the_default_queryset(
        self, api_client, test_user, sample_document
    ):
        from document.tests.conftest import _grant

        _grant(test_user, "document_can_delete", "Can delete documents")
        api_client.force_authenticate(user=test_user)

        response = api_client.delete(_url("document-detail", pk=sample_document.id))

        assert response.status_code in (200, 204)
        assert not DocumentData.objects.filter(id=sample_document.id).exists()
        assert DocumentData.objects.all_with_deleted().filter(id=sample_document.id).exists()

    def test_deleted_file_leaves_the_default_queryset(self, api_client, test_user, sample_file):
        from document.tests.conftest import _grant

        _grant(test_user, "document_can_delete", "Can delete documents")
        api_client.force_authenticate(user=test_user)

        response = api_client.delete(_url("file-detail", pk=sample_file.id))

        assert response.status_code in (200, 204)
        assert not FileData.objects.filter(id=sample_file.id).exists()
