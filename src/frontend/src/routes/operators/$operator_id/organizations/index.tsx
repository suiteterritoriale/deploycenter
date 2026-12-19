import { createFileRoute, Navigate } from "@tanstack/react-router";
import { useTranslation } from "react-i18next";
import { Spinner } from "@gouvfr-lasuite/ui-components";

import { Container } from "@/features/layouts/components/container/Container";
import { useOperatorContext } from "@/features/providers/operator";
import { Breadcrumbs } from "@/features/ui/components/breadcrumbs/Breadcrumbs";
import { useBreadcrumbOperator } from "@/features/ui/components/breadcrumbs/Parts";
import { optionalString } from "@/features/router/search";
import { useOperatorsOrganizationsList } from "@/features/api/gen";
import type { OrganizationSearch } from "./$id";

type ResolverSearch = OrganizationSearch & {
  siret?: string;
  siren?: string;
  search?: string;
};

/**
 * Resolver route: /operators/:operator_id/organizations?siret=XYZ (or ?siren=, ?search=).
 *
 * Looks up the organization by its identifier and redirects to the canonical
 * detail URL /operators/:operator_id/organizations/:id, with the detail page's
 * own params (tab, role, type). The backend `search` param matches SIRET and
 * SIREN exactly (SIRET ranked first), so we reuse it.
 */
const OrganizationResolverPage = () => {
  const { t } = useTranslation();
  const { operator_id: operatorId } = Route.useParams();
  const { siret, siren, search, ...forwarded } = Route.useSearch();
  const searchTerm = (siret || siren || search || "").trim();

  const { operator, isOperatorLoading } = useOperatorContext();
  const breadcrumbOperator = useBreadcrumbOperator(
    operatorId,
    operator,
    isOperatorLoading
  );

  const { data, isLoading } = useOperatorsOrganizationsList(
    operatorId,
    { search: searchTerm },
    { query: { enabled: !!searchTerm } }
  );

  const match = data?.data.results[0];
  if (match) {
    return (
      <Navigate
        to="/operators/$operator_id/organizations/$id"
        params={{ operator_id: operatorId, id: match.id }}
        search={forwarded}
        replace
      />
    );
  }

  const notFound = !!searchTerm && !isLoading;

  return (
    <Container titleNode={<Breadcrumbs items={[breadcrumbOperator]} />}>
      <div className="dc__organization__resolver">
        {!searchTerm ? (
          <p>{t("organizations.redirect.missing_identifier")}</p>
        ) : notFound ? (
          <p>{t("organizations.redirect.not_found")}</p>
        ) : (
          <div>
            <Spinner /> {t("organizations.redirect.searching")}
          </div>
        )}
      </div>
    </Container>
  );
};

export const Route = createFileRoute("/operators/$operator_id/organizations/")({
  validateSearch: (search: Record<string, unknown>): ResolverSearch => ({
    siret: optionalString(search.siret),
    siren: optionalString(search.siren),
    search: optionalString(search.search),
    tab: search.tab === "accounts" ? "accounts" : undefined,
    role: optionalString(search.role),
    type: optionalString(search.type),
  }),
  component: OrganizationResolverPage,
});
