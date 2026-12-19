"""Tests for the daily history of organization-level metrics."""

import datetime
from decimal import Decimal

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

import pytest

from core import factories, models
from core.tasks.history import (
    MAX_CARRIED_GAP_DAYS,
    STALE_ALERT_DAYS,
    record_metric_history,
    record_service_metric_history,
)

pytestmark = pytest.mark.django_db

KEYS = ["storage_used"]
TODAY = datetime.date(2026, 12, 1)


def _subscribed(service, operator=None, is_active=True):
    """Return an organization with a subscription to the service."""
    organization = factories.OrganizationFactory()
    factories.ServiceSubscriptionFactory(
        organization=organization,
        service=service,
        operator=operator or factories.OperatorFactory(),
        is_active=is_active,
    )
    return organization


def _metric(service, organization, value, account=None, key="storage_used", on=TODAY):
    """Create a metric last refreshed on the given day."""
    metric = factories.MetricFactory(
        service=service,
        organization=organization,
        account=account,
        key=key,
        value=value,
    )
    # The timestamp is set on creation whatever the factory passes.
    models.Metric.objects.filter(pk=metric.pk).update(
        timestamp=datetime.datetime.combine(
            on, datetime.time(2), tzinfo=datetime.timezone.utc
        )
    )
    return metric


def _history(service, organization, date, value, operator, is_carried=False):
    """Create a history row."""
    return models.MetricHistory.objects.create(
        service=service,
        organization=organization,
        operator=operator,
        key="storage_used",
        date=date,
        value=value,
        is_carried=is_carried,
    )


def _rows(service):
    """Return the history of the service as {(organization, date): (value, carried)}."""
    return {
        (row.organization_id, row.date): (row.value, row.is_carried)
        for row in models.MetricHistory.objects.filter(service=service)
    }


def test_records_the_value_measured_today():
    """The current org-level value is recorded for the day, with the operator."""
    service = factories.ServiceFactory()
    operator = factories.OperatorFactory()
    organization = _subscribed(service, operator)
    _metric(service, organization, 1500)

    result = record_service_metric_history(service, KEYS, TODAY)

    row = models.MetricHistory.objects.get()
    assert (row.date, row.key, row.value) == (TODAY, "storage_used", Decimal(1500))
    assert row.is_carried is False
    assert row.operator == operator
    assert row.organization == organization
    assert result["rows"] == 1
    assert result["carried"] == 0


def test_rerun_overwrites_the_day():
    """Running twice on a day leaves one row, holding the latest value."""
    service = factories.ServiceFactory()
    organization = _subscribed(service)
    metric = _metric(service, organization, 1500)
    record_service_metric_history(service, KEYS, TODAY)

    models.Metric.objects.filter(pk=metric.pk).update(value=1800)
    record_service_metric_history(service, KEYS, TODAY)

    assert _rows(service) == {(organization.id, TODAY): (Decimal(1800), False)}


def test_account_level_and_other_keys_are_ignored():
    """Only org-level rows of the history keys are recorded."""
    service = factories.ServiceFactory()
    organization = _subscribed(service)
    user = factories.AccountFactory(organization=organization, type="user")
    _metric(service, organization, 10, account=user)
    _metric(service, organization, 20, key="tu")

    record_service_metric_history(service, KEYS, TODAY)

    assert not models.MetricHistory.objects.exists()


def test_organization_account_is_used_and_loses_to_account_less_row():
    """Usage endpoint rows (organization account) count, the metrics endpoint wins."""
    service = factories.ServiceFactory()
    yesterday = TODAY - datetime.timedelta(days=1)
    only_usage = _subscribed(service)
    account_less_newer = _subscribed(service)
    account_less_older = _subscribed(service)
    for organization, usage_on in (
        (only_usage, TODAY),
        (account_less_newer, yesterday),
        (account_less_older, TODAY),
    ):
        account = factories.AccountFactory(
            organization=organization, type="organization"
        )
        _metric(service, organization, 111, account=account, on=usage_on)
    _metric(service, account_less_newer, 222, on=TODAY)
    _metric(service, account_less_older, 333, on=yesterday)

    record_service_metric_history(service, KEYS, TODAY)

    assert _rows(service) == {
        (only_usage.id, TODAY): (Decimal(111), False),
        (account_less_newer.id, TODAY): (Decimal(222), False),
        (account_less_older.id, TODAY): (Decimal(333), True),
    }


