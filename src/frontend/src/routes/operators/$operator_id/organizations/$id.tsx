import { createFileRoute } from "@tanstack/react-router";
import { useMemo } from "react";
import { useTranslation } from "react-i18next";
import { Icon, IconSize, Spinner, Tooltip } from "@gouvfr-lasuite/ui-components";

import {
  useOperatorsOrganizationsRetrieve,
} from "@/features/api/gen";
import { useOrganizationServices } from "@/hooks/useQueries";
import { Container } from "@/features/layouts/components/container/Container";
import { useOperatorContext } from "@/features/providers/operator";
import { optionalString } from "@/features/router/search";
import { AccountsTab } from "@/features/ui/components/accounts/AccountsTab";
import { Breadcrumbs } from "@/features/ui/components/breadcrumbs/Breadcrumbs";
import { useBreadcrumbOperator } from "@/features/ui/components/breadcrumbs/Parts";
import { RpntBadge } from "@/features/ui/components/organization/RpntBadge";
import { ServiceBlockDispatcher } from "@/features/ui/components/service/ServiceBlockDispatcher";
import { SERVICE_TYPE_PROCONNECT } from "@/features/services/types";

type Tab = "services" | "accounts";

export type OrganizationSearch = {
  // Absent: the services tab.
  tab?: "accounts";
  // Filters of the accounts tab.
  role?: string;
  type?: string;
};

