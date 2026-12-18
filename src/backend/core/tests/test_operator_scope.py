"""Tests for the operator scope: départements OR EPCIs."""

import pytest

from core import factories
from core.services.operator_scope import OperatorScope
from core.services.proconnect import _scoped_organization_ids

pytestmark = pytest.mark.django_db


def _scope(**config):
    return OperatorScope(factories.OperatorFactory(config=config))


def test_config_is_normalized():
    """Codes are stripped, deduplicated, sorted; Corsica is upper case."""
    scope = _scope(
        departements=[" 2a ", "01", "01", "", "  ", 5, None],
        epcis=["200000002", " 200000001 ", "", 7],
    )

    assert scope.departements == ["01", "2A"]
    assert scope.epcis == ["200000001", "200000002"]


@pytest.mark.parametrize("config", [None, {}, {"departements": None, "epcis": None}])
def test_missing_config_is_an_empty_scope(config):
    """No config means nothing is in scope."""
    scope = OperatorScope(factories.OperatorFactory(config=config))

    assert scope.departements == []
    assert scope.epcis == []
    assert not scope.contains(
        factories.OrganizationFactory(departement_code_insee="01")
    )


def test_contains_departement_or_epci():
    """Either condition is enough."""
    scope = _scope(departements=["01"], epcis=["200000001"])

    def commune(departement, epci_siren):
        return factories.OrganizationFactory(
            type="commune", departement_code_insee=departement, epci_siren=epci_siren
        )

    assert scope.contains(commune("01", "200000009"))
    assert scope.contains(commune("75", "200000001"))
    assert scope.contains(commune("01", "200000001"))
    assert not scope.contains(commune("75", "200000009"))
    assert not scope.contains(commune(None, None))


def test_an_epci_is_its_own_member():
    """An EPCI matches on its own SIREN, not on the EPCI it is not attached to."""
    scope = _scope(epcis=["200000001"])

    assert scope.contains(
        factories.OrganizationFactory(
            type="epci", siren="200000001", epci_siren=None, departement_code_insee="75"
        )
    )
    assert not scope.contains(
        factories.OrganizationFactory(
            type="epci", siren="200000002", epci_siren="200000001"
        )
    )


def test_a_departement_organization_is_in_its_departement_only():
    """EPCI membership only concerns communes and EPCIs."""
    scope = _scope(departements=["01"], epcis=["200000001"])

    assert scope.contains(
        factories.OrganizationFactory(
            type="departement", departement_code_insee="01", epci_siren="200000001"
        )
    )
    assert not scope.contains(
        factories.OrganizationFactory(
            type="departement", departement_code_insee="75", epci_siren="200000001"
        )
    )


def test_a_region_is_never_in_a_departement():
    """A région spans départements, even if its row carries a département code."""
    scope = _scope(departements=["01"])

    assert not scope.contains(
        factories.OrganizationFactory(type="region", departement_code_insee="01")
    )


def test_agrees_with_the_proconnect_allowlist_scope():
    """The allowlist applies the same rule in SQL: both must pick the same organizations.

    Regions are left out: the allowlist would match one carrying a département
    code, which the data does not have.
    """
    operator = factories.OperatorFactory(
        config={"departements": ["01", "2a"], "epcis": ["200000001"]}
    )
    organizations = []
    for org_type in ("commune", "epci", "departement"):
        for departement in ("01", "2A", "75", None):
            for epci_siren in ("200000001", "200000009", None):
                for siren in ("200000001", "200000005"):
                    organizations.append(
                        factories.OrganizationFactory(
                            type=org_type,
                            siren=siren,
                            departement_code_insee=departement,
                            epci_siren=epci_siren,
                        )
                    )

    scope = OperatorScope(operator)
    expected = {org.pk for org in organizations if scope.contains(org)}

    allowlist = _scoped_organization_ids([operator.id], [])
    assert {
        pk for pk in allowlist if pk in {org.pk for org in organizations}
    } == expected
    assert expected and len(expected) < len(organizations)
