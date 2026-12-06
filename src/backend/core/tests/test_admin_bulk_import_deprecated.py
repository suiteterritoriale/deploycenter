"""The admin bulk import of operator organization roles is deprecated."""

from django.test import Client
from django.urls import reverse

import pytest

from core import factories

pytestmark = pytest.mark.django_db


def _superuser_client():
    client = Client()
    client.force_login(factories.UserFactory(is_staff=True, is_superuser=True))
    return client


def test_bulk_import_page_warns_that_it_is_deprecated():
    """The form still works, under a warning pointing to the new page."""
    response = _superuser_client().get(
        reverse("admin:core_operatororganizationrole_bulk_import")
    )

    content = response.content.decode()
    assert response.status_code == 200
    assert "Bulk Import SIRETs/SIRENs/INSEE (deprecated)" in content
    assert "This page is deprecated" in content
    assert "Add organizations" in content


def test_changelist_link_is_marked_deprecated():
    """The entry point to the form says so too."""
    response = _superuser_client().get(
        reverse("admin:core_operatororganizationrole_changelist")
    )

    assert "(deprecated)" in response.content.decode()
