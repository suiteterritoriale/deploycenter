"""
Daily history of organization-level metrics.

Metric only holds the current value of each metric. This task copies the
organization-level values of the keys listed in a service's `history_keys`
config into MetricHistory, one row per day, for usage billing and monitoring.
"""

import datetime
import logging
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from celery import shared_task

from ..models import (
    Metric,
    MetricHistory,
    Operator,
    OperatorServiceConfig,
    Organization,
    Service,
    ServiceSubscription,
)

logger = logging.getLogger(__name__)

# Config key holding the price of a GB stored for a month, in euros. It is read
# from the service config, which an operator's config override can replace.
PRICE_CONFIG_KEY = "price_eur_per_gb_month"

# The history keys are amounts of bytes, and a GB is decimal, as in drive and
# messages.
BYTES_PER_GB = Decimal(1000**3)

# The monthly price is turned into a fixed price per day, averaged over leap
# years. A month then costs in proportion to its days.
DAYS_PER_YEAR = Decimal("365.25")

# The days a missing run can be filled in for. A (organization, key) whose last
# recorded day is further back than this has most likely been unsubscribed in
# between, and starts over instead of being billed for the gap.
MAX_CARRIED_GAP_DAYS = 7

# A value recorded for a day although it was last measured more days before
# is logged as an error, so a service that stopped answering gets noticed.
STALE_ALERT_DAYS = 2
STALE_LOGGED_ORGANIZATIONS = 20


@shared_task
def record_metric_history():
    """
    Record today's value of the history keys of every active service (Celery task).

    Runs after the daily scrape, so Metric holds the freshest values.
    """
    day = timezone.localdate()
    service_results = []
    for service in Service.objects.filter(is_active=True):
        keys = (service.config or {}).get("history_keys") or []
        if not keys:
            continue
        # One service failing must not cost the others their day.
        try:
            service_results.append(record_service_metric_history(service, keys, day))
        except Exception:  # pylint: disable=broad-exception-caught
            logger.exception("Metric history of service %s failed", service)
            service_results.append({"service": str(service), "status": "error"})
    logger.info("Metric history recorded for %d services", len(service_results))
    return {"date": day.isoformat(), "service_results": service_results}


def _current_values(service: Service, keys: list[str]) -> dict:
    """
    Return {(organization_id, key): (value, measured_on)} for the organizations
    with an active subscription to the service.

    An organization-level value is stored either without an account (the
    service's metrics endpoint) or on an account of type "organization" (its
    usage endpoint). The first one wins when both exist.
    """
    rows = Metric.objects.filter(
        Q(account__isnull=True) | Q(account__type="organization"),
        service=service,
        key__in=keys,
        organization__service_subscriptions__service=F("service"),
        organization__service_subscriptions__is_active=True,
    ).values_list("organization_id", "key", "value", "timestamp", "account_id")

    values = {}
    for organization_id, key, value, timestamp, account_id in rows:
        if (organization_id, key) in values and account_id is not None:
            continue
        values[(organization_id, key)] = (value, timezone.localtime(timestamp).date())
    return values


def _previous_values(service: Service, keys: list[str], day: datetime.date) -> dict:
    """Return {(organization_id, key): (date, value, operator_id)}, the last row
    recorded before `day`, within the days a gap is filled in for."""
    rows = (
        MetricHistory.objects.filter(
            service=service,
            key__in=keys,
            date__lt=day,
            date__gte=day - datetime.timedelta(days=MAX_CARRIED_GAP_DAYS + 1),
        )
        .order_by("organization_id", "key", "-date")
        .distinct("organization_id", "key")
        .values_list("organization_id", "key", "date", "value", "operator_id")
    )
    return {
        (organization_id, key): (date, value, operator_id)
        for organization_id, key, date, value, operator_id in rows
    }


def _daily_rates(service: Service, operator_ids: set) -> dict:
    """Return {operator_id: euros per GB per day, or None without a price}."""
    rates = {}
    for operator in Operator.objects.filter(id__in=operator_ids):
        config = OperatorServiceConfig.get_effective_service_config(service, operator)
        price = config.get(PRICE_CONFIG_KEY)
        rates[operator.id] = None
        if price in (None, ""):
            continue
        try:
            rate = Decimal(str(price)) * 12 / DAYS_PER_YEAR
        except InvalidOperation:
            rate = None
        if rate is not None and rate.is_finite():
            rates[operator.id] = rate
        else:
            logger.error(
                "Invalid %s for service %s and operator %s",
                PRICE_CONFIG_KEY,
                service,
                operator,
            )
    return rates


