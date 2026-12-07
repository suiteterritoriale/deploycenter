"""Tests for adding organizations to an operator from INSEE codes and SIRENs."""

from unittest import mock

import pytest
from rest_framework.test import APIClient

from core import factories, models
from core.api import permissions
from core.api.viewsets.organization_import import OperatorAddOrganizationsBaseView
from core.services import organization_import

pytestmark = pytest.mark.django_db


def _json_client():
    """The endpoints only take JSON."""
    client = APIClient()
    client.default_format = "json"
    return client


def _preview_url(operator):
    return f"/api/v1.0/operators/{operator.id}/add-organizations/preview/"


def _url(operator):
    return f"/api/v1.0/operators/{operator.id}/add-organizations/"


@pytest.fixture(name="operator")
def fixture_operator():
    """An operator limited to the départements 01 and 2A."""
    return factories.OperatorFactory(config={"departements": ["01", "2a"]})


@pytest.fixture(name="client")
def fixture_client():
    """A client logged in as a superuser."""
    client = _json_client()
    client.force_login(factories.UserFactory(is_superuser=True))
    return client


def _statuses(response):
    return {(entry["code"], entry["status"]) for entry in response.json()["entries"]}


def test_access_requires_a_superuser(operator):
    """Beta: an operator admin does not get the page, nor any of its endpoints."""
    user = factories.UserFactory()
    factories.UserOperatorRoleFactory(user=user, operator=operator)
    client = _json_client()

    assert client.get(_url(operator)).status_code == 401

    client.force_login(user)
    assert client.get(_url(operator)).status_code == 403
    assert client.post(_preview_url(operator), {"codes": "01001"}).status_code == 403
    organization = factories.OrganizationFactory(departement_code_insee="01")
    response = client.post(
        _url(operator), {"organizations": [str(organization.id)]}, format="json"
    )
    assert response.status_code == 403
    assert not models.OperatorOrganizationRole.objects.exists()


def test_get_returns_the_scope(client):
    """Départements come as stored on organizations, EPCIs with their name if known."""
    factories.OrganizationFactory(type="epci", siren="200000001", name="CC du Test")
    operator = factories.OperatorFactory(
        config={"departements": ["01", "2a"], "epcis": ["200000001", "200000002"]}
    )

    response = client.get(_url(operator))

    assert response.status_code == 200
    assert response.json() == {
        "departements": ["01", "2A"],
        "epcis": [
            {"siren": "200000001", "name": "CC du Test"},
            {"siren": "200000002", "name": None},
        ],
    }


def test_get_without_configured_scope(client):
    """No configured départements nor EPCIs, nothing is in scope."""
    operator = factories.OperatorFactory(config={})

    assert client.get(_url(operator)).json() == {"departements": [], "epcis": []}


def test_preview_statuses(client, operator):
    """Each line is new, already managed, outside the scope, unknown or invalid."""
    factories.OrganizationFactory(
        type="commune", code_insee="01001", departement_code_insee="01"
    )
    existing = factories.OrganizationFactory(
        type="commune", code_insee="01002", departement_code_insee="01"
    )
    factories.OperatorOrganizationRoleFactory(operator=operator, organization=existing)
    factories.OrganizationFactory(
        type="commune", code_insee="75056", departement_code_insee="75"
    )
    factories.OrganizationFactory(
        type="epci", siren="200000001", departement_code_insee="2a", code_insee=None
    )

    response = client.post(
        _preview_url(operator),
        {"codes": "01001\n01002\n75056\n200000001\n99999\n123456\nabc"},
    )

    assert response.status_code == 200
    assert _statuses(response) == {
        ("01001", "new"),
        ("01002", "existing"),
        ("75056", "outside_scope"),
        ("200000001", "new"),
        ("99999", "not_found"),
        ("123456", "invalid"),
        ("abc", "invalid"),
    }
    assert response.json()["departements"] == ["01", "2A"]
    assert response.json()["can_bypass_scope"] is True


