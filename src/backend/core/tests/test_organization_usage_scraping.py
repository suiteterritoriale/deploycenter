"""Tests for the organization-by-organization scrape of usage metrics."""

import pytest
import responses
from responses import matchers

from core import factories, models
from core.tasks.metrics import (
    RETRY_ATTEMPTS,
    scrape_all_organization_usage_metrics,
    scrape_organization_usage_metrics,
)

pytestmark = pytest.mark.django_db

ENDPOINT = "https://drive.example.test/external_api/v1.0/metrics/usage/"


@pytest.fixture(name="pauses", autouse=True)
def fixture_pauses(monkeypatch):
    """Record the pauses between organizations instead of waiting."""
    pauses = []
    monkeypatch.setattr("core.tasks.metrics.time.sleep", pauses.append)
    return pauses


def _service(**config):
    """A service with a usage endpoint."""
    return factories.ServiceFactory(
        config={
            "usage_metrics_endpoint": ENDPOINT,
            "usage_metrics_auth_token": "usage_token",
            **config,
        }
    )


def _subscribe(service, siret, is_active=True):
    """An organization with the given SIRET, subscribed to the service."""
    organization = factories.OrganizationFactory(siret=siret)
    factories.ServiceSubscriptionFactory(
        organization=organization,
        service=service,
        operator=factories.OperatorFactory(),
        is_active=is_active,
    )
    return organization


def _mock_organization(siret, storage_used=None, status=200):
    """Mock the usage endpoint answering for one organization."""
    results = (
        []
        if storage_used is None
        else [
            {
                "account": {"type": "organization"},
                "siret": siret,
                "metrics": {"storage_used": storage_used},
            }
        ]
    )
    responses.get(
        ENDPOINT,
        status=status,
        json={"count": len(results), "results": results},
        match=[
            matchers.query_param_matcher(
                {
                    "account_type": "organization",
                    "account_id_key": "siret",
                    "account_id_value": siret,
                },
                strict_match=False,
            ),
            matchers.header_matcher({"Authorization": "Bearer usage_token"}),
        ],
    )


@responses.activate
def test_requests_each_subscribed_organization_and_stores_the_totals(pauses):
    """One request per organization with an active subscription and a SIRET."""
    service = _service()
    first = _subscribe(service, "11111111111111")
    second = _subscribe(service, "22222222222222")
    _subscribe(service, "33333333333333", is_active=False)
    _subscribe(service, "")
    _mock_organization("11111111111111", 1000)
    _mock_organization("22222222222222", 2000)

    result = scrape_organization_usage_metrics(service)

    assert len(responses.calls) == 2
    assert result["organizations"] == 2
    assert result["failed"] == 0
    stored = {
        metric.organization_id: (metric.value, metric.account.type)
        for metric in models.Metric.objects.select_related("account")
    }
    assert stored == {
        first.id: (1000, "organization"),
        second.id: (2000, "organization"),
    }
    # One pause between the two requests, none before the first.
    assert len(pauses) == 1


@responses.activate
def test_a_failing_organization_does_not_stop_the_others():
    """The failure is counted, and the other organizations are stored."""
    service = _service()
    failing = _subscribe(service, "11111111111111")
    working = _subscribe(service, "22222222222222")
    _mock_organization("11111111111111", status=500)
    _mock_organization("22222222222222", 2000)

    result = scrape_organization_usage_metrics(service)

    assert result["failed"] == 1
    assert list(models.Metric.objects.values_list("organization_id", flat=True)) == [
        working.id
    ]
    assert not models.Metric.objects.filter(organization=failing).exists()


@responses.activate
@pytest.mark.parametrize(
    "bad_value", ["lots", 10**20, "NaN", "1e1000000", "99999999999999.9999995"]
)
def test_an_organization_with_an_unstorable_value_is_counted_as_failed(bad_value):
    """It joins no batch: the others, before and after it, are still stored."""
    service = _service()
    before = _subscribe(service, "11111111111111")
    _subscribe(service, "22222222222222")
    after = _subscribe(service, "33333333333333")
    _mock_organization("11111111111111", 1000)
    _mock_organization("22222222222222", bad_value)
    _mock_organization("33333333333333", 3000)

    result = scrape_organization_usage_metrics(service)

    assert result["failed"] == 1
    assert set(models.Metric.objects.values_list("organization_id", flat=True)) == {
        before.id,
        after.id,
    }


