"""Tests for the operator usage history API."""

import datetime

from django.utils import timezone

import pytest
from rest_framework.test import APIClient

from core import factories, models
from core.api.viewsets.usage import _first_of_month

pytestmark = pytest.mark.django_db


def _url(operator):
    return f"/api/v1.0/operators/{operator.id}/usage/"


def _day(day):
    return datetime.date(2026, 11, day)


def _record(operator, service, organization, date, value, fee=None, key="storage_used"):
    """Create a history row."""
    return models.MetricHistory.objects.create(
        operator=operator,
        service=service,
        organization=organization,
        date=date,
        key=key,
        value=value,
        fee=fee,
    )


@pytest.fixture(name="setup")
def fixture_setup():
    """An operator with a member, two services and two organizations.

    The history covers 1 to 3 November. Another operator has history too, which
    must never show up in the first operator's results.
    """
    user = factories.UserFactory()
    operator = factories.OperatorFactory()
    factories.UserOperatorRoleFactory(user=user, operator=operator)
    drive = factories.ServiceFactory(type="drive")
    messages = factories.ServiceFactory(type="messages")
    alpha = factories.OrganizationFactory()
    beta = factories.OrganizationFactory()

    for day, alpha_value, beta_value in ((1, 100, 10), (2, 200, 20), (3, 300, 30)):
        _record(operator, drive, alpha, _day(day), alpha_value, fee="0.5")
        _record(operator, drive, beta, _day(day), beta_value, fee="0.25")
        _record(operator, messages, alpha, _day(day), 1000 * day)

    other = factories.OperatorFactory()
    _record(other, drive, factories.OrganizationFactory(), _day(1), 999999, fee="9")

    client = APIClient()
    client.force_login(user)
    return {
        "client": client,
        "operator": operator,
        "drive": drive,
        "messages": messages,
        "alpha": alpha,
        "beta": beta,
    }


def _get(setup, **params):
    return setup["client"].get(_url(setup["operator"]), params)


def test_daily_usage_sums_the_organizations(setup):
    """One result per day, service and key, summed over the organizations."""
    response = _get(
        setup,
        granularity="day",
        start="2026-11-01",
        end="2026-11-03",
        service=setup["drive"].id,
    )

    assert response.status_code == 200
    assert response.json()["results"] == [
        {
            "period": f"2026-11-0{day}",
            "service": setup["drive"].id,
            "key": "storage_used",
            "value": f"{total}.000000",
            "fee": "0.7500000000",
            "days": 1,
        }
        for day, total in ((1, 110), (2, 220), (3, 330))
    ]


def test_monthly_usage_averages_the_days_and_adds_the_fees(setup):
    """A month's value is the average of its daily totals, its fee their sum."""
    response = _get(
        setup,
        granularity="month",
        start="2026-11-02",
        end="2026-11-30",
        service=setup["drive"].id,
    )

    # The 2nd is not left out: a month starts on its first day.
    assert response.json()["results"] == [
        {
            "period": "2026-11-01",
            "service": setup["drive"].id,
            "key": "storage_used",
            "value": "220.000000",
            "fee": "2.2500000000",
            "days": 3,
        }
    ]


def test_fee_is_null_without_a_price(setup):
    """Usage recorded with no price has no fee."""
    response = _get(
        setup,
        granularity="day",
        start="2026-11-01",
        end="2026-11-01",
        service=setup["messages"].id,
    )

    assert response.json()["results"][0]["fee"] is None
    assert response.json()["results"][0]["value"] == "1000.000000"


def test_fee_is_null_when_only_some_days_have_one(setup):
    """A price set part way through the month gives no partial total."""
    models.MetricHistory.objects.filter(service=setup["drive"], date=_day(2)).update(
        fee=None
    )

    month = _get(
        setup,
        granularity="month",
        start="2026-11-01",
        end="2026-11-30",
        service=setup["drive"].id,
    )
    days = _get(
        setup,
        granularity="day",
        start="2026-11-01",
        end="2026-11-03",
        service=setup["drive"].id,
    )

    assert [row["fee"] for row in month.json()["results"]] == [None]
    assert [row["fee"] for row in days.json()["results"]] == [
        "0.7500000000",
        None,
        "0.7500000000",
    ]


def test_carried_rows_count_like_measured_ones(setup):
    """A carried day is billed and averaged as any other."""
    models.MetricHistory.objects.filter(service=setup["drive"], date=_day(3)).update(
        is_carried=True
    )

    response = _get(
        setup,
        granularity="month",
        start="2026-11-01",
        end="2026-11-30",
        service=setup["drive"].id,
    )

    result = response.json()["results"][0]
    assert (result["value"], result["fee"], result["days"]) == (
        "220.000000",
        "2.2500000000",
        3,
    )