def test_preview_epcis_extend_the_departements(client):
    """In scope is: in a département OR in an EPCI of the operator."""
    operator = factories.OperatorFactory(
        config={"departements": ["01"], "epcis": ["200000001"]}
    )
    # In a département only.
    factories.OrganizationFactory(
        type="commune",
        code_insee="01001",
        departement_code_insee="01",
        epci_siren="200000009",
    )
    # In an EPCI only, in another département.
    factories.OrganizationFactory(
        type="commune",
        code_insee="75001",
        departement_code_insee="75",
        epci_siren="200000001",
    )
    # The EPCI itself, in another département.
    factories.OrganizationFactory(
        type="epci",
        siren="200000001",
        code_insee=None,
        departement_code_insee="75",
        epci_siren=None,
    )
    # In neither.
    factories.OrganizationFactory(
        type="commune",
        code_insee="75002",
        departement_code_insee="75",
        epci_siren="200000002",
    )

    response = client.post(
        _preview_url(operator), {"codes": "01001\n75001\n200000001\n75002"}
    )

    assert _statuses(response) == {
        ("01001", "new"),
        ("75001", "new"),
        ("200000001", "new"),
        ("75002", "outside_scope"),
    }


def test_preview_cleans_and_dedupes_the_lines(client, operator):
    """Spaces, dashes and blank lines are ignored; a code listed twice shows once."""
    factories.OrganizationFactory(
        type="commune",
        siren="123456789",
        code_insee="01001",
        departement_code_insee="01",
    )

    response = client.post(
        _preview_url(operator),
        {"codes": "  01001 \n\n01 001\n123-456-789\n123456789\n"},
    )

    entries = response.json()["entries"]
    # 01001 once; the SIREN names the same organization, which is not listed twice.
    assert [(entry["code"], entry["status"]) for entry in entries] == [("01001", "new")]


@pytest.mark.parametrize("org_type", ["departement", "epci", "region", "other"])
def test_preview_insee_only_names_communes(client, operator, org_type):
    """An INSEE code is a commune's: another type stored with the same code is not."""
    factories.OrganizationFactory(
        type=org_type, code_insee="01001", siren=None, departement_code_insee="01"
    )

    response = client.post(_preview_url(operator), {"codes": "01001"})

    assert _statuses(response) == {("01001", "not_found")}


def test_preview_siren_names_communes_epcis_and_departements_only(client, operator):
    """A SIREN can name any of the three types, but not a région or another type."""
    for index, org_type in enumerate(("commune", "epci", "departement")):
        factories.OrganizationFactory(
            type=org_type,
            siren=f"30000000{index}",
            code_insee=None,
            departement_code_insee="01",
        )
    for index, org_type in enumerate(("region", "other"), start=3):
        factories.OrganizationFactory(
            type=org_type,
            siren=f"30000000{index}",
            code_insee=None,
            departement_code_insee="01",
        )

    response = client.post(
        _preview_url(operator),
        {"codes": "\n".join(f"30000000{index}" for index in range(5))},
    )

    assert _statuses(response) == {
        ("300000000", "new"),
        ("300000001", "new"),
        ("300000002", "new"),
        ("300000003", "not_found"),
        ("300000004", "not_found"),
    }


def test_preview_siren_matching_several_organizations(client, operator):
    """Every organization behind the SIREN is listed, by name."""
    factories.OrganizationFactory(
        type="commune",
        name="Zeta",
        siren="400000000",
        code_insee="01001",
        departement_code_insee="01",
    )
    factories.OrganizationFactory(
        type="epci",
        name="Alpha",
        siren="400000000",
        code_insee=None,
        departement_code_insee="01",
    )

    response = client.post(_preview_url(operator), {"codes": "400000000"})

    assert [
        (entry["organization"]["name"], entry["organization"]["type"])
        for entry in response.json()["entries"]
    ] == [("Alpha", "epci"), ("Zeta", "commune")]


def test_preview_organization_without_departement_is_outside(client, operator):
    """An organization with no département (and no EPCI in scope) is outside."""
    factories.OrganizationFactory(
        type="commune",
        code_insee="01001",
        departement_code_insee=None,
        epci_siren=None,
    )

    response = client.post(_preview_url(operator), {"codes": "01001"})

    assert _statuses(response) == {("01001", "outside_scope")}


@pytest.mark.parametrize("config", [{}, {"departements": [], "epcis": []}, None])
def test_preview_without_scope_everything_is_outside(client, config):
    """An operator with no départements nor EPCIs covers nothing."""
    operator = factories.OperatorFactory(config=config)
    factories.OrganizationFactory(
        type="commune", code_insee="01001", departement_code_insee="01"
    )

    response = client.post(_preview_url(operator), {"codes": "01001"})

    assert _statuses(response) == {("01001", "outside_scope")}


