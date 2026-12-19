import {
  Checkbox,
  DataGrid,
  Input,
  Select,
  SortModel,
  Button,
  usePagination,
  useModals,
} from "@gouvfr-lasuite/ui-components";
import { Icon } from "@gouvfr-lasuite/ui-components";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { getRouteApi } from "@tanstack/react-router";
import { useQueryClient } from "@tanstack/react-query";
import {
  invalidateOrganization,
  invalidateOrganizationAccounts,
} from "@/features/api/cache";
import {
  Account,
  AccountServiceLinkRole,
  useAccountsDestroy,
  useOperatorsOrganizationsAccountsList,
  useOperatorsOrganizationsOperatorRolePartialUpdate,
  useOperatorsOrganizationsRetrieve,
} from "@/features/api/gen";
import { useOrganizationServices } from "@/hooks/useQueries";
import { sortModelToOrdering } from "@/features/api/utils";
import {
  BAL_CHANNELS,
  GLOBAL_ROLES,
  getServiceRoles,
} from "@/features/accounts/roles";
import { selectedValue } from "@/features/ui/utils/select";
import { AccountModal } from "./AccountModal";

const organizationRoute = getRouteApi(
  "/operators/$operator_id/organizations/$id"
);

interface AccountsTabProps {
  operatorId: string;
  organizationId: string;
}

