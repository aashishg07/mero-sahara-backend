import pytest
from django.urls import reverse
from rest_framework.test import APIClient


@pytest.mark.django_db
class TestDocumentDataAPI:
    def setup_method(self):
        self.client = APIClient()

    def test_create_document_unauthenticated_returns_401(self):
        """Unauthenticated request returns 401."""
        response = self.client.post(
            reverse("document-list"),
            {
                "name": "Test Doc",
            },
        )
        assert response.status_code == 401

    def test_list_documents_unauthenticated_returns_401(self):
        """Unauthenticated list returns 401."""
        response = self.client.get(reverse("document-list"))
        assert response.status_code == 401
