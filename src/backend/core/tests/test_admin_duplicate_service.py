"""Tests for the "Duplicate selected services" admin action."""

from django.test import Client
from django.urls import reverse

import pytest

from core import factories, models

pytestmark = pytest.mark.django_db


def test_duplicate_service_does_not_copy_api_keys():
    """A copy must not authenticate as the original."""
    service = factories.ServiceFactory(
        name="Drive",
        external_management_api_key="management-key",
        config={"entitlements_api_key": "entitlements-key", "other": "kept"},
    )
    client = Client()
    client.force_login(factories.UserFactory(is_staff=True, is_superuser=True))

    response = client.post(
        reverse("admin:core_service_changelist"),
        {"action": "duplicate_service", "_selected_action": [str(service.pk)]},
    )

    assert response.status_code == 302
    copy = models.Service.objects.get(name="Drive (copy)")
    assert copy.external_management_api_key is None
    assert copy.config == {"other": "kept"}
    service.refresh_from_db()
    assert service.external_management_api_key == "management-key"
    assert service.config["entitlements_api_key"] == "entitlements-key"