const OrganizationPage = () => {
  const navigate = Route.useNavigate();
  const { operator_id: operatorId, id: organizationId } = Route.useParams();
  const search = Route.useSearch();
  const { t } = useTranslation();

  const activeTab: Tab = search.tab ?? "services";

  const handleTabChange = (tab: Tab) => {
    void navigate({
      search: (previous) => ({
        ...previous,
        tab: tab === "accounts" ? "accounts" : undefined,
        role: undefined,
      }),
    });
  };

  const { operator, isOperatorLoading } = useOperatorContext();
  const organizationQuery = useOperatorsOrganizationsRetrieve(
    operatorId,
    organizationId
  );
  const organization = organizationQuery.data?.data;
  const servicesQuery = useOrganizationServices(operatorId, organizationId);
  const services = servicesQuery.data?.data;
  const breadcrumbOperator = useBreadcrumbOperator(
    operatorId,
    operator,
    isOperatorLoading
  );

  // Set ProConnect service at the beginning of the list, then sort by display priority.
  const servicesOrdered = useMemo(() => {
    if (!services?.results) {
      return [];
    }
    return [...services.results]
      .filter((service) => !service.hidden)
      .sort((a, b) => {
        const aIsProConnect = a.type === SERVICE_TYPE_PROCONNECT;
        const bIsProConnect = b.type === SERVICE_TYPE_PROCONNECT;
        if (aIsProConnect && !bIsProConnect) return -1;
        if (!aIsProConnect && bIsProConnect) return 1;
        const priorityA = a.operator_config?.display_priority ?? -Infinity;
        const priorityB = b.operator_config?.display_priority ?? -Infinity;
        return priorityB - priorityA; // descending order, nulls at the end
      });
  }, [services]);


  return (
    <Container
      titleNode={
        <>
          <Breadcrumbs
            items={[
              breadcrumbOperator,
              {
                content: (
                  <button
                    className="c__breadcrumbs__button"
                    data-testid="breadcrumb-button"
                    onClick={() => void navigate({ search: {} })}
                  >
                    {organization?.name}
                    {organizationQuery.isLoading && <Spinner />}
                  </button>
                ),
              },
            ]}
          />
          <div className="dc__container__content__subtitle">
            {activeTab === "services"
              ? t(
                  organization?.type === "commune"
                    ? "organizations.services.subtitle_commune"
                    : organization?.type === "region"
                      ? "organizations.services.subtitle_region"
                      : organization?.type === "departement"
                        ? "organizations.services.subtitle_departement"
                        : "organizations.services.subtitle_organisation",
                )
              : t("accounts.search")}
          </div>
        </>
      }
    >
      <div className="dc__organization__header">
        <div>
          <div className="dc__organization__header__top">
            <span className="dc__organization__header__top__name">
              {organization?.name}
              <span className="dc__organization__header__top__code_postal">
                <>
                {organization?.type === "commune" ? (
                  <>
                  ·{organization?.code_postal}
                  </>
                ) : (
                  organization?.type === "region" ? (
                    <>
                      ·{t("organizations.filter.types.region")}
                    </>
                  ) : (
                    organization?.type === "departement" ? (
                      <>
                      ·{t("organizations.filter.types.departement")}
                      </>
                    ) : (
                      organization?.type === "epci" ? (
                        <>
                        ·{t("organizations.filter.types.epci")}
                        </>
                      ) : ""
                    
                  )))}
                </>
              </span>
            </span>
          </div>
          <div className="dc__organization__header__details">
            {!!organization?.population && (
              <div className="dc__organization__header__details__item">
                <span className="dc__organization__header__details__item__label">
                  {t("organizations.details.population")}
                </span>
                <span className="dc__organization__header__details__item__value">
                  {organization?.population}
                </span>
              </div>
            )}
            {organization?.siret && organization?.type !== "other" && (
              <div className="dc__organization__header__details__item">
                <span className="dc__organization__header__details__item__label">
                  {t("organizations.details.rpnt")}
                  <Tooltip content={t("organizations.details.rpnt_tooltip")}>
                    <Icon name="info" size={IconSize.SMALL} style={{ cursor: "help", marginLeft: "4px", verticalAlign: "middle" }} />
                  </Tooltip>
                </span>
                <span className="dc__organization__header__details__item__value">
                  <RpntBadge rpnt={organization.rpnt} siret={organization.siret} />
                </span>
              </div>
            )}
            {organization && (
            <div className="dc__organization__header__details__item">
                <span className="dc__organization__header__details__item__label">
                  {t("organizations.details.contact")}
                </span>
                <span className="dc__organization__header__details__item__value dc__organization__header__details__item__value--contact">
                  <div>
                    {organization.site_internet ? (
                      <a href={organization.site_internet} target="_blank" rel="noopener noreferrer">
                        {organization.site_internet.replace("https://", "").replace("http://", "").replace("www.", "").replace(/\/$/, "")}
                      </a>
                    ) : (
                      <span>{t("organizations.details.website_missing")}</span>
                    )}
                  </div>
                  <div>
                    {organization.adresse_messagerie ? (
                      <a href={`mailto:${organization.adresse_messagerie}`}>{organization.adresse_messagerie}</a>
                    ) : (
                      <span>{t("organizations.details.email_missing")}</span>
                    )}
                  </div>
                </span>
              </div>
            )}
          </div>
        </div>
        <div>
          <div className="dc__organization__header__image"></div>
        </div>
      </div>
      <div className="dc__organization__tabs">
        <button
          className={`dc__organization__tabs__tab ${activeTab === "services" ? "dc__organization__tabs__tab--active" : ""}`}
          onClick={() => handleTabChange("services")}
        >
          {t("organizations.tabs.services")}
        </button>
        <button
          className={`dc__organization__tabs__tab ${activeTab === "accounts" ? "dc__organization__tabs__tab--active" : ""}`}
          onClick={() => handleTabChange("accounts")}
        >
          {t("organizations.tabs.accounts")}
        </button>
      </div>
      {activeTab === "services" && (
        <div
          className={`dc__services__list ${
            servicesQuery.isFetching ? "dc__services__list--fetching" : ""
          }`}
        >
          {servicesQuery.isLoading || !organization || !operator ? (
            <Spinner />
          ) : (
            servicesOrdered?.map((service) => (
              <ServiceBlockDispatcher
                key={service.id}
                service={service}
                organization={organization}
              />
            ))
          )}
        </div>
      )}
      {activeTab === "accounts" && (
        <AccountsTab
          operatorId={operatorId}
          organizationId={organizationId}
        />
      )}
    </Container>
  );
};

export const Route = createFileRoute("/operators/$operator_id/organizations/$id")({
  validateSearch: (search: Record<string, unknown>): OrganizationSearch => ({
    tab: search.tab === "accounts" ? "accounts" : undefined,
    role: optionalString(search.role),
    type: optionalString(search.type),
  }),
  component: OrganizationPage,
});
