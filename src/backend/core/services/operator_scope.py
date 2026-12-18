"""What an operator is declared to cover: its départements and its EPCIs.

``contains`` is the membership test for one organization. The same rule exists in
SQL form in ``services.proconnect._scoped_organization_ids`` (allowlist) and
``api.viewsets.entitlements._find_potential_operators`` (signup suggestions):
change them together. ``test_operator_scope.py`` checks this one against the
allowlist.
"""

from core import models


def _codes(values, normalize):
    return {
        normalize(value)
        for value in values or []
        if isinstance(value, str) and value.strip()
    }


class OperatorScope:
    """The départements (``config["departements"]``) and EPCI SIRENs
    (``config["epcis"]``) of an operator. An organization is in scope when it is in
    one of the départements OR belongs to one of the EPCIs. Both empty: nothing is.
    """

    def __init__(self, operator):
        config = operator.config or {}
        # Organizations store Corsica as "2A"/"2B", whatever case is configured.
        self.departements = sorted(
            _codes(config.get("departements"), lambda code: code.strip().upper())
        )
        self.epcis = sorted(_codes(config.get("epcis"), lambda siren: siren.strip()))

    def contains(self, organization):
        """Whether the organization is in a declared département or EPCI."""
        # A région spans départements: it is not "in" one.
        if organization.type != "region":
            departement = (organization.departement_code_insee or "").strip().upper()
            if departement and departement in self.departements:
                return True

        # An EPCI is its own member, a commune belongs to the one it is attached to.
        if organization.type == "epci":
            epci_siren = organization.siren
        elif organization.type == "commune":
            epci_siren = organization.epci_siren
        else:
            epci_siren = None
        return bool(epci_siren) and epci_siren in self.epcis

    def describe(self):
        """The scope as shown to users: EPCIs come with their name, when known."""
        names = dict(
            models.Organization.objects.filter(
                type="epci", siren__in=self.epcis
            ).values_list("siren", "name")
        )
        return {
            "departements": self.departements,
            "epcis": [
                {"siren": siren, "name": names.get(siren)} for siren in self.epcis
            ],
        }