def test_inactive_and_missing_subscriptions_are_not_recorded():
    """Only organizations with an active subscription to the service are recorded."""
    service = factories.ServiceFactory()
    operator = factories.OperatorFactory()
    inactive = _subscribed(service, operator, is_active=False)
    other_service = factories.ServiceFactory()
    other = _subscribed(other_service)
    unsubscribed = factories.OrganizationFactory()
    for organization in (inactive, other, unsubscribed):
        _metric(service, organization, 100)
    # Recorded while it was still active: nothing is carried over after.
    yesterday = TODAY - datetime.timedelta(days=1)
    _history(service, inactive, yesterday, 100, operator)

    record_service_metric_history(service, KEYS, TODAY)

    assert _rows(service) == {(inactive.id, yesterday): (Decimal(100), False)}


def test_value_measured_earlier_is_flagged_carried():
    """A value the scrape did not refresh today is still recorded, as carried."""
    service = factories.ServiceFactory()
    organization = _subscribed(service)
    _metric(service, organization, 900, on=TODAY - datetime.timedelta(days=1))

    result = record_service_metric_history(service, KEYS, TODAY)

    assert _rows(service) == {(organization.id, TODAY): (Decimal(900), True)}
    assert result["carried"] == 1


def test_missing_metric_carries_the_previous_day():
    """Without a Metric row (dropped by the sweep), yesterday's value is billed."""
    service = factories.ServiceFactory()
    operator = factories.OperatorFactory()
    organization = _subscribed(service, operator)
    yesterday = TODAY - datetime.timedelta(days=1)
    _history(service, organization, yesterday, 700, operator)

    record_service_metric_history(service, KEYS, TODAY)

    assert _rows(service) == {
        (organization.id, yesterday): (Decimal(700), False),
        (organization.id, TODAY): (Decimal(700), True),
    }


def test_rerun_without_metric_keeps_the_value_recorded_today():
    """A value measured earlier today is not replaced by yesterday's."""
    service = factories.ServiceFactory()
    operator = factories.OperatorFactory()
    organization = _subscribed(service, operator)
    yesterday = TODAY - datetime.timedelta(days=1)
    _history(service, organization, yesterday, 700, operator)
    _metric(service, organization, 900)
    record_service_metric_history(service, KEYS, TODAY)

    models.Metric.objects.all().delete()
    record_service_metric_history(service, KEYS, TODAY)

    assert _rows(service) == {
        (organization.id, yesterday): (Decimal(700), False),
        (organization.id, TODAY): (Decimal(900), False),
    }


def test_value_not_measured_for_days_is_reported(caplog):
    """An error names the organizations whose value is too old."""
    service = factories.ServiceFactory()
    organization = _subscribed(service)
    _metric(
        service,
        organization,
        900,
        on=TODAY - datetime.timedelta(days=STALE_ALERT_DAYS + 1),
    )

    result = record_service_metric_history(service, KEYS, TODAY)

    assert result["stale"] == 1
    errors = [r for r in caplog.records if r.levelname == "ERROR"]
    assert len(errors) == 1
    assert organization.siret in errors[0].getMessage()


def test_value_measured_recently_is_not_reported(caplog):
    """A value carried for a few days only is not an error."""
    service = factories.ServiceFactory()
    organization = _subscribed(service)
    _metric(
        service, organization, 900, on=TODAY - datetime.timedelta(days=STALE_ALERT_DAYS)
    )

    result = record_service_metric_history(service, KEYS, TODAY)

    assert result["carried"] == 1
    assert result["stale"] == 0
    assert not [r for r in caplog.records if r.levelname == "ERROR"]


@pytest.mark.parametrize(
    "days_ago, stale", [(STALE_ALERT_DAYS, 0), (STALE_ALERT_DAYS + 1, 1)]
)
def test_without_metric_the_last_measured_day_is_the_last_one_not_carried(
    days_ago, stale
):
    """Carried rows in between do not count as measurements."""
    service = factories.ServiceFactory()
    operator = factories.OperatorFactory()
    organization = _subscribed(service, operator)
    _history(
        service, organization, TODAY - datetime.timedelta(days=days_ago), 700, operator
    )
    for offset in range(1, days_ago):
        _history(
            service,
            organization,
            TODAY - datetime.timedelta(days=offset),
            700,
            operator,
            is_carried=True,
        )

    result = record_service_metric_history(service, KEYS, TODAY)

    assert result["stale"] == stale


def test_days_missed_since_the_last_run_are_filled():
    """After an outage, the days in between carry the last value before it."""
    service = factories.ServiceFactory()
    operator = factories.OperatorFactory()
    organization = _subscribed(service, operator)
    last = TODAY - datetime.timedelta(days=3)
    _history(service, organization, last, 500, operator)
    _metric(service, organization, 800)

    record_service_metric_history(service, KEYS, TODAY)

    assert _rows(service) == {
        (organization.id, last): (Decimal(500), False),
        (organization.id, last + datetime.timedelta(days=1)): (Decimal(500), True),
        (organization.id, last + datetime.timedelta(days=2)): (Decimal(500), True),
        (organization.id, TODAY): (Decimal(800), False),
    }


