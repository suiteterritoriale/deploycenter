import { TFunction } from "i18next";
import { useTranslation } from "react-i18next";
import { Button, Switch, Tooltip, useModals } from "@gouvfr-lasuite/ui-components";
import { Icon, IconSize, Spinner } from "@gouvfr-lasuite/ui-components";
import { useEffect, useState } from "react";
import { MutateOptions, useQueryClient } from "@tanstack/react-query";

import { invalidateOrganizationServices } from "@/features/api/cache";
import {
  Organization,
  OrganizationService,
  OperatorsOrganizationsServicesSubscriptionPartialUpdateMutationResult,
  OperatorsOrganizationsServicesSubscriptionPartialUpdateMutationVariables,
  PatchedServiceSubscriptionRequest,
  useOperatorsOrganizationsServicesSubscriptionChangeOperatorCreate,
  useOperatorsOrganizationsServicesSubscriptionPartialUpdate,
} from "@/features/api/gen";
import { useAuth } from "@/features/auth/Auth";
import { useOperatorContext } from "@/features/providers/operator";
import { errorToString } from "@/features/api/APIError";
import {
  addToast,
  ToasterItem,
} from "@/features/ui/components/toaster/Toaster";
import { ServiceBlockEntitlements } from "@/features/ui/components/service/entitlements/ServiceBlockEntitlements";

type SubscriptionMutationOptions = MutateOptions<
  OperatorsOrganizationsServicesSubscriptionPartialUpdateMutationResult,
  Error,
  OperatorsOrganizationsServicesSubscriptionPartialUpdateMutationVariables
>;

export type EntitlementFields = {
  fields: Record<string, { type: string }>;
};

export type EntitlementsFields = Record<string, EntitlementFields>;

/**
 * This map defines the fields for the entitlements of a service block.
 *
 * It goes:
 * {
 *  <service_type>: {
 *    entitlements: {
 *      <entitlement_type>: {
 *        fields: [
 *          {
 *            <field_name>: {
 *              type: <field_type>,
 *            },
 *          },
 *        ],
 *      },
 *    },
 *  },
 * }
 *
 */
const ENTITLEMENTS_FIELDS: Record<
  string,
  {
    entitlements: EntitlementsFields;
  }
> = {
  drive: {
    entitlements: {
      drive_storage: {
        fields: {
          max_storage: {
            type: "storage_picker",
          },
        },
      },
    },
  },
  messages: {
    entitlements: {
      messages_storage: {
        fields: {
          max_storage: {
            type: "storage_picker",
          },
        },
      },
    },
  },
};

const normalizeId = (id: string) => id.replaceAll("-", "").toLowerCase();

/**
 * Whether the subscription of the service belongs to another operator than
 * the one of the URL. The id in the URL may be written without hyphens or in
 * upper case, the API's is not.
 */
export const isManagedByOtherOperator = (
  service: OrganizationService,
  operatorId: string
) =>
  !!service.subscription?.operator_id &&
  normalizeId(service.subscription.operator_id) !== normalizeId(operatorId);

/** Why the population blocks the service, with the limits it has. */
const populationLimitMessage = (t: TFunction, service: OrganizationService) => {
  const { commune, epci } = service.config.population_limits ?? {};
  const format = (limit: number) => limit.toLocaleString("fr-FR");
  const key =
    commune != null && epci != null
      ? "population_limit_exceeded"
      : commune != null
        ? "population_limit_exceeded_commune"
        : epci != null
          ? "population_limit_exceeded_epci"
          : "cannot_activate";
  return t(`organizations.services.${key}`, {
    commune: commune != null ? format(commune) : undefined,
    epci: epci != null ? format(epci) : undefined,
  });
};

/** Changes the subscription of a service, then refreshes the services. */
export const useUpdateSubscription = () => {
  const queryClient = useQueryClient();
  return useOperatorsOrganizationsServicesSubscriptionPartialUpdate({
    mutation: {
      onSuccess: (_data, { operatorId, organizationId }) =>
        invalidateOrganizationServices(queryClient, operatorId, organizationId),
    },
  });
};