def test_preview_writes_nothing(client, operator):
    """The first screen is a dry run."""
    factories.OrganizationFactory(
        type="commune", code_insee="01001", departement_code_insee="01"
    )

    client.post(_preview_url(operator), {"codes": "01001"})

    assert not models.OperatorOrganizationRole.objects.exists()


def test_preview_requires_codes(client, operator):
    """An empty textarea is a mistake, not an empty preview."""
    assert client.post(_preview_url(operator), {"codes": ""}).status_code == 400
    assert client.post(_preview_url(operator), {}).status_code == 400


def test_confirm_adds_the_organizations(client, operator):
    """New organizations get an admin role; the ones already managed are left alone."""
    new = factories.OrganizationFactory(departement_code_insee="01")
    existing = factories.OrganizationFactory(departement_code_insee="01")
    role = factories.OperatorOrganizationRoleFactory(
        operator=operator, organization=existing, operator_admins_have_admin_role=True
    )

    response = client.post(
        _url(operator),
        {"organizations": [str(new.id), str(existing.id)]},
        format="json",
    )

    assert response.status_code == 201
    assert response.json() == {"created": 1, "already_existing": 1}
    created = models.OperatorOrganizationRole.objects.get(
        operator=operator, organization=new
    )
    assert created.role == "admin"
    assert created.operator_admins_have_admin_role is False
    role.refresh_from_db()
    assert role.operator_admins_have_admin_role is True


def test_confirm_refuses_organizations_outside_the_scope(client, operator):
    """Without the bypass, one outside organization stops the whole addition."""
    inside = factories.OrganizationFactory(departement_code_insee="01")
    outside = factories.OrganizationFactory(departement_code_insee="75", name="Paris")

    response = client.post(
        _url(operator),
        {"organizations": [str(inside.id), str(outside.id)]},
        format="json",
    )

    assert response.status_code == 400
    assert "Paris" in response.json()["detail"]
    assert not models.OperatorOrganizationRole.objects.exists()


def test_confirm_superuser_can_bypass_the_scope(client, operator):
    """A superuser who explicitly bypasses the scope adds outside organizations."""
    outside = factories.OrganizationFactory(departement_code_insee="75")

    response = client.post(
        _url(operator),
        {"organizations": [str(outside.id)], "allow_outside_scope": True},
        format="json",
    )

    assert response.status_code == 201
    assert models.OperatorOrganizationRole.objects.filter(
        operator=operator, organization=outside
    ).exists()


def test_confirm_corsica_codes_match_whatever_the_case(client, operator):
    """A département configured as 2a matches organizations stored as 2A."""
    corsica = factories.OrganizationFactory(departement_code_insee="2A")

    response = client.post(
        _url(operator), {"organizations": [str(corsica.id)]}, format="json"
    )

    assert response.status_code == 201


@pytest.mark.parametrize("org_type", ["region", "other"])
def test_confirm_refuses_unsupported_types(client, operator, org_type):
    """Only communes, EPCIs and départements can be added, bypass or not."""
    organization = factories.OrganizationFactory(
        type=org_type, departement_code_insee="01"
    )

    response = client.post(
        _url(operator),
        {"organizations": [str(organization.id)], "allow_outside_scope": True},
        format="json",
    )

    assert response.status_code == 400
    assert not models.OperatorOrganizationRole.objects.exists()


def test_confirm_refuses_unknown_organizations(client, operator):
    """An id that is not an organization is refused, and nothing is added."""
    known = factories.OrganizationFactory(departement_code_insee="01")

    response = client.post(
        _url(operator),
        {
            "organizations": [
                str(known.id),
                "00000000-0000-0000-0000-000000000000",
            ]
        },
        format="json",
    )

    assert response.status_code == 400
    assert not models.OperatorOrganizationRole.objects.exists()


def test_confirm_requires_organizations(client, operator):
    """An empty confirmation is a mistake."""
    response = client.post(_url(operator), {"organizations": []}, format="json")

    assert response.status_code == 400


