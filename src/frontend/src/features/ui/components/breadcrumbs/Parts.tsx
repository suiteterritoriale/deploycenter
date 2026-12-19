import { Spinner } from "@gouvfr-lasuite/ui-components";
import { useTranslation } from "react-i18next";
import { useNavigate } from "@tanstack/react-router";
import { Operator } from "@/features/api/gen";

export const useBreadcrumbOperator = (
  operatorId: string,
  operator?: Operator | null,
  isOperatorLoading?: boolean
) => {
  const { t } = useTranslation();
  const navigate = useNavigate();
  return {
    content: (
      <button
        className="c__breadcrumbs__button"
        data-testid="breadcrumb-button"
        onClick={() =>
          void navigate({
            to: "/operators/$operator_id",
            params: { operator_id: operatorId },
          })
        }
      >
        <img src="/assets/icons/organization.svg" alt="Logo" />
        {t("organizations.title")}
        {isOperatorLoading && <Spinner />}
      </button>
    ),
  };
};