export const useServiceBlock = (
  service: OrganizationService,
  organization: Organization
) => {
  const [checked, setChecked] = useState(
    service.subscription?.is_active ?? false
  );
  const { mutate: updateOrganizationServiceSubscription } =
    useUpdateSubscription();
  const { operatorId } = useOperatorContext();

  const managedByOtherOperator = isManagedByOtherOperator(service, operatorId);

  useEffect(() => {
    setChecked(service.subscription?.is_active ?? false);
  }, [service.subscription]);

  const onChangeSubscription = (
    data: PatchedServiceSubscriptionRequest,
    options?: SubscriptionMutationOptions
  ) => {
    updateOrganizationServiceSubscription(
      {
        operatorId,
        organizationId: organization.id,
        serviceId: service.id,
        data,
      },
      options
    );
  };

  // Whether the switch may turn on; a service block that needs something
  // first (domains) overrides it and says what is missing.
  const canActivateSubscription = (): boolean => true;

  const entitlementsFields =
    ENTITLEMENTS_FIELDS[service.type]?.entitlements || {};

  return {
    service,
    organization,
    checked,
    setChecked,
    onChangeSubscription,
    canActivateSubscription,
    entitlementsFields,
    isManagedByOtherOperator: managedByOtherOperator,
    // The API refuses changes to these subscriptions with a 403.
    isReadOnly:
      managedByOtherOperator ||
      service.operator_config?.externally_managed === true,
  };
};

export type ServiceBlockProps = {
  service: OrganizationService;
  organization: Organization;
  content?: React.ReactNode;
  footer?: React.ReactNode;
  disabled?: boolean;
  showGoto?: boolean;
  entitlementsFields?: EntitlementsFields;
  confirmationText?: React.ReactNode;
  getActivationData?: () => PatchedServiceSubscriptionRequest;
  showEntitlementsBeforeSubscription?: boolean;
} & ReturnType<typeof useServiceBlock>;