def test_results_cover_every_service_and_key_by_default(setup):
    """Without filters, each service and key has its own result."""
    _record(
        setup["operator"],
        setup["drive"],
        setup["alpha"],
        _day(1),
        5,
        key="other_key",
    )

    response = _get(setup, granularity="day", start="2026-11-01", end="2026-11-01")

    assert [
        (row["service"], row["key"]) for row in response.json()["results"]
    ] == sorted(
        [
            (setup["drive"].id, "storage_used"),
            (setup["drive"].id, "other_key"),
            (setup["messages"].id, "storage_used"),
        ],
        key=lambda item: (item[0], item[1]),
    )

    filtered = _get(
        setup, granularity="day", start="2026-11-01", end="2026-11-01", key="other_key"
    )
    assert [row["value"] for row in filtered.json()["results"]] == ["5.000000"]


def test_default_period_is_the_last_30_days(setup):
    """Without start and end, a daily period is the 30 days ending today."""
    models.MetricHistory.objects.all().delete()
    today = timezone.localdate()
    operator, drive, alpha = setup["operator"], setup["drive"], setup["alpha"]
    _record(operator, drive, alpha, today, 1)
    _record(operator, drive, alpha, today - datetime.timedelta(days=29), 2)
    _record(operator, drive, alpha, today - datetime.timedelta(days=30), 3)

    response = _get(setup, granularity="day")

    assert [row["value"] for row in response.json()["results"]] == [
        "2.000000",
        "1.000000",
    ]


def test_default_period_is_the_last_12_months(setup):
    """Without start and end, a monthly period is the 12 months ending today."""
    models.MetricHistory.objects.all().delete()
    first_month = _first_of_month(timezone.localdate(), 11)
    operator, drive, alpha = setup["operator"], setup["drive"], setup["alpha"]
    _record(operator, drive, alpha, first_month, 1)
    _record(operator, drive, alpha, first_month - datetime.timedelta(days=1), 2)

    response = _get(setup, granularity="month")

    assert [(row["period"], row["value"]) for row in response.json()["results"]] == [
        (first_month.isoformat(), "1.000000")
    ]


def test_yearly_usage_averages_the_days_and_adds_the_fees(setup):
    """A year's value is the average of its daily totals, its fee their sum."""
    _record(
        setup["operator"],
        setup["drive"],
        setup["alpha"],
        datetime.date(2026, 2, 1),
        1000,
        fee="1",
    )
    _record(
        setup["operator"],
        setup["drive"],
        setup["alpha"],
        datetime.date(2025, 12, 31),
        5,
        fee="1",
    )

    response = _get(
        setup,
        granularity="year",
        start="2026-06-01",
        end="2026-12-31",
        service=setup["drive"].id,
    )

    # The February day is not left out: a year starts on January 1st.
    assert response.json()["results"] == [
        {
            "period": "2026-01-01",
            "service": setup["drive"].id,
            "key": "storage_used",
            "value": "415.000000",
            "fee": "3.2500000000",
            "days": 4,
        }
    ]


def test_default_period_is_this_year_and_the_previous_one(setup):
    """Without start and end, a yearly period starts on January 1st last year."""
    models.MetricHistory.objects.all().delete()
    first_day = datetime.date(timezone.localdate().year - 1, 1, 1)
    operator, drive, alpha = setup["operator"], setup["drive"], setup["alpha"]
    _record(operator, drive, alpha, first_day, 1)
    _record(operator, drive, alpha, first_day - datetime.timedelta(days=1), 2)

    response = _get(setup, granularity="year")

    assert response.status_code == 200
    assert [(row["period"], row["value"]) for row in response.json()["results"]] == [
        (first_day.isoformat(), "1.000000")
    ]


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"granularity": "week"},
        {"granularity": "day", "start": "not-a-date"},
        {"granularity": "day", "start": "2026-11-03", "end": "2026-11-01"},
        {"granularity": "day", "start": "2020-01-01", "end": "2026-11-01"},
        {"granularity": "day", "service": "drive"},
    ],
)
def test_invalid_params_are_rejected(setup, params):
    """A malformed query is a 400, not a server error."""
    assert _get(setup, **params).status_code == 400


def test_anonymous_is_refused(setup):
    """Authentication is required."""
    response = APIClient().get(_url(setup["operator"]), {"granularity": "day"})

    assert response.status_code in (401, 403)


def test_user_without_a_role_in_the_operator_is_refused(setup):
    """Only members of the operator can read its usage."""
    client = APIClient()
    client.force_login(factories.UserFactory())

    response = client.get(_url(setup["operator"]), {"granularity": "day"})

    assert response.status_code == 403


def test_superuser_can_read_any_operator(setup):
    """Superusers see every operator, like for its other pages."""
    client = APIClient()
    client.force_login(factories.UserFactory(is_superuser=True))

    response = client.get(
        _url(setup["operator"]),
        {"granularity": "day", "start": "2026-11-01", "end": "2026-11-01"},
    )

    assert response.status_code == 200
    assert len(response.json()["results"]) == 2


def test_operator_api_key_only_reads_its_own_usage(setup):
    """The operator's external management key is scoped to the operator."""
    operator = setup["operator"]
    operator.external_management_api_key = "test-operator-usage-key"
    operator.save()
    other = factories.OperatorFactory(external_management_api_key="test-other-key")
    params = {"granularity": "day", "start": "2026-11-01", "end": "2026-11-01"}

    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION="Bearer test-operator-usage-key")
    assert client.get(_url(operator), params).status_code == 200
    assert client.get(_url(other), params).status_code == 403
