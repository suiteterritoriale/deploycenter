import { Link } from "@tanstack/react-router";
import { useTranslation } from "react-i18next";

import { Organization, OrganizationService } from "@/features/api/gen";
import { useOperatorContext } from "@/features/providers/operator";
import { useServiceAdminCount } from "@/hooks/useQueries";

const PREFIX = "organizations.services.admins";

export const ServiceAdminsFooter = (props: {
  organization: Organization;
  service: OrganizationService;
  hideServiceCount?: boolean;
}) => {
  const { t } = useTranslation();
  const { operatorId } = useOperatorContext();
  const {
    serviceCount: serviceAdminCount,
    globalCount: globalAdminCount,
  } = useServiceAdminCount(
    operatorId,
    props.organization.id,
    props.service.id,
    !props.hideServiceCount
  );
  const showOperatorAdminsNote = props.organization.operator_admins_have_admin_role;

  const accountsLink = (role: string) => ({
    to: "/operators/$operator_id/organizations/$id" as const,
    params: { operator_id: operatorId, id: props.organization.id },
    search: { tab: "accounts" as const, role },
  });

  return (
    <div className="dc__service__admins-summary">
      <div>
        {t(`${PREFIX}.label`)} :{" "}
        {!props.hideServiceCount && (
          <>
            <Link
              {...accountsLink(`service.${props.service.id}.admin`)}
              className="dc__service__admins-summary__link"
            >
              {t(`${PREFIX}.service_count`, { count: serviceAdminCount })}
            </Link>
            {" "}{t(`${PREFIX}.and`)}{" "}
          </>
        )}
        <Link
          {...accountsLink("org.admin")}
          className="dc__service__admins-summary__link"
        >
          {t(`${PREFIX}.global_count`, { count: globalAdminCount })}
        </Link>
      </div>
      {showOperatorAdminsNote && (
        <div className="dc__service__admins-summary__note">
          {t(`${PREFIX}.operator_admins_note`)}
        </div>
      )}
    </div>
  );
};