def test_gap_longer_than_the_limit_is_not_filled():
    """A pair last recorded long ago starts over: nothing is billed for the gap."""
    service = factories.ServiceFactory()
    operator = factories.OperatorFactory()
    carried_only = _subscribed(service, operator)
    measured = _subscribed(service, operator)
    last = TODAY - datetime.timedelta(days=MAX_CARRIED_GAP_DAYS + 2)
    _history(service, carried_only, last, 500, operator)
    _history(service, measured, last, 500, operator)
    _metric(service, measured, 800)

    record_service_metric_history(service, KEYS, TODAY)

    assert _rows(service) == {
        (carried_only.id, last): (Decimal(500), False),
        (measured.id, last): (Decimal(500), False),
        (measured.id, TODAY): (Decimal(800), False),
    }


def test_operator_is_the_one_running_the_subscription_that_day():
    """A transferred subscription is recorded for its new operator from then on."""
    service = factories.ServiceFactory()
    first = factories.OperatorFactory()
    second = factories.OperatorFactory()
    organization = _subscribed(service, first)
    _metric(service, organization, 100)
    last_run = TODAY - datetime.timedelta(days=3)
    record_service_metric_history(service, KEYS, last_run)

    models.ServiceSubscription.objects.filter(organization=organization).update(
        operator=second
    )
    record_service_metric_history(service, KEYS, TODAY)

    operators = {
        row.date: row.operator
        for row in models.MetricHistory.objects.filter(organization=organization)
    }
    # The days no run recorded are not given to the new operator: the transfer
    # date is unknown, so they stay with the one that ran it last.
    assert operators == {
        last_run: first,
        last_run + datetime.timedelta(days=1): first,
        last_run + datetime.timedelta(days=2): first,
        TODAY: second,
    }


def test_filled_days_are_billed_at_the_previous_operators_price():
    """The fee of a filled day follows the operator it is attributed to."""
    service = factories.ServiceFactory(config={"price_eur_per_gb_month": "0.10"})
    first = factories.OperatorFactory()
    second = factories.OperatorFactory()
    factories.OperatorServiceConfigFactory(
        operator=second,
        service=service,
        config_override={"price_eur_per_gb_month": "0.20"},
    )
    organization = _subscribed(service, first)
    _metric(service, organization, 1_000_000_000)
    last_run = TODAY - datetime.timedelta(days=2)
    record_service_metric_history(service, KEYS, last_run)

    models.ServiceSubscription.objects.filter(organization=organization).update(
        operator=second
    )
    record_service_metric_history(service, KEYS, TODAY)

    assert _fees(service) == {
        last_run: _daily_fee(1, "0.10"),
        last_run + datetime.timedelta(days=1): _daily_fee(1, "0.10"),
        TODAY: _daily_fee(1, "0.20"),
    }


def _daily_fee(gigabytes, monthly_price):
    """The fee of a day: the monthly price is spread over 365.25 / 12 days."""
    return (
        Decimal(gigabytes) * Decimal(monthly_price) * 12 / Decimal("365.25")
    ).quantize(Decimal("1e-10"))


def _fees(service):
    """Return the fees of the service as {date: fee}."""
    return {
        row.date: row.fee
        for row in models.MetricHistory.objects.filter(service=service)
    }


def test_fee_follows_the_price_in_the_service_config():
    """The fee is the GB stored (decimal) at the monthly price, pro-rated daily."""
    service = factories.ServiceFactory(config={"price_eur_per_gb_month": "0.10"})
    organization = _subscribed(service)
    _metric(service, organization, 2_000_000_000)

    record_service_metric_history(service, KEYS, TODAY)

    assert _fees(service) == {TODAY: _daily_fee(2, "0.10")}


def test_fee_uses_the_price_configured_when_recording():
    """A price changed after the service was loaded is the one used."""
    service = factories.ServiceFactory(config={"price_eur_per_gb_month": "0.10"})
    _metric(service, _subscribed(service), 1_000_000_000)
    models.Service.objects.filter(pk=service.pk).update(
        config={"price_eur_per_gb_month": "0.20"}
    )

    record_service_metric_history(service, KEYS, TODAY)

    assert _fees(service) == {TODAY: _daily_fee(1, "0.20")}