@transaction.atomic
def record_service_metric_history(
    service: Service, keys: list[str], day: datetime.date
) -> dict:
    """
    Record the day's value of each key for each active subscription of a service.

    The value is the one in Metric. When there is none, or it was measured on an
    earlier day (the scrape failed, or the service stopped reporting it), the
    last recorded value is carried over so the day is still billed. Days missed
    since the last run are filled the same way. Carried rows are flagged.

    Each row also stores its fee, from the price configured when it is recorded,
    so changing the price does not rewrite the days already billed.

    The operator of a row is the one running the subscription on `day`. The days
    filled in belong to the operator of the last row recorded: when the
    subscription was transferred meanwhile, the date is unknown and the current
    operator is not assumed to have run it. Their fee follows that operator.

    Rerunning for the same day overwrites its rows, but keeps a value recorded
    earlier that day when Metric no longer has one. Runs for the same service
    are serialized, so an older run cannot overwrite a newer one.
    """
    # Reloaded, so the fee uses the price configured now.
    service = Service.objects.select_for_update().get(pk=service.pk)
    operators = dict(
        ServiceSubscription.objects.filter(service=service, is_active=True).values_list(
            "organization_id", "operator_id"
        )
    )
    current = _current_values(service, keys)
    previous = _previous_values(service, keys, day)
    recorded_today = {
        (organization_id, key): (value, is_carried)
        for organization_id, key, value, is_carried in MetricHistory.objects.filter(
            service=service, key__in=keys, date=day
        ).values_list("organization_id", "key", "value", "is_carried")
    }
    rates = _daily_rates(
        service,
        set(operators.values())
        | {operator_id for *_, operator_id in previous.values()},
    )

    rows = []

    def add_row(organization_id, key, date, value, is_carried, operator_id):
        rate = rates[operator_id]
        rows.append(
            MetricHistory(
                date=date,
                key=key,
                value=value,
                is_carried=is_carried,
                fee=None if rate is None else value / BYTES_PER_GB * rate,
                service=service,
                organization_id=organization_id,
                operator_id=operator_id,
            )
        )

    for organization_id, operator_id in operators.items():
        for key in keys:
            last = previous.get((organization_id, key))
            measured = current.get((organization_id, key))
            if measured:
                value, measured_on = measured
                add_row(
                    organization_id, key, day, value, measured_on < day, operator_id
                )
            elif (organization_id, key) in recorded_today:
                value, is_carried = recorded_today[(organization_id, key)]
                add_row(organization_id, key, day, value, is_carried, operator_id)
            elif last:
                add_row(organization_id, key, day, last[1], True, operator_id)
            else:
                continue
            if last:
                for offset in range(1, (day - last[0]).days):
                    add_row(
                        organization_id,
                        key,
                        last[0] + datetime.timedelta(days=offset),
                        last[1],
                        True,
                        last[2],
                    )

    MetricHistory.objects.bulk_create(
        rows,
        batch_size=1000,
        update_conflicts=True,
        update_fields=["value", "is_carried", "fee", "operator"],
        unique_fields=["date", "service", "organization", "key"],
    )
    stale = _stale_values(service, keys, day, rows, current)
    if stale:
        sirets = Organization.objects.filter(
            id__in={organization_id for organization_id, _ in stale}
        ).values_list("siret", flat=True)
        logger.error(
            "Metric history of service %s: %d values not measured for more than "
            "%d days, organizations %s",
            service,
            len(stale),
            STALE_ALERT_DAYS,
            # Truncated: when a service is down, every organization is stale.
            ", ".join(
                sorted(siret or "?" for siret in sirets)[:STALE_LOGGED_ORGANIZATIONS]
            ),
        )
    return {
        "service": str(service),
        "rows": len(rows),
        "carried": sum(row.is_carried for row in rows),
        "stale": len(stale),
    }


def _stale_values(
    service: Service,
    keys: list[str],
    day: datetime.date,
    rows: list[MetricHistory],
    current: dict,
) -> list:
    """
    Return the (organization_id, key) whose value recorded for `day` was last
    measured more than STALE_ALERT_DAYS days before.

    The measurement date is the one of the value in Metric, or the last day
    recorded with a value that was not carried, whichever is later.
    """
    carried = {
        (row.organization_id, row.key)
        for row in rows
        if row.date == day and row.is_carried
    }
    if not carried:
        return []
    since = day - datetime.timedelta(days=STALE_ALERT_DAYS)
    recent = set(
        MetricHistory.objects.filter(
            service=service,
            key__in=keys,
            organization_id__in={organization_id for organization_id, _ in carried},
            is_carried=False,
            date__gte=since,
            date__lt=day,
        ).values_list("organization_id", "key")
    )
    return [
        pair
        for pair in carried
        if pair not in recent and not (pair in current and current[pair][1] >= since)
    ]