def test_add_organizations_refuses_outside_without_the_bypass(operator):
    """The service refuses by default: it is what a non-superuser will get."""
    outside = factories.OrganizationFactory(departement_code_insee="75")

    with pytest.raises(organization_import.OutsideScopeError):
        organization_import.add_organizations(operator, [outside])

    assert not models.OperatorOrganizationRole.objects.exists()


def test_confirm_accepts_organizations_in_an_epci_of_the_operator(client):
    """An EPCI of the operator is as good as a département."""
    operator = factories.OperatorFactory(config={"epcis": ["200000001"]})
    member = factories.OrganizationFactory(
        type="commune", departement_code_insee="75", epci_siren="200000001"
    )

    response = client.post(
        _url(operator), {"organizations": [str(member.id)]}, format="json"
    )

    assert response.status_code == 201


def test_confirm_only_touches_the_url_operator(client, operator):
    """Another operator's roles are neither read nor changed."""
    other = factories.OperatorFactory(config={"departements": ["01"]})
    organization = factories.OrganizationFactory(departement_code_insee="01")
    factories.OperatorOrganizationRoleFactory(operator=other, organization=organization)

    response = client.post(
        _url(operator), {"organizations": [str(organization.id)]}, format="json"
    )

    assert response.json() == {"created": 1, "already_existing": 0}
    assert models.OperatorOrganizationRole.objects.count() == 2


def test_preview_existing_wins_over_outside(client, operator):
    """An organization already managed is reported as such, even outside the scope."""
    outside = factories.OrganizationFactory(
        type="commune", code_insee="75001", departement_code_insee="75"
    )
    factories.OperatorOrganizationRoleFactory(operator=operator, organization=outside)

    response = client.post(_preview_url(operator), {"codes": "75001"})

    assert _statuses(response) == {("75001", "existing")}


def test_preview_another_operators_role_is_not_existing(client, operator):
    """Only the operator of the URL counts as already managing the organization."""
    organization = factories.OrganizationFactory(
        type="commune", code_insee="01001", departement_code_insee="01"
    )
    factories.OperatorOrganizationRoleFactory(
        operator=factories.OperatorFactory(), organization=organization
    )

    response = client.post(_preview_url(operator), {"codes": "01001"})

    assert _statuses(response) == {("01001", "new")}


def test_preview_repeated_unknown_and_invalid_lines_show_once(client, operator):
    """Pasting the same bad line twice does not list it twice."""
    response = client.post(
        _preview_url(operator), {"codes": "99999\n99 999\nabc\nabc\n123456"}
    )

    assert [(e["code"], e["status"]) for e in response.json()["entries"]] == [
        ("99999", "not_found"),
        ("abc", "invalid"),
        ("123456", "invalid"),
    ]


def test_preview_siret_names_communes_epcis_and_departements_only(client, operator):
    """A SIRET names one organization, of the same three types as a SIREN."""
    for index, org_type in enumerate(("commune", "epci", "departement", "region")):
        factories.OrganizationFactory(
            type=org_type,
            siret=f"5000000000000{index}",
            siren=f"60000000{index}",
            code_insee=None,
            departement_code_insee="01",
        )

    response = client.post(
        _preview_url(operator),
        {"codes": "\n".join(f"5000000000000{index}" for index in range(4))},
    )

    assert _statuses(response) == {
        ("50000000000000", "new"),
        ("50000000000001", "new"),
        ("50000000000002", "new"),
        ("50000000000003", "not_found"),
    }


def test_preview_siret_is_checked_against_the_scope(client, operator):
    """The scope applies to a SIRET as to any other code."""
    factories.OrganizationFactory(
        type="commune", siret="50000000000010", departement_code_insee="75"
    )

    response = client.post(_preview_url(operator), {"codes": "500 000 000 000 10"})

    assert _statuses(response) == {("50000000000010", "outside_scope")}


def test_preview_siret_and_siren_of_the_same_organization_show_once(client, operator):
    """Named by its SIREN and by its SIRET, an organization is listed once."""
    factories.OrganizationFactory(
        type="commune",
        siren="123456789",
        siret="12345678900012",
        code_insee=None,
        departement_code_insee="01",
    )

    response = client.post(
        _preview_url(operator), {"codes": "123456789\n12345678900012"}
    )

    assert [(e["code"], e["status"]) for e in response.json()["entries"]] == [
        ("123456789", "new")
    ]


