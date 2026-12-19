"""Add organizations to an operator from a list of INSEE codes, SIRENs and SIRETs.

Two steps: ``preview`` resolves the codes and reports what would happen,
``add_organizations`` re-checks every organization and creates the roles.
"""

import logging
import re

from django.db import transaction
from django.db.models import Q

from core import models

from .operator_scope import OperatorScope

logger = logging.getLogger(__name__)

# INSEE codes only name communes; a SIREN or a SIRET can also name an EPCI or a
# département.
INSEE_TYPES = ("commune",)
SIREN_TYPES = ("commune", "epci", "departement")
SIRET_TYPES = SIREN_TYPES

# Most lines of a list. Above it, the list is certainly a mistake.
MAX_LINES = 5000
# Most organizations of a preview, so that whatever it lists can be confirmed in one
# request. A SIREN can name several organizations: lines are not enough to bound it.
MAX_ORGANIZATIONS = 5000

STATUS_NEW = "new"
STATUS_EXISTING = "existing"
STATUS_OUTSIDE = "outside_scope"
STATUS_NOT_FOUND = "not_found"
STATUS_INVALID = "invalid"
STATUSES = (
    STATUS_NEW,
    STATUS_EXISTING,
    STATUS_OUTSIDE,
    STATUS_NOT_FOUND,
    STATUS_INVALID,
)

# INSEE codes of Corsican communes start with 2A or 2B.
_CODE_RE = re.compile(r"[0-9]{5}|2[AB][0-9]{3}|[0-9]{9}|[0-9]{14}")
_TRUNCATED_CODE_RE = re.compile(r"[0-9]{4}|[0-9]{8}|[0-9]{13}")


class TooManyOrganizations(Exception):
    """The codes name more organizations than one confirmation can take."""


class OutsideScopeError(Exception):
    """Organizations outside the operator's scope were not allowed."""

    def __init__(self, organizations):
        super().__init__("Organizations outside the operator's scope.")
        self.organizations = organizations


def _clean_code(line):
    """The code on a line, or None when it is not an INSEE code, SIREN or SIRET."""
    code = re.sub(r"[\s-]", "", line).upper()
    # A spreadsheet drops the leading zero of a code ("1001" for "01001").
    if _TRUNCATED_CODE_RE.fullmatch(code):
        code = "0" + code
    if _CODE_RE.fullmatch(code):
        return code
    return None


def _serialize(organization):
    return {
        "id": str(organization.id),
        "name": organization.name,
        "type": organization.type,
        "code_insee": organization.code_insee,
        "siren": organization.siren,
        "departement_code_insee": organization.departement_code_insee,
        "population": organization.population,
    }


def _entry(code, status, organization=None):
    return {
        "code": code,
        "status": status,
        "organization": _serialize(organization) if organization else None,
    }


def preview(operator, raw_text):
    """Resolve the codes of a textarea and report what adding them would do.

    One entry per organization found, plus one per line that is invalid or matches
    nothing. A SIREN can match several organizations: each gets its own entry.
    """
    scope = OperatorScope(operator)

    lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
    seen = set()
    cleaned = []
    for line in lines:
        code = _clean_code(line)
        # Same code twice, or the same code with other spacing: one entry.
        key = code or line
        if key in seen:
            continue
        seen.add(key)
        cleaned.append((line, code))

    insees = [code for _line, code in cleaned if code and len(code) == 5]
    sirens = [code for _line, code in cleaned if code and len(code) == 9]
    sirets = [code for _line, code in cleaned if code and len(code) == 14]
    found = (
        models.Organization.objects.filter(
            Q(code_insee__in=insees, type__in=INSEE_TYPES)
            | Q(siren__in=sirens, type__in=SIREN_TYPES)
            | Q(siret__in=sirets, type__in=SIRET_TYPES)
        )
        if insees or sirens or sirets
        else []
    )
    if len(found) > MAX_ORGANIZATIONS:
        raise TooManyOrganizations
    # Organizations by code, one dict per code length.
    by_code = {5: {}, 9: {}, 14: {}}
    for organization in found:
        if organization.type in INSEE_TYPES:
            by_code[5].setdefault(organization.code_insee, []).append(organization)
        if organization.type in SIREN_TYPES:
            by_code[9].setdefault(organization.siren, []).append(organization)
        if organization.type in SIRET_TYPES:
            by_code[14].setdefault(organization.siret, []).append(organization)

    already = set(
        models.OperatorOrganizationRole.objects.filter(
            operator=operator, organization_id__in=[org.pk for org in found]
        ).values_list("organization_id", flat=True)
    )

    entries = []
    listed = set()
    for line, code in cleaned:
        if code is None:
            entries.append(_entry(line, STATUS_INVALID))
            continue
        matches = by_code[len(code)].get(code)
        if not matches:
            entries.append(_entry(code, STATUS_NOT_FOUND))
            continue
        for organization in matches:
            # Named by both its INSEE code and its SIREN: shown once.
            if organization.pk in listed:
                continue
            listed.add(organization.pk)
            if organization.pk in already:
                status = STATUS_EXISTING
            elif not scope.contains(organization):
                status = STATUS_OUTSIDE
            else:
                status = STATUS_NEW
            entries.append(_entry(code, status, organization))

    return {**scope.describe(), "entries": entries}


def add_organizations(operator, organizations, allow_outside_scope=False):
    """Create the operator's role on each organization it does not manage yet.

    ``allow_outside_scope`` is the caller's decision to bypass the operator's
    scope: the caller is the one who knows whether the user may.
    Raises ``OutsideScopeError``, creating nothing, when an organization is
    outside the scope and the bypass is not allowed.

    Returns (created_count, already_existing_count).
    """
    scope = OperatorScope(operator)
    already = set(
        models.OperatorOrganizationRole.objects.filter(
            operator=operator, organization__in=organizations
        ).values_list("organization_id", flat=True)
    )
    to_add = [
        organization for organization in organizations if organization.pk not in already
    ]

    outside = [
        organization for organization in to_add if not scope.contains(organization)
    ]
    if outside and not allow_outside_scope:
        logger.warning(
            "Organizations import refused: operator=%s, outside_scope=%d",
            operator.id,
            len(outside),
        )
        raise OutsideScopeError(outside)

    roles = [
        models.OperatorOrganizationRole(
            operator=operator, organization=organization, role="admin"
        )
        for organization in to_add
    ]
    with transaction.atomic():
        # A role created meanwhile by another request is skipped, not an error.
        models.OperatorOrganizationRole.objects.bulk_create(
            roles, ignore_conflicts=True
        )
        # The ids are set before the insert: the ones found are the roles inserted
        # here, not the ones that were already there.
        created = models.OperatorOrganizationRole.objects.filter(
            pk__in=[role.pk for role in roles]
        ).count()

    logger.info(
        "Organizations imported: operator=%s, created=%d, already_existing=%d, "
        "outside_scope=%d",
        operator.id,
        created,
        len(organizations) - created,
        len(outside),
    )
    return created, len(organizations) - created
