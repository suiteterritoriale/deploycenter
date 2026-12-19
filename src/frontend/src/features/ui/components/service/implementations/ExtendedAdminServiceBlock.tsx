import {
  AutoAdminEnum,
  Organization,
  OrganizationService,
  PatchedServiceSubscriptionRequest,
  SubscriptionMetadataRequest,
} from "@/features/api/gen";
import {
  ServiceBlock,
  useServiceBlock,
} from "@/features/ui/components/service/ServiceBlock";
import { selectedChoice } from "@/features/ui/utils/select";
import { ServiceAttribute } from "../ServiceAttribute";
import { ServiceAdminsFooter } from "../ServiceAdminsFooter";
import { ChoiceModal } from "../ChoiceModal";
import { Trans, useTranslation } from "react-i18next";
import { useModal } from "@gouvfr-lasuite/ui-components";
import { MutateOptions } from "@tanstack/react-query";

export const ADMIN_MODE_ALL = AutoAdminEnum.all;
const ADMIN_MODES = Object.values(AutoAdminEnum);
// core.entitlements.resolvers.extended_admin_entitlement_resolver.
const DEFAULT_POPULATION_THRESHOLD = 3500;

const PREFIX = "organizations.services.extended_admin";

// Below it, every account of the organization is an admin by default.
const populationThreshold = (service: OrganizationService) =>
  service.config.auto_admin_population_threshold ??
  DEFAULT_POPULATION_THRESHOLD;

const computeDefaultMode = (
  organization: Organization,
  service: OrganizationService
): AutoAdminEnum => {
  if (
    organization.population != null &&
    organization.population < populationThreshold(service)
  ) {
    return AutoAdminEnum.all;
  }
  return AutoAdminEnum.manual;
};

// The auto_admin mode of the subscription, or the population-based default.
export const getAutoAdminMode = (
  organization: Organization,
  service: OrganizationService
) => {
  const persistedMode = service.subscription?.metadata?.auto_admin;
  return {
    mode: persistedMode ?? computeDefaultMode(organization, service),
    isDefault: !persistedMode,
  };
};

// Saves subscription metadata without activating a not-yet-active subscription.
export const saveSubscriptionMetadata = (
  service: OrganizationService,
  onChangeSubscription: ReturnType<
    typeof useServiceBlock
  >["onChangeSubscription"],
  metadata: SubscriptionMetadataRequest,
  options?: MutateOptions<unknown, unknown, unknown, unknown>
) => {
  const isActive = service.subscription?.is_active ?? false;
  const data: PatchedServiceSubscriptionRequest = {
    metadata,
    ...(!isActive && { is_active: false }),
  };
  onChangeSubscription(data, options);
};

export const AutoAdminAttribute = (props: {
  service: OrganizationService;
  organization: Organization;
  blockProps: ReturnType<typeof useServiceBlock>;
}) => {
  const { t } = useTranslation();
  const modal = useModal();
  const { mode, isDefault } = getAutoAdminMode(
    props.organization,
    props.service
  );

  const shortLabel = t(`${PREFIX}.choices.${mode}.short`);
  const displayValue = isDefault
    ? t(`${PREFIX}.default_short`, { value: shortLabel })
    : shortLabel;

  return (
    <>
      {modal.isOpen && (
        <ChoiceModal
          {...modal}
          title={t(`${PREFIX}.modal.title`)}
          description={
            <Trans
              i18nKey={`${PREFIX}.modal.description`}
              values={{ service_name: props.service.name }}
              components={{ bold: <strong /> }}
            />
          }
          name="admin-mode"
          value={mode}
          choices={ADMIN_MODES.map((choice) => ({
            value: choice,
            label: t(`${PREFIX}.choices.${choice}.label`),
            description: t(`${PREFIX}.choices.${choice}.description`, {
              population: populationThreshold(props.service),
            }),
          }))}
          onSave={(newMode, options) =>
            saveSubscriptionMetadata(
              props.service,
              props.blockProps.onChangeSubscription,
              { auto_admin: selectedChoice(newMode, ADMIN_MODES) },
              options
            )
          }
        />
      )}
      <ServiceAttribute
        name={t(`${PREFIX}.label`)}
        value={displayValue}
        onClick={() => modal.open()}
        interactive={!props.blockProps.isReadOnly}
      />
    </>
  );
};

export const ExtendedAdminServiceBlock = (props: {
  service: OrganizationService;
  organization: Organization;
}) => {
  const blockProps = useServiceBlock(props.service, props.organization);
  const { mode } = getAutoAdminMode(props.organization, props.service);

  return (
    <ServiceBlock
      {...blockProps}
      content={
        <div className="dc__service__attribute__container">
          <AutoAdminAttribute
            service={props.service}
            organization={props.organization}
            blockProps={blockProps}
          />
        </div>
      }
      footer={
        <ServiceAdminsFooter
          organization={props.organization}
          service={props.service}
          hideServiceCount={mode === ADMIN_MODE_ALL}
        />
      }
    />
  );
};