@responses.activate
@pytest.mark.parametrize(
    "body",
    [
        "oops",
        12,
        {"results": "oops"},
        {"count": 1, "results": [None]},
        {"count": "1", "results": [{"siret": "11111111111111"}]},
        {"count": 1, "results": [{"metrics": {"storage_used": 1000}}]},
        {
            "count": 1,
            "results": [{"siret": 11111111111111, "metrics": {"storage_used": 1000}}],
        },
    ],
)
def test_a_malformed_response_is_counted_as_failed(body):
    """A body that is not a list of results naming their organization does not
    stop the others."""
    service = _service()
    _subscribe(service, "11111111111111")
    working = _subscribe(service, "22222222222222")
    responses.get(
        ENDPOINT,
        json=body,
        match=[
            matchers.query_param_matcher(
                {"account_id_value": "11111111111111"}, strict_match=False
            )
        ],
    )
    _mock_organization("22222222222222", 2000)

    result = scrape_organization_usage_metrics(service)

    assert result["failed"] == 1
    assert list(models.Metric.objects.values_list("organization_id", flat=True)) == [
        working.id
    ]


@responses.activate
@pytest.mark.parametrize(
    "account",
    [
        "oops",
        ["organization"],
        {"type": ["organization"]},
        {"type": "organization", "id": 12},
        {"type": "user", "id": "1", "email": 5},
        {"type": "x" * 51, "id": "1"},
        {"type": "user", "id": "x" * 256},
    ],
)
def test_an_invalid_account_is_counted_as_failed(account):
    """It joins no batch: the organizations after it are still stored."""
    service = _service()
    _subscribe(service, "11111111111111")
    working = _subscribe(service, "22222222222222")
    responses.get(
        ENDPOINT,
        json={
            "count": 1,
            "results": [
                {
                    "siret": "11111111111111",
                    "account": account,
                    "metrics": {"storage_used": 1000},
                }
            ],
        },
        match=[
            matchers.query_param_matcher(
                {"account_id_value": "11111111111111"}, strict_match=False
            )
        ],
    )
    _mock_organization("22222222222222", 2000)

    result = scrape_organization_usage_metrics(service)

    assert result["failed"] == 1
    assert list(models.Metric.objects.values_list("organization_id", flat=True)) == [
        working.id
    ]


@responses.activate
def test_an_answer_about_another_organization_is_rejected():
    """The values are only stored for the organization requested."""
    service = _service()
    _subscribe(service, "11111111111111")
    other = _subscribe(service, "22222222222222")
    responses.get(
        ENDPOINT,
        json={
            "count": 1,
            "results": [
                {
                    "siret": "22222222222222",
                    "account": {"type": "organization"},
                    "metrics": {"storage_used": 1000},
                }
            ],
        },
        match=[
            matchers.query_param_matcher(
                {"account_id_value": "11111111111111"}, strict_match=False
            )
        ],
    )
    _mock_organization("22222222222222", 2000)

    result = scrape_organization_usage_metrics(service)

    assert result["failed"] == 1
    assert models.Metric.objects.get().organization == other
    assert models.Metric.objects.get().value == 2000


@responses.activate
def test_a_metric_name_too_long_is_counted_as_failed():
    """The name must fit in Metric.key, or the whole batch would fail."""
    service = _service()
    _subscribe(service, "11111111111111")
    working = _subscribe(service, "22222222222222")
    responses.get(
        ENDPOINT,
        json={
            "count": 1,
            "results": [
                {
                    "siret": "11111111111111",
                    "account": {"type": "organization"},
                    "metrics": {"x" * 256: 1000},
                }
            ],
        },
        match=[
            matchers.query_param_matcher(
                {"account_id_value": "11111111111111"}, strict_match=False
            )
        ],
    )
    _mock_organization("22222222222222", 2000)

    result = scrape_organization_usage_metrics(service)

    assert result["failed"] == 1
    assert models.Metric.objects.get().organization == working


@responses.activate
@pytest.mark.parametrize(
    "account",
    [
        # Its email update clashes with the other account.
        {"type": "user", "id": "first", "email": "second@example.test"},
        {"type": "user", "id": "new", "email": "not an email"},
    ],
)
def test_an_account_that_cannot_be_saved_only_skips_its_item(account):
    """The other organizations of the batch are still stored."""
    service = _service(trusted_account_binding=True)
    conflicting = _subscribe(service, "11111111111111")
    working = _subscribe(service, "22222222222222")
    for external_id in ("first", "second"):
        factories.AccountFactory(
            organization=conflicting,
            type="user",
            external_id=external_id,
            email=f"{external_id}@example.test",
        )
    responses.get(
        ENDPOINT,
        json={
            "count": 1,
            "results": [
                {
                    "siret": "11111111111111",
                    "account": account,
                    "metrics": {"storage_used": 1000},
                }
            ],
        },
        match=[
            matchers.query_param_matcher(
                {"account_id_value": "11111111111111"}, strict_match=False
            )
        ],
    )
    _mock_organization("22222222222222", 2000)

    scrape_organization_usage_metrics(service)

    assert models.Metric.objects.get().organization == working


@responses.activate
def test_the_largest_storable_value_is_accepted():
    """The limit applies after rounding to the stored decimals."""
    service = _service()
    _subscribe(service, "11111111111111")
    _mock_organization("11111111111111", "99999999999999.999999")

    result = scrape_organization_usage_metrics(service)

    assert result["failed"] == 0
    assert str(models.Metric.objects.get().value) == "99999999999999.999999"