@pytest.mark.parametrize(
    ("typed", "code"),
    [("1001", "01001"), ("12345678", "012345678"), ("1234567890123", "01234567890123")],
)
def test_preview_restores_the_leading_zero_a_spreadsheet_drops(
    client, operator, typed, code
):
    """INSEE codes, SIRENs and SIRETs starting with 0 come back with it."""
    factories.OrganizationFactory(
        type="commune",
        code_insee=code if len(code) == 5 else None,
        siren=code if len(code) == 9 else None,
        siret=code if len(code) == 14 else "99999999999999",
        departement_code_insee="01",
    )

    response = client.post(_preview_url(operator), {"codes": typed})

    assert _statuses(response) == {(code, "new")}


@pytest.mark.parametrize("typed", ["2a004", "2A 004", "2B-004"])
def test_preview_corsican_insee_codes(client, typed):
    """Corsican communes have an INSEE code starting with 2A or 2B, in any case."""
    operator = factories.OperatorFactory(config={"departements": ["2A", "2B"]})
    code = typed.replace(" ", "").replace("-", "").upper()
    factories.OrganizationFactory(
        type="commune", code_insee=code, departement_code_insee=code[:2]
    )

    response = client.post(_preview_url(operator), {"codes": typed})

    assert _statuses(response) == {(code, "new")}


@pytest.mark.parametrize(
    "typed", ["123", "1234567", "12345678901", "123456789012345", "2C004", "12345678A"]
)
def test_preview_other_lengths_are_invalid(client, operator, typed):
    """Only 5, 9 and 14 digits (one less, for a lost zero) are codes."""
    response = client.post(_preview_url(operator), {"codes": typed})

    assert _statuses(response) == {(typed, "invalid")}


def test_preview_refuses_too_many_lines(client, operator):
    """A list longer than the limit is a mistake, not a long job."""
    limit = organization_import.MAX_LINES

    assert (
        client.post(
            _preview_url(operator), {"codes": "\n".join(["99999"] * limit)}
        ).status_code
        == 200
    )
    assert (
        client.post(
            _preview_url(operator), {"codes": "\n".join(["99999"] * (limit + 1))}
        ).status_code
        == 400
    )


def test_preview_refuses_codes_naming_too_many_organizations(client, operator):
    """What the preview lists has to fit in one confirmation."""
    for insee in ("01001", "01002"):
        factories.OrganizationFactory(
            type="commune", code_insee=insee, departement_code_insee="01"
        )

    with mock.patch.object(organization_import, "MAX_ORGANIZATIONS", 2):
        assert (
            client.post(_preview_url(operator), {"codes": "01001\n01002"}).status_code
            == 200
        )
    with mock.patch.object(organization_import, "MAX_ORGANIZATIONS", 1):
        response = client.post(_preview_url(operator), {"codes": "01001\n01002"})

    assert response.status_code == 400
    assert "more than 1 organizations" in response.json()["detail"]


def test_add_organizations_counts_only_the_roles_it_inserted(operator):
    """A role created by another request in the meantime is not counted as created."""
    organization = factories.OrganizationFactory(departement_code_insee="01")
    manager = models.OperatorOrganizationRole.objects
    real_bulk_create = manager.bulk_create

    def concurrent_request(roles, **kwargs):
        factories.OperatorOrganizationRoleFactory(
            operator=operator, organization=organization
        )
        return real_bulk_create(roles, **kwargs)

    with mock.patch.object(manager, "bulk_create", side_effect=concurrent_request):
        result = organization_import.add_organizations(operator, [organization])

    assert result == (0, 1)
    assert models.OperatorOrganizationRole.objects.count() == 1


def test_add_organizations_is_logged_without_the_payload(operator, caplog):
    """Counts and ids are logged, not the names of the organizations."""
    inside = factories.OrganizationFactory(departement_code_insee="01", name="Secret")
    outside = factories.OrganizationFactory(departement_code_insee="75", name="Hidden")

    with caplog.at_level("INFO", logger="core.services.organization_import"):
        with pytest.raises(organization_import.OutsideScopeError):
            organization_import.add_organizations(operator, [inside, outside])
        organization_import.add_organizations(operator, [inside])

    assert [(r.levelname, r.getMessage()) for r in caplog.records] == [
        (
            "WARNING",
            f"Organizations import refused: operator={operator.id}, outside_scope=1",
        ),
        (
            "INFO",
            f"Organizations imported: operator={operator.id}, created=1, "
            "already_existing=0, outside_scope=0",
        ),
    ]