export const AccountsTab = ({
  operatorId,
  organizationId,
}: AccountsTabProps) => {
  const { t } = useTranslation();
  const navigate = organizationRoute.useNavigate();
  const urlSearch = organizationRoute.useSearch();
  const modals = useModals();
  const queryClient = useQueryClient();
  const deleteAccount = useAccountsDestroy({
    mutation: {
      onSuccess: () =>
        invalidateOrganizationAccounts(queryClient, operatorId, organizationId),
    },
  });
  const updateOperatorRole = useOperatorsOrganizationsOperatorRolePartialUpdate({
    mutation: {
      onSuccess: () =>
        invalidateOrganization(queryClient, operatorId, organizationId),
    },
  });
  const organization = useOperatorsOrganizationsRetrieve(
    operatorId,
    organizationId
  ).data?.data;

  const roleFilter = urlSearch.role || "";
  const typeFilter = urlSearch.type || "";

  const setUrlFilter = (key: "role" | "type", value: string) => {
    void navigate({
      search: (previous) => ({ ...previous, [key]: value || undefined }),
    });
  };

  const setRoleFilter = (role: string) => setUrlFilter("role", role);
  const setTypeFilter = (type: string) => setUrlFilter("type", type);

  const [sortModel, setSortModel] = useState<SortModel>([]);
  const [search, setSearch] = useState("");
  const [isAddModalOpen, setIsAddModalOpen] = useState(false);
  const [editingAccount, setEditingAccount] = useState<Account | null>(null);

  const pagination = usePagination({
    defaultPage: 1,
    pageSize: 20,
  });

  const services = useOrganizationServices(operatorId, organizationId).data
    ?.data;

  const accountsQuery = useOperatorsOrganizationsAccountsList(
    operatorId,
    organizationId,
    {
      page: pagination.page,
      search: search || undefined,
      ordering: sortModelToOrdering(sortModel) || undefined,
      type: typeFilter || undefined,
      role: roleFilter || undefined,
    }
  );
  const accounts = accountsQuery.data?.data;

  const configuredServices = services?.results.filter(
    (s) => s.operator_config
  );

  const roleFilterOptions = [
    { label: t("accounts.filter.roles.all"), value: "" },
    ...GLOBAL_ROLES.map((r) => ({
      label: `${t("accounts.roles.global_title")} : ${t(r.labelKey)}`,
      value: `org.${r.value}`,
    })),
    ...(configuredServices || []).flatMap((service) =>
      getServiceRoles(service.type).map((r) => ({
        label: `${service.name} : ${t(r.labelKey)}`,
        value: `service.${service.id}.${r.value}`,
      }))
    ),
  ];

  useEffect(() => {
    if (accounts) {
      pagination.setPagesCount(
        Math.ceil(accounts.count / pagination.pageSize)
      );
    }
  }, [accounts]);

  const searchTimeout = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    return () => {
      if (searchTimeout.current) {
        clearTimeout(searchTimeout.current);
      }
    };
  }, []);

  // What a service role is restricted to: Messages domains or BAL channels,
  // nothing when it is not restricted.
  const scopeLabels = (config: AccountServiceLinkRole): string[] => {
    const { domains, channels } = config.scope;
    if (channels && channels.length < BAL_CHANNELS.length) {
      return BAL_CHANNELS.filter((c) => channels.includes(c)).map((c) =>
        t(`accounts.scope.channels.${c}`)
      );
    }
    return domains ?? [];
  };

  const confirmDelete = async (account: Account) => {
    const decision = await modals.confirmationModal({
      children: t("accounts.delete_confirmation"),
    });
    if (decision === "yes") {
      deleteAccount.mutate({ id: account.id });
    }
  };

  const onSearchChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const value = e.target.value;
    if (searchTimeout.current) {
      clearTimeout(searchTimeout.current);
    }
    searchTimeout.current = setTimeout(() => {
      setSearch(value);
      if (pagination.page !== 1) {
        pagination.setPage(1);
      }
    }, 300);
  };

  return (
    <div className="dc__accounts">
      <div className="dc__accounts__operator-admin-setting">
        <Checkbox
          label={t("accounts.operator_admins_have_admin_role")}
          checked={organization?.operator_admins_have_admin_role ?? false}
          onChange={(e) =>
            updateOperatorRole.mutate({
              operatorId,
              id: organizationId,
              data: { operator_admins_have_admin_role: e.target.checked },
            })
          }
        />
      </div>
      <div className="dc__accounts__toolbar">
        <Input
          icon={<Icon name="search" />}
          label={t("accounts.search")}
          fullWidth
          onChange={onSearchChange}
        />
        <Select
          label={t("accounts.filter.type")}
          value={typeFilter}
          onChange={(e) => {
            setTypeFilter(selectedValue(e.target.value));
            if (pagination.page !== 1) {
              pagination.setPage(1);
            }
          }}
          options={[
            { label: t("accounts.filter.types.all"), value: "" },
            { label: t("accounts.filter.types.user"), value: "user" },
            { label: t("accounts.filter.types.mailbox"), value: "mailbox" },
          ]}
        />
        <Select
          label={t("accounts.filter.role")}
          value={roleFilter}
          onChange={(e) => {
            setRoleFilter(selectedValue(e.target.value));
            if (pagination.page !== 1) {
              pagination.setPage(1);
            }
          }}
          options={roleFilterOptions}
        />
        <Button
          className="dc__accounts__toolbar__add"
          onClick={() => setIsAddModalOpen(true)}
          icon={<Icon name="add" />}
        >
          {t("accounts.add")}
        </Button>
      </div>
      <DataGrid
        className="dc__accounts__list"
        columns={[
          {
            field: "email",
            headerName: t("accounts.columns.email"),
            highlight: true,
            renderCell: (params) => (
              <span className="dc__accounts__ellipsis" title={params.row.email}>
                {params.row.email}
              </span>
            ),
          },
          {
            field: "external_id",
            headerName: t("accounts.columns.external_id"),
            renderCell: (params) => (
              <span className="dc__accounts__ellipsis" title={params.row.external_id}>
                {params.row.external_id}
              </span>
            ),
          },
          {
            field: "type",
            headerName: t("accounts.columns.type"),
            size: 120,
            renderCell: (params) => (
              <>
                {t(
                  `accounts.filter.types.${params.row.type}`,
                  params.row.type ?? ""
                )}
              </>
            ),
          },
          {
            field: "roles",
            headerName: t("accounts.columns.roles"),
            enableSorting: false,
            renderCell: (params) => {
              const account = params.row;
              const parts: string[] = [];

              account.roles?.forEach((role) => {
                const def = GLOBAL_ROLES.find((r) => r.value === role);
                const label = def ? t(def.labelKey) : role;
                parts.push(`${t("accounts.roles.global_title")} : ${label}`);
              });

              account.service_links.forEach((link) => {
                const serviceDefs = getServiceRoles(link.service.type);
                Object.entries(link.roles).forEach(([role, config]) => {
                  const def = serviceDefs.find((r) => r.value === role);
                  const label = def ? t(def.labelKey) : role;
                  const scope = scopeLabels(config);
                  parts.push(
                    scope.length > 0
                      ? `${link.service.name} : ${label} (${scope.join(", ")})`
                      : `${link.service.name} : ${label}`
                  );
                });
              });

              if (parts.length === 0) return <>-</>;
              return (
                <div
                  className="dc__accounts__roles-cell"
                  title={parts.join("\n")}
                >
                  {parts.map((part, i) => (
                    <span key={i}>{part}</span>
                  ))}
                </div>
              );
            },
          },
          {
            field: "actions",
            headerName: "",
            size: 120,
            enableSorting: false,
            renderCell: (params) => (
              <div style={{ display: "flex", gap: "0.5rem" }}>
                <Button
                  size="small"
                  variant="secondary"
                  icon={<Icon name="edit" />}
                  onClick={() => setEditingAccount(params.row)}
                />
                <Button
                  size="small"
                  variant="secondary"
                  icon={<Icon name="delete" />}
                  onClick={() => void confirmDelete(params.row)}
                />
              </div>
            ),
          },
        ]}
        rows={accounts?.results || []}
        emptyPlaceholderLabel={t("accounts.empty")}
        pagination={pagination}
        isLoading={accountsQuery.isLoading}
        sortModel={sortModel}
        onSortModelChange={(model) => {
          setSortModel(model);
          // The page of another ordering would show arbitrary rows.
          if (pagination.page !== 1) {
            pagination.setPage(1);
          }
        }}
      />
      <AccountModal
        operatorId={operatorId}
        organizationId={organizationId}
        account={editingAccount}
        isOpen={isAddModalOpen || !!editingAccount}
        onClose={() => {
          setIsAddModalOpen(false);
          setEditingAccount(null);
        }}
      />
    </div>
  );
};