@responses.activate
def test_a_failure_keeps_the_value_already_stored():
    """The stored value is neither removed nor changed by a failing request."""
    service = _service()
    organization = _subscribe(service, "11111111111111")
    account = factories.AccountFactory(organization=organization, type="organization")
    factories.MetricFactory(
        service=service,
        organization=organization,
        account=account,
        key="storage_used",
        value=1500,
    )
    _mock_organization("11111111111111", status=500)

    scrape_organization_usage_metrics(service)

    assert models.Metric.objects.get().value == 1500


@responses.activate
def test_without_usage_endpoint_nothing_is_requested():
    """A service with no usage endpoint is reported, not requested."""
    service = factories.ServiceFactory(config={"usage_metrics_org_scrape": True})
    _subscribe(service, "11111111111111")

    result = scrape_organization_usage_metrics(service)

    assert result["status"] == "error"
    assert len(responses.calls) == 0


@responses.activate
def test_task_only_scrapes_the_services_that_opted_in():
    """Services need `usage_metrics_org_scrape` in their config."""
    opted_in = _service(usage_metrics_org_scrape=True)
    not_opted_in = _service()
    inactive = _service(usage_metrics_org_scrape=True)
    models.Service.objects.filter(pk=inactive.pk).update(is_active=False)
    for siret, service in (
        ("11111111111111", opted_in),
        ("22222222222222", not_opted_in),
        ("33333333333333", inactive),
    ):
        _subscribe(service, siret)
    _mock_organization("11111111111111", 1000)

    result = scrape_all_organization_usage_metrics()

    assert [row["service"] for row in result["service_results"]] == [str(opted_in)]
    assert len(responses.calls) == 1


@responses.activate
def test_a_transient_error_is_retried():
    """A 503 followed by an answer stores the answer."""
    service = _service()
    organization = _subscribe(service, "11111111111111")
    _mock_organization("11111111111111", status=503)
    _mock_organization("11111111111111", 1000)

    result = scrape_organization_usage_metrics(service)

    assert len(responses.calls) == 2
    assert result["failed"] == 0
    assert models.Metric.objects.get(organization=organization).value == 1000


@responses.activate
def test_retries_are_bounded():
    """An organization still failing after the retries is counted as failed."""
    service = _service()
    _subscribe(service, "11111111111111")
    _mock_organization("11111111111111", status=500)

    result = scrape_organization_usage_metrics(service)

    assert len(responses.calls) == 1 + RETRY_ATTEMPTS
    assert result["failed"] == 1


@responses.activate
def test_a_client_error_is_not_retried():
    """A 4xx is about the request, retrying it would not help."""
    service = _service()
    _subscribe(service, "11111111111111")
    _mock_organization("11111111111111", status=404)

    result = scrape_organization_usage_metrics(service)

    assert len(responses.calls) == 1
    assert result["failed"] == 1


@responses.activate
def test_stops_requesting_a_service_failing_in_a_row(monkeypatch):
    """The organizations after too many failures in a row are skipped."""
    monkeypatch.setattr("core.tasks.metrics.MAX_CONSECUTIVE_FAILURES", 2)
    service = _service()
    for siret in ("11111111111111", "22222222222222", "33333333333333"):
        _subscribe(service, siret)
        _mock_organization(siret, status=503)

    result = scrape_organization_usage_metrics(service)

    assert len(responses.calls) == 2 * (1 + RETRY_ATTEMPTS)
    assert result["status"] == "error"
    assert result["failed"] == 2
    assert result["skipped"] == 1


@responses.activate
def test_a_success_resets_the_failures_in_a_row(monkeypatch):
    """Failures separated by an answer do not stop the scrape."""
    monkeypatch.setattr("core.tasks.metrics.MAX_CONSECUTIVE_FAILURES", 2)
    service = _service()
    for siret, status in (
        ("11111111111111", 503),
        ("22222222222222", 200),
        ("33333333333333", 503),
        ("44444444444444", 200),
    ):
        _subscribe(service, siret)
        _mock_organization(siret, 1000, status=status)

    result = scrape_organization_usage_metrics(service)

    assert result["status"] == "success"
    assert result["failed"] == 2
    assert result["skipped"] == 0


@responses.activate
@pytest.mark.parametrize("status", [400, 404])
def test_failures_about_one_organization_do_not_stop_the_scrape(monkeypatch, status):
    """A 4xx shows the service is answering: the others are still requested."""
    monkeypatch.setattr("core.tasks.metrics.MAX_CONSECUTIVE_FAILURES", 2)
    service = _service()
    for siret in ("11111111111111", "22222222222222", "33333333333333"):
        _subscribe(service, siret)
        _mock_organization(siret, status=status)

    result = scrape_organization_usage_metrics(service)

    assert len(responses.calls) == 3
    assert result["failed"] == 3
    assert result["skipped"] == 0