def test_confirm_refuses_too_many_organizations(client, operator):
    """The confirmation is bounded as the preview is."""
    ids = ["00000000-0000-0000-0000-000000000000"] * (
        organization_import.MAX_ORGANIZATIONS + 1
    )

    response = client.post(_url(operator), {"organizations": ids}, format="json")

    # Refused by the validation, not for naming unknown organizations.
    assert response.status_code == 400
    assert "organizations" in response.json()


def test_preview_follows_the_order_of_the_lines(client, operator):
    """Entries come back in the order the codes were typed."""
    for insee in ("01003", "01001", "01002"):
        factories.OrganizationFactory(
            type="commune", code_insee=insee, departement_code_insee="01"
        )

    response = client.post(
        _preview_url(operator), {"codes": "01003\n99999\n01001\n01002"}
    )

    assert [e["code"] for e in response.json()["entries"]] == [
        "01003",
        "99999",
        "01001",
        "01002",
    ]


def test_confirm_ignores_roles_already_held_outside_the_scope(client, operator):
    """Only what is added is checked against the scope, not what is already there."""
    held = factories.OrganizationFactory(departement_code_insee="75")
    factories.OperatorOrganizationRoleFactory(operator=operator, organization=held)
    new = factories.OrganizationFactory(departement_code_insee="01")

    response = client.post(
        _url(operator),
        {"organizations": [str(held.id), str(new.id)]},
        format="json",
    )

    assert response.status_code == 201
    assert response.json() == {"created": 1, "already_existing": 1}


def test_confirm_organization_listed_twice_is_added_once(client, operator):
    """The same id twice is one organization."""
    organization = factories.OrganizationFactory(departement_code_insee="01")

    response = client.post(
        _url(operator),
        {"organizations": [str(organization.id), str(organization.id)]},
        format="json",
    )

    assert response.json() == {"created": 1, "already_existing": 0}
    assert models.OperatorOrganizationRole.objects.count() == 1


@pytest.fixture(name="operator_admin_client")
def fixture_operator_admin_client(operator):
    """A client for a plain operator admin, with the beta superuser gate lifted.

    This is the situation once the page is opened to operators: the scope is then
    the only thing between them and any organization.
    """
    user = factories.UserFactory()
    factories.UserOperatorRoleFactory(user=user, operator=operator)
    client = _json_client()
    client.force_login(user)
    with mock.patch.object(
        OperatorAddOrganizationsBaseView,
        "permission_classes",
        [
            permissions.IsAuthenticatedWithAnyMethod,
            permissions.OperatorAccessPermission,
        ],
    ):
        yield client


def test_non_superuser_preview_cannot_bypass(operator_admin_client, operator):
    """Outside organizations are reported as a refusal, not a warning."""
    factories.OrganizationFactory(
        type="commune", code_insee="75001", departement_code_insee="75"
    )

    response = operator_admin_client.post(_preview_url(operator), {"codes": "75001"})

    assert response.status_code == 200
    assert _statuses(response) == {("75001", "outside_scope")}
    assert response.json()["can_bypass_scope"] is False


def test_non_superuser_cannot_bypass_the_scope(operator_admin_client, operator):
    """The bypass flag is ignored for anyone but a superuser."""
    inside = factories.OrganizationFactory(departement_code_insee="01")
    outside = factories.OrganizationFactory(departement_code_insee="75")

    response = operator_admin_client.post(
        _url(operator),
        {
            "organizations": [str(inside.id), str(outside.id)],
            "allow_outside_scope": True,
        },
        format="json",
    )

    assert response.status_code == 400
    assert not models.OperatorOrganizationRole.objects.exists()


def test_non_superuser_can_add_inside_the_scope(operator_admin_client, operator):
    """Inside the scope, nothing changes for a non-superuser."""
    inside = factories.OrganizationFactory(departement_code_insee="01")

    response = operator_admin_client.post(
        _url(operator), {"organizations": [str(inside.id)]}, format="json"
    )

    assert response.status_code == 201