export const ServiceBlock = (props: ServiceBlockProps) => {
  const { t } = useTranslation();
  const modals = useModals();
  const { user } = useAuth();
  const { operatorId, operator } = useOperatorContext();
  // The button is shown to superusers, and to admins of this operator when the
  // holder of the subscription allows all transfers. Admins of both operators may
  // also transfer through the API, but the holder's role is not known here.
  const isSuperUser = user?.is_superuser ?? false;
  const isAdminOfOperator = operator?.user_role === "admin";
  const queryClient = useQueryClient();
  const changeOperator =
    useOperatorsOrganizationsServicesSubscriptionChangeOperatorCreate({
      mutation: {
        onSuccess: (_data, { operatorId, organizationId }) =>
          invalidateOrganizationServices(
            queryClient,
            operatorId,
            organizationId
          ),
      },
    });
  // A change of the subscription is in flight (see the switch below).
  const [isChanging, setIsChanging] = useState(false);
  const isExternallyManaged =
    props.service.operator_config?.externally_managed === true;
  const isPopulationLimitExceeded =
    props.service.activation_blocked_reason === "population_limit_exceeded";
  const missingServiceNames = props.service.missing_required_services
    .map((service) =>
      service.instance_name
        ? `${service.name} (${service.instance_name})`
        : service.name
    )
    .join(", ");
  const canSwitch =
    !isExternallyManaged &&
    props.service.can_activate &&
    !props.disabled &&
    !props.isManagedByOtherOperator;

  // The API refuses a transfer to an operator that does not have the service, that
  // manages it externally, or that may not activate it for this organization.
  const canTransfer =
    (isSuperUser ||
      (isAdminOfOperator &&
        props.service.subscription_transfer_allowed === true)) &&
    props.isManagedByOtherOperator &&
    !!props.service.subscription &&
    !!props.service.operator_config &&
    !isExternallyManaged &&
    (!props.service.subscription.is_active || props.service.can_activate);

  const disabledReason = isExternallyManaged
    ? t("organizations.services.externally_managed")
    : isPopulationLimitExceeded
      ? populationLimitMessage(t, props.service)
      : missingServiceNames
        ? t("organizations.services.missing_required_services", {
            services: missingServiceNames,
          })
        : props.isManagedByOtherOperator
          ? t("organizations.services.managed_by_other_operator")
          : t("organizations.services.cannot_activate");

  // The switch only moves once the API has confirmed: activating can involve a
  // call to an external service (ProConnect) that fails.
  const change = (data: PatchedServiceSubscriptionRequest, checked: boolean) => {
    setIsChanging(true);
    props.onChangeSubscription(data, {
      onSuccess: () => props.setChecked(checked),
      onError: (error) => {
        addToast(
          <ToasterItem type="error">
            <span>{errorToString(error)}</span>
          </ToasterItem>
        );
      },
      onSettled: () => setIsChanging(false),
    });
  };

  const onSwitch = async (checked: boolean) => {
    if (checked) {
      if (!props.canActivateSubscription()) {
        return;
      }
      const decision = await modals.confirmationModal({
        children: props.confirmationText,
      });
      if (decision === "yes") {
        const activationData = props.getActivationData?.() ?? {};
        change({ ...activationData, is_active: true }, true);
      }
    } else {
      const decision = await modals.deleteConfirmationModal({
        title: t("organizations.services.disable_modal.title"),
        children: t("organizations.services.disable_modal.content", {
          service: props.service.name,
        }),
      });
      if (decision === "delete") {
        change({ is_active: false }, false);
      }
    }
  };

  const onTransfer = async () => {
    const decision = await modals.confirmationModal({
      children: t("organizations.services.change_operator_modal.content", {
        service: props.service.name,
        organization: props.organization.name,
        operator: operator?.name,
      }),
    });
    if (decision !== "yes") {
      return;
    }
    // Errors are toasted by the global mutation handler.
    changeOperator.mutate({
      operatorId,
      organizationId: props.organization.id,
      serviceId: props.service.id,
    });
  };

  return (
    <div
      className={`dc__service__block ${
        !canSwitch ? "dc__service__block--disabled" : ""
      }`}
    >
      {props.isManagedByOtherOperator && props.service.subscription && (
        <div className="dc__service__block__other-operator-banner">
          {t("organizations.services.managed_by", {
            operator: props.service.subscription.operator_name,
          })}
        </div>
      )}
      <div className="dc__service__block__header">
        <div className="dc__service__block__header__title">
          {props.service.logo && (
            <div className="dc__service__block__header__logo">
              <a
                href={props.service.url}
                target="_blank"
                rel="noopener noreferrer"
              >
                <img src={props.service.logo} alt={props.service.name} />
              </a>
            </div>
          )}
          <div className="dc__service__block__header__name-wrapper">
            <div className="dc__service__block__header__name">
              {props.service.name}
            </div>
            {props.service.instance_name && (
              <div className="dc__service__block__header__instance_name">
                <a
                  href={props.service.url}
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  {props.service.instance_name}
                </a>
              </div>
            )}
          </div>
        </div>
        {canSwitch ? (
          <div className="dc__service__block__header__switch">
            {isChanging && <Spinner size="sm" />}
            <Switch
              checked={props.checked}
              disabled={isChanging}
              onChange={(e) => void onSwitch(e.target.checked)}
            />
          </div>
        ) : (
          <Tooltip content={disabledReason}>
            <div
              className="dc__service__block__switch-wrapper"
              role="button"
              tabIndex={0}
              aria-label={disabledReason}
            >
              <Switch checked={props.checked} disabled={true} />
            </div>
          </Tooltip>
        )}
      </div>
      <div className="dc__service__block__body">
        {!!props.service.description &&
          !props.content &&
          Object.keys(props.entitlementsFields).length === 0 && (
            <div className="dc__service__block__description">
              {props.service.description}
            </div>
          )}
        <div className="dc__service__block__body__content">
          {props.content}
          {Object.keys(props.entitlementsFields).length > 0 && (
            <ServiceBlockEntitlements {...props} />
          )}
          {props.showGoto && props.service.url && (
            <div className="dc__service__block__goto">
              <a target="_blank" href={props.service.url}>
                {t("organizations.services.goto")}
              </a>
              <Button
                variant="secondary"
                color="neutral"
                size="nano"
                href={props.service.url}
                target="_blank"
                icon={<Icon name="open_in_new" size={IconSize.X_SMALL} />}
              ></Button>
            </div>
          )}
        </div>
        {props.footer && (
          <div className="dc__service__block__footer">{props.footer}</div>
        )}
      </div>
      {canTransfer && (
        <div className="dc__service__block__transfer">
          <Button
            variant="secondary"
            color="neutral"
            size="nano"
            disabled={changeOperator.isPending}
            onClick={() => void onTransfer()}
          >
            {t("organizations.services.change_operator", {
              operator: operator?.name,
            })}
          </Button>
        </div>
      )}
    </div>
  );
};
