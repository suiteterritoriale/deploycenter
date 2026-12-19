"""
API endpoints to add organizations to an operator from a list of codes (INSEE,
SIREN or SIRET).

Beta: restricted to superusers for now. The operator's scope (départements and
EPCIs) is already enforced as it will be for operators: refused, unless a
superuser bypasses it.

GET  /api/v1.0/operators/<operator_id>/add-organizations/
    The départements and EPCIs the operator is limited to.

POST /api/v1.0/operators/<operator_id>/add-organizations/preview/
    Resolve a list of INSEE codes and SIRENs, without writing anything.

POST /api/v1.0/operators/<operator_id>/add-organizations/
    Add the given organizations to the operator.
"""

from django.shortcuts import get_object_or_404

from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from core import models
from core.services import organization_import
from core.services.operator_scope import OperatorScope

from .. import permissions


# pylint: disable=abstract-method
class PreviewSerializer(serializers.Serializer):
    """Validate the body of the preview endpoint."""

    codes = serializers.CharField(trim_whitespace=False)

    def validate_codes(self, value):
        """Refuse lists too long to be anything but a mistake."""
        if len(value.splitlines()) > organization_import.MAX_LINES:
            raise serializers.ValidationError(
                f"At most {organization_import.MAX_LINES} lines."
            )
        return value


class AddOrganizationsSerializer(serializers.Serializer):
    """Validate the body of the confirmation endpoint."""

    organizations = serializers.ListField(
        child=serializers.UUIDField(),
        allow_empty=False,
        max_length=organization_import.MAX_ORGANIZATIONS,
    )
    allow_outside_scope = serializers.BooleanField(default=False)


class ScopeEpciSerializer(serializers.Serializer):
    """An EPCI of the operator's scope."""

    siren = serializers.CharField()
    name = serializers.CharField(allow_null=True)


class ScopeSerializer(serializers.Serializer):
    """The départements and EPCIs an operator is limited to."""

    departements = serializers.ListField(child=serializers.CharField())
    epcis = ScopeEpciSerializer(many=True)


class PreviewOrganizationSerializer(serializers.Serializer):
    """An organization a line of the preview names."""

    id = serializers.UUIDField()
    name = serializers.CharField()
    type = serializers.CharField()
    code_insee = serializers.CharField(allow_null=True)
    siren = serializers.CharField(allow_null=True)
    departement_code_insee = serializers.CharField(allow_null=True)
    population = serializers.IntegerField(allow_null=True)


class PreviewEntrySerializer(serializers.Serializer):
    """One line of the preview."""

    code = serializers.CharField(
        help_text="The code as typed, cleaned up; the whole line when it is invalid."
    )
    status = serializers.ChoiceField(choices=organization_import.STATUSES)
    organization = PreviewOrganizationSerializer(
        allow_null=True,
        help_text="Null for a line that is invalid or matches nothing.",
    )


class PreviewResponseSerializer(ScopeSerializer):
    """The preview of an addition."""

    entries = PreviewEntrySerializer(many=True)
    can_bypass_scope = serializers.BooleanField()


class AddOrganizationsResponseSerializer(serializers.Serializer):
    """The outcome of an addition."""

    created = serializers.IntegerField()
    already_existing = serializers.IntegerField()


class OperatorAddOrganizationsBaseView(APIView):
    """Common access rules: a superuser who can open the operator."""

    permission_classes = [
        permissions.IsAuthenticatedWithAnyMethod,
        permissions.IsSuperuser,
        permissions.OperatorAccessPermission,
    ]

    def get_operator(self, operator_id):
        """The operator of the URL."""
        return get_object_or_404(models.Operator, id=operator_id)


class OperatorAddOrganizationsView(OperatorAddOrganizationsBaseView):
    """Scope of the operator (GET) and confirmation (POST)."""

    @extend_schema(responses=ScopeSerializer)
    def get(self, request, operator_id):
        """Return the départements and EPCIs the operator is limited to."""
        operator = self.get_operator(operator_id)
        return Response(OperatorScope(operator).describe())

    @extend_schema(
        request=AddOrganizationsSerializer,
        responses={201: AddOrganizationsResponseSerializer},
    )
    def post(self, request, operator_id):
        """Add the organizations the preview listed.

        Everything is checked again here: the preview is advice, not a ticket.
        """
        operator = self.get_operator(operator_id)
        serializer = AddOrganizationsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        ids = set(serializer.validated_data["organizations"])

        organizations = list(
            models.Organization.objects.filter(
                id__in=ids, type__in=organization_import.SIREN_TYPES
            )
        )
        if len(organizations) != len(ids):
            return Response(
                {"detail": "Unknown organization, or of an unsupported type."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            created, already_existing = organization_import.add_organizations(
                operator,
                organizations,
                allow_outside_scope=(
                    serializer.validated_data["allow_outside_scope"]
                    and request.user.is_superuser
                ),
            )
        except organization_import.OutsideScopeError as error:
            names = ", ".join(sorted(org.name for org in error.organizations)[:5])
            return Response(
                {
                    "detail": (
                        f"{len(error.organizations)} organization(s) outside the "
                        f"operator's scope: {names}."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            {"created": created, "already_existing": already_existing},
            status=status.HTTP_201_CREATED,
        )


class OperatorAddOrganizationsPreviewView(OperatorAddOrganizationsBaseView):
    """Dry run of the addition."""

    @extend_schema(request=PreviewSerializer, responses=PreviewResponseSerializer)
    def post(self, request, operator_id):
        """Resolve the codes and report what adding them would do."""
        operator = self.get_operator(operator_id)
        serializer = PreviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            result = organization_import.preview(
                operator, serializer.validated_data["codes"]
            )
        except organization_import.TooManyOrganizations:
            return Response(
                {
                    "detail": (
                        "The codes name more than "
                        f"{organization_import.MAX_ORGANIZATIONS} organizations."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(
            {
                **result,
                # Outside organizations are a warning for those who can bypass the
                # scope, a refusal for the others.
                "can_bypass_scope": request.user.is_superuser,
            }
        )
