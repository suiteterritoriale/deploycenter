import { keepPreviousData } from "@tanstack/react-query";
import { createFileRoute, Link } from "@tanstack/react-router";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  Badge,
  DataGrid,
  Icon,
  Input,
  Select,
  SortModel,
  Tooltip,
  usePagination,
} from "@gouvfr-lasuite/ui-components";

import {
  OperatorsOrganizationsListRpnt,
  useOperatorsOrganizationsList,
  useOperatorsServicesRetrieve,
} from "@/features/api/gen";
import { sortModelToOrdering } from "@/features/api/utils";
import { Container } from "@/features/layouts/components/container/Container";
import { useOperatorContext } from "@/features/providers/operator";
import { Breadcrumbs } from "@/features/ui/components/breadcrumbs/Breadcrumbs";
import { useBreadcrumbOperator } from "@/features/ui/components/breadcrumbs/Parts";
import { RpntBadge } from "@/features/ui/components/organization/RpntBadge";
import { selectedChoice, selectedValue } from "@/features/ui/utils/select";

const RPNT_CHOICES = Object.values(OperatorsOrganizationsListRpnt);

const OrganizationsPage = () => {
  const { operator_id: operatorId } = Route.useParams();
  const { t } = useTranslation();

  const { operator, isOperatorLoading } = useOperatorContext();

  const [sortModel, setSortModel] = useState<SortModel>([]);
  const [search, setSearch] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [serviceFilter, setServiceFilter] = useState("");
  const [rpntFilter, setRpntFilter] = useState<OperatorsOrganizationsListRpnt>();
  const pagination = usePagination({
    defaultPage: 1,
    pageSize: 20,
  });

  const operatorServices = useOperatorsServicesRetrieve(operatorId).data?.data;

  const organizationsQuery = useOperatorsOrganizationsList(
    operatorId,
    {
      page: pagination.page,
      search: search || undefined,
      ordering: sortModelToOrdering(sortModel) || undefined,
      type: typeFilter || undefined,
      service: serviceFilter ? Number(serviceFilter) : undefined,
      rpnt: rpntFilter,
    },
    {
      query: {
        // Searching and paging change the key. Without this the data drops to
        // undefined for the length of the request, which blanks the list being
        // read.
        placeholderData: keepPreviousData,
      },
    }
  );
  const organizations = organizationsQuery.data?.data;
  const isLoading = organizationsQuery.isLoading;

  // Update pages count when organizations are fetched.
  useEffect(() => {
    if (organizations) {
      pagination.setPagesCount(
        Math.ceil(organizations.count / pagination.pageSize)
      );
    }
  }, [organizations]);

  const breadcrumbOperator = useBreadcrumbOperator(
    operatorId,
    operator,
    isOperatorLoading
  );

  const searchTimeout = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Clear timeout when component unmounts.
  useEffect(() => {
    return () => {
      if (searchTimeout.current) {
        clearTimeout(searchTimeout.current);
      }
    };
  }, []);

  const onSearchChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const value = e.target.value;
    if (searchTimeout.current) {
      clearTimeout(searchTimeout.current);
    }
    searchTimeout.current = setTimeout(() => {
      setSearch(value);
      // Reset pagination to page 1 when search changes
      if (pagination.page !== 1) {
        pagination.setPage(1);
      }
    }, 300);
  };

  return (
    <Container
      titleNode={
        <>
          <Breadcrumbs items={[breadcrumbOperator]} />
          <div className="dc__container__content__subtitle">
            {t("organizations.subtitle")}
          </div>
        </>
      }
    >
      <div className="dc__organizations__search">
        <Input
          icon={<Icon name="search" />}
          label={t("organizations.search")}
          fullWidth
          onChange={onSearchChange}
        />
        <div className="dc__organizations__search__filters">
          <Select
            label={t("organizations.filter.type")}
            value={typeFilter}
            onChange={(e) => {
              setTypeFilter(selectedValue(e.target.value));
              // Reset pagination to page 1 when filter changes
              if (pagination.page !== 1) {
                pagination.setPage(1);
              }
            }}
            options={[
              { label: t("organizations.filter.types.all_types"), value: "" },
              { label: t("organizations.filter.types.commune"), value: "commune" },
              { label: t("organizations.filter.types.epci"), value: "epci" },
              { label: t("organizations.filter.types.departement"), value: "departement" },
              { label: t("organizations.filter.types.region"), value: "region" },
              { label: t("organizations.filter.types.other"), value: "other" },
            ]}
          />
          <Select
            label={t("organizations.filter.service")}
            value={serviceFilter}
            onChange={(e) => {
              setServiceFilter(selectedValue(e.target.value));
              if (pagination.page !== 1) {
                pagination.setPage(1);
              }
            }}
            options={[
              { label: t("organizations.filter.services.all"), value: "" },
              ...(operatorServices?.results || []).map((service) => ({
                label: service.instance_name
                  ? `${service.name} (${service.instance_name})`
                  : service.name,
                value: String(service.id),
              })),
            ]}
          />
          <Select
            className="dc__organizations__search__filters__rpnt"
            label={t("organizations.filter.rpnt")}
            value={rpntFilter ?? ""}
            onChange={(e) => {
              setRpntFilter(selectedChoice(e.target.value, RPNT_CHOICES));
              if (pagination.page !== 1) {
                pagination.setPage(1);
              }
            }}
            options={[
              { label: t("organizations.filter.rpnt_criteria.all"), value: "" },
              { label: t("organizations.filter.rpnt_criteria.a"), value: "a" },
              { label: t("organizations.filter.rpnt_criteria.not_a"), value: "!a" },
              { label: t("organizations.filter.rpnt_criteria.site"), value: "1.a" },
              { label: t("organizations.filter.rpnt_criteria.not_site"), value: "!1.a" },
              { label: t("organizations.filter.rpnt_criteria.mail"), value: "2.a" },
              { label: t("organizations.filter.rpnt_criteria.not_mail"), value: "!2.a" },
            ]}
          />
        </div>
      </div>
      <DataGrid
        className="dc__organizations__list"
        columns={[
          {
            field: "name",
            headerName: "Organisation",
            highlight: true,
            renderCell: (params) => {
              return (
                <Link
                  to="/operators/$operator_id/organizations/$id"
                  params={{ operator_id: operatorId, id: params.row.id }}
                >
                  {params.row.name}
                </Link>
              );
            },
          },
          {
            field: "type",
            headerName: t("organizations.type"),
            renderCell: (params) => {
              const typeLabel =
                params.row.type === "commune"
                  ? t("organizations.filter.types.commune")
                  : params.row.type === "epci"
                    ? t("organizations.filter.types.epci")
                    : params.row.type === "departement"
                      ? t("organizations.filter.types.departement")
                      : params.row.type === "region"
                        ? t("organizations.filter.types.region")
                        : t("organizations.filter.types.other");
              return <>{typeLabel}</>;
            },
          },
          {
            field: "epci_libelle",
            headerName: "Territoire",
            renderCell: (params) => {
              return (
                <>
                  {params.row.type === "commune" ? (<>
                  {params.row.departement_code_insee}·{params.row.epci_libelle}
                  </>
                  ) : (params.row.type === "region" ? "" : (
                    <>
                    {params.row.departement_code_insee}
                    </>
                  ))}
                </>
              );
            },
          },
          {
            field: "services",
            headerName: "Services",
            size: 50,
            enableSorting: false,
            renderCell: (params) => {
              return (
                <div className="dc__organizations__list__item__services">
                  <Tooltip
                    content={
                      <Link
                        to="/operators/$operator_id/organizations/$id"
                        params={{ operator_id: operatorId, id: params.row.id }}
                      >
                        {params.row.service_subscriptions
                          .filter((s) => s.is_active)
                          .map((serviceSubscription) => {
                            const s = serviceSubscription.service;
                            return s.instance_name
                              ? `${s.name} (${s.instance_name})`
                              : s.name;
                          })
                          .join(", ")}
                      </Link>
                    }
                  >
                    <Link
                      to="/operators/$operator_id/organizations/$id"
                      params={{ operator_id: operatorId, id: params.row.id }}
                    >
                      <Badge
                        type={
                          params.row.service_subscriptions.filter((s) => s.is_active).length > 0
                            ? "info"
                            : "neutral"
                        }
                      >
                        {params.row.service_subscriptions.filter((s) => s.is_active).length}
                      </Badge>
                    </Link>
                  </Tooltip>
                </div>
              );
            },
          },
          {
            field: "rpnpt",
            headerName: "RPNT",
            size: 100,
            enableSorting: false,
            renderCell: (params) =>
              params.row.type !== "other" ? (
                <RpntBadge rpnt={params.row.rpnt} siret={params.row.siret} />
              ) : null,
          },
        ]}
        rows={organizations?.results || []}
        emptyPlaceholderLabel={t("organizations.empty")}
        pagination={pagination}
        isLoading={isLoading}
        sortModel={sortModel}
        onSortModelChange={(model) => {
          setSortModel(model);
          // The page of another ordering would show arbitrary rows.
          if (pagination.page !== 1) {
            pagination.setPage(1);
          }
        }}
      />
    </Container>
  );
};

export const Route = createFileRoute("/operators/$operator_id/")({
  component: OrganizationsPage,
});
