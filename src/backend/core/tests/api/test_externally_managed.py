"""Subscriptions of an externally managed service only change through the
operator's API key (or the Django admin, which does not use the API)."""

import pytest
from rest_framework.test import APIClient

from core import factories, models

pytestmark = pytest.mark.django_db

OPERATOR_KEY = "operator-key"


def _setup(externally_managed=True, with_subscription=True):
    operator = factories.OperatorFactory(external_management_api_key=OPERATOR_KEY)
    organization = factories.OrganizationFactory()
    factories.OperatorOrganizationRoleFactory(
        operator=operator, organization=organization
    )
    service = factories.ServiceFactory(type="drive")
    factories.OperatorServiceConfigFactory(
        operator=operator, service=service, externally_managed=externally_managed
    )
    subscription = None
    if with_subscription:
        subscription = factories.ServiceSubscriptionFactory(
            operator=operator, organization=organization, service=service
        )
    url = (
        f"/api/v1.0/operators/{operator.id}/organizations/{organization.id}"
        f"/services/{service.id}/subscription/"
    )
    return operator, subscription, url


def _user_client(operator, **user_kwargs):
    user = factories.UserFactory(**user_kwargs)
    factories.UserOperatorRoleFactory(user=user, operator=operator, role="admin")
    client = APIClient()
    client.force_login(user)
    return client


def _key_client():
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {OPERATOR_KEY}")
    return client


@pytest.mark.parametrize("is_superuser", [False, True])
@pytest.mark.parametrize("with_subscription", [False, True])
def test_externally_managed_subscription_refuses_user_patch(
    is_superuser, with_subscription
):
    """Neither creating nor changing the subscription, even as a superuser."""
    operator, _subscription, url = _setup(with_subscription=with_subscription)
    client = _user_client(operator, is_superuser=is_superuser)

    response = client.patch(url, {"is_active": False}, format="json")

    assert response.status_code == 403
    assert models.ServiceSubscription.objects.count() == int(with_subscription)
    if with_subscription:
        assert models.ServiceSubscription.objects.get().is_active


@pytest.mark.parametrize("is_superuser", [False, True])
def test_externally_managed_subscription_refuses_user_delete(is_superuser):
    """Deleting the subscription is refused too."""
    operator, _subscription, url = _setup()
    client = _user_client(operator, is_superuser=is_superuser)

    assert client.delete(url).status_code == 403
    assert models.ServiceSubscription.objects.exists()


@pytest.mark.parametrize("is_superuser", [False, True])
def test_externally_managed_subscription_refuses_user_entitlement_patch(
    is_superuser,
):
    """And so is changing one of its entitlements directly."""
    operator, subscription, _url = _setup()
    entitlement = factories.EntitlementFactory(
        service_subscription=subscription, config={"max_storage": 1000}
    )
    client = _user_client(operator, is_superuser=is_superuser)

    response = client.patch(
        f"/api/v1.0/entitlements/{entitlement.id}/",
        {"config": {"max_storage": 2000}},
        format="json",
    )

    assert response.status_code == 403
    entitlement.refresh_from_db()
    assert entitlement.config == {"max_storage": 1000}


def test_externally_managed_subscription_accepts_operator_key():
    """The operator's own system creates, changes and deletes it."""
    _operator, _subscription, url = _setup(with_subscription=False)
    client = _key_client()

    assert client.patch(url, {"is_active": True}, format="json").status_code == 201
    assert client.patch(url, {"is_active": False}, format="json").status_code == 200
    assert not models.ServiceSubscription.objects.get().is_active
    assert client.delete(url).status_code == 204
    assert not models.ServiceSubscription.objects.exists()


def test_not_externally_managed_subscription_accepts_users():
    """Without the flag, users keep changing subscriptions."""
    operator, _subscription, url = _setup(externally_managed=False)
    client = _user_client(operator)

    assert client.patch(url, {"is_active": False}, format="json").status_code == 200
    assert client.delete(url).status_code == 204
