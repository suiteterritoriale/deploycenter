"""
API endpoint for the usage history of an operator.
"""

import datetime
from decimal import Decimal

from django.db.models import Count, F, Sum
from django.db.models.functions import TruncMonth, TruncYear
from django.utils import timezone

from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.settings import api_settings
from rest_framework.views import APIView

from core import models
from core.authentication import OperatorExternalManagementApiKeyAuthentication

from .. import permissions
from .. import serializers as core_serializers

# Bounds the rows of a response: one per period, service and key.
MAX_RANGE_DAYS = 800

DAILY_DEFAULT_DAYS = 30
MONTHLY_DEFAULT_MONTHS = 12
# Two years stay under MAX_RANGE_DAYS.
YEARLY_DEFAULT_YEARS = 2


def _first_of_month(date, months_back=0):
    """First day of the month `months_back` months before `date`'s."""
    index = date.year * 12 + date.month - 1 - months_back
    return datetime.date(index // 12, index % 12 + 1, 1)


# pylint: disable=abstract-method
class OperatorUsageQuerySerializer(serializers.Serializer):
    """Validate query params for the operator usage endpoint."""

    granularity = serializers.ChoiceField(choices=["day", "month", "year"])
    start = serializers.DateField(required=False)
    end = serializers.DateField(required=False)
    service = serializers.IntegerField(required=False)
    key = serializers.CharField(required=False)

    def validate(self, attrs):
        """Fill the default period, and keep it to a size a response can hold."""
        end = attrs.get("end") or timezone.localdate()
        granularity = attrs["granularity"]
        if granularity == "year":
            default_start = datetime.date(end.year - YEARLY_DEFAULT_YEARS + 1, 1, 1)
        elif granularity == "month":
            default_start = _first_of_month(end, MONTHLY_DEFAULT_MONTHS - 1)
        else:
            default_start = end - datetime.timedelta(days=DAILY_DEFAULT_DAYS - 1)
        start = attrs.get("start") or default_start
        # A partial first period would average over its remaining days only.
        if granularity == "year":
            start = start.replace(month=1, day=1)
        elif granularity == "month":
            start = start.replace(day=1)

        if start > end:
            raise serializers.ValidationError({"start": "Must not be after 'end'."})
        if (end - start).days > MAX_RANGE_DAYS:
            raise serializers.ValidationError(
                {"start": f"The period cannot exceed {MAX_RANGE_DAYS} days."}
            )
        return {**attrs, "start": start, "end": end}


def _decimal(value, places):
    """A decimal as a string, so no precision is lost on the way."""
    return format(value.quantize(Decimal(1).scaleb(-places)), "f")


class OperatorUsageView(APIView):
    """Daily usage history of the organizations of an operator, with its fee.

    GET /api/v1.0/operators/<operator_id>/usage/

    Required query params:
        - granularity: "day", "month" or "year".

    Optional query params:
        - start / end: first and last day (YYYY-MM-DD). Default to the last 30
          days, the last 12 months, or this year and the previous one. A monthly
          or yearly period starts on the first day of the month or year of
          `start`.
        - service: Service ID to filter on.
        - key: Metric key to filter on.

    Returns one result per period, service and key, summed over the
    organizations the operator ran a subscription for on each day:
        - period: the day, or the first day of the month or year.
        - value: the total of the day. For a month or year, the average of its
          days.
        - fee: the sum of the fees recorded with each day, in euros. Null unless
          every recorded day of the period has one (no price configured, or
          configured part way through), so a partial total is never returned.
        - days: the days of the period that have data.

    A month or year ends at `end`: the current one only covers the days so far.
    """

    authentication_classes = [
        OperatorExternalManagementApiKeyAuthentication,
        *api_settings.DEFAULT_AUTHENTICATION_CLASSES,
    ]
    permission_classes = [
        permissions.IsAuthenticatedWithAnyMethod,
        permissions.OperatorAccessPermission,
    ]

    @extend_schema(
        parameters=[OperatorUsageQuerySerializer],
        responses=core_serializers.UsageSerializer,
    )
    def get(self, request, operator_id=None):
        """List the usage of the operator over the period."""
        query = OperatorUsageQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        params = query.validated_data

        queryset = models.MetricHistory.objects.filter(
            operator_id=operator_id, date__range=(params["start"], params["end"])
        )
        if params.get("service"):
            queryset = queryset.filter(service_id=params["service"])
        if params.get("key"):
            queryset = queryset.filter(key=params["key"])

        if params["granularity"] == "year":
            queryset = queryset.annotate(period=TruncYear("date"))
        elif params["granularity"] == "month":
            queryset = queryset.annotate(period=TruncMonth("date"))
        else:
            queryset = queryset.annotate(period=F("date"))

        # order_by clears the model's default ordering, which would otherwise
        # add "date" to the grouping.
        rows = (
            queryset.values("period", "service_id", "key")
            .annotate(
                total=Sum("value"),
                fee_total=Sum("fee"),
                rows=Count("pk"),
                priced_rows=Count("fee"),
                days=Count("date", distinct=True),
            )
            .order_by("period", "service_id", "key")
        )

        return Response(
            {
                "results": [
                    {
                        "period": row["period"].isoformat(),
                        "service": row["service_id"],
                        "key": row["key"],
                        "value": _decimal(row["total"] / row["days"], 6),
                        "fee": (
                            None
                            if row["priced_rows"] < row["rows"]
                            else _decimal(row["fee_total"], 10)
                        ),
                        "days": row["days"],
                    }
                    for row in rows
                ]
            }
        )