def test_operator_config_override_replaces_the_price():
    """An operator can have its own price for a service."""
    service = factories.ServiceFactory(config={"price_eur_per_gb_month": "0.10"})
    standard = factories.OperatorFactory()
    negotiated = factories.OperatorFactory()
    factories.OperatorServiceConfigFactory(
        operator=negotiated,
        service=service,
        config_override={"price_eur_per_gb_month": "0.05"},
    )
    for operator in (standard, negotiated):
        _metric(service, _subscribed(service, operator), 1_000_000_000)

    record_service_metric_history(service, KEYS, TODAY)

    fees = {row.operator_id: row.fee for row in models.MetricHistory.objects.all()}
    assert fees == {
        standard.id: _daily_fee(1, "0.10"),
        negotiated.id: _daily_fee(1, "0.05"),
    }


@pytest.mark.parametrize(
    "config",
    [
        {},
        {"price_eur_per_gb_month": "free"},
        {"price_eur_per_gb_month": "NaN"},
        {"price_eur_per_gb_month": "Infinity"},
    ],
)
def test_no_valid_price_leaves_the_fee_empty(config):
    """Without a usable price the usage is still recorded, with no fee."""
    service = factories.ServiceFactory(config=config)
    _metric(service, _subscribed(service), 1_000_000_000)

    record_service_metric_history(service, KEYS, TODAY)

    assert _fees(service) == {TODAY: None}


def test_carried_days_are_billed():
    """A carried value has a fee like a measured one."""
    service = factories.ServiceFactory(config={"price_eur_per_gb_month": "0.10"})
    operator = factories.OperatorFactory()
    organization = _subscribed(service, operator)
    last = TODAY - datetime.timedelta(days=2)
    _history(service, organization, last, 1_000_000_000, operator)

    record_service_metric_history(service, KEYS, TODAY)

    assert _fees(service) == {
        last: None,
        last + datetime.timedelta(days=1): _daily_fee(1, "0.10"),
        TODAY: _daily_fee(1, "0.10"),
    }


def test_changing_the_price_keeps_the_fees_already_recorded():
    """A new price applies from the next recording on."""
    service = factories.ServiceFactory(config={"price_eur_per_gb_month": "0.10"})
    _metric(service, _subscribed(service), 1_000_000_000)
    yesterday = TODAY - datetime.timedelta(days=1)
    record_service_metric_history(service, KEYS, yesterday)

    service.config = {"price_eur_per_gb_month": "0.20"}
    service.save()
    record_service_metric_history(service, KEYS, TODAY)

    assert _fees(service) == {
        yesterday: _daily_fee(1, "0.10"),
        TODAY: _daily_fee(1, "0.20"),
    }


def test_task_only_records_services_with_history_keys():
    """The task reads the keys from each active service's config."""
    with_keys = factories.ServiceFactory(config={"history_keys": KEYS})
    without_keys = factories.ServiceFactory(config={})
    inactive = factories.ServiceFactory(config={"history_keys": KEYS}, is_active=False)
    organizations = {}
    for service in (with_keys, without_keys, inactive):
        organizations[service] = _subscribed(service)
        _metric(service, organizations[service], 100, on=timezone.localdate())

    result = record_metric_history()

    assert [row["service"] for row in result["service_results"]] == [str(with_keys)]
    assert list(models.MetricHistory.objects.values_list("service", flat=True)) == [
        with_keys.id
    ]


def test_a_failing_service_does_not_stop_the_others(monkeypatch):
    """Each service is recorded on its own: an error is reported and skipped."""
    failing = factories.ServiceFactory(config={"history_keys": KEYS})
    working = factories.ServiceFactory(config={"history_keys": KEYS})
    for service in (failing, working):
        _metric(service, _subscribed(service), 100, on=timezone.localdate())
    record = record_service_metric_history

    def record_or_fail(service, keys, day):
        if service == failing:
            raise RuntimeError("boom")
        return record(service, keys, day)

    monkeypatch.setattr(
        "core.tasks.history.record_service_metric_history", record_or_fail
    )

    result = record_metric_history()

    assert {row["service"]: row.get("status") for row in result["service_results"]} == {
        str(failing): "error",
        str(working): None,
    }
    assert list(models.MetricHistory.objects.values_list("service", flat=True)) == [
        working.id
    ]


def test_runs_for_a_service_are_serialized():
    """The service row is locked, so a run cannot overwrite a newer one."""
    service = factories.ServiceFactory()
    _metric(service, _subscribed(service), 100)

    with CaptureQueriesContext(connection) as queries:
        record_service_metric_history(service, KEYS, TODAY)

    assert any(
        "FOR UPDATE" in query["sql"]
        and f'FROM "{models.Service._meta.db_table}"' in query["sql"]
        for query in queries.captured_queries
    )
