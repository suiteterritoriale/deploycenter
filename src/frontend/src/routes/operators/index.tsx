import { createFileRoute, Link, Navigate } from "@tanstack/react-router";
import { useTranslation } from "react-i18next";

import { Operator, useOperatorsList } from "@/features/api/gen";
import { Container } from "@/features/layouts/components/container/Container";
import { SpinnerPage } from "@/features/ui/components/spinner/SpinnerPage";

const OperatorCard = ({ operator }: { operator: Operator }) => (
  <Link
    className="dc__operator-card"
    to="/operators/$operator_id"
    params={{ operator_id: operator.id }}
  >
    <span className="dc__operator-card__name">{operator.name}</span>
    {operator.url && (
      <span className="dc__operator-card__url">{operator.url}</span>
    )}
  </Link>
);

const OperatorsPage = () => {
  const operatorsQuery = useOperatorsList(
    { page_size: 100 },
    { query: { refetchOnMount: false, refetchOnWindowFocus: false } }
  );
  const data = operatorsQuery.data?.data;
  const { t } = useTranslation();

  if (operatorsQuery.isLoading) {
    return <SpinnerPage />;
  }

  // Nothing to choose from: go straight to the only operator. Replace, so that
  // the back button does not land here and bounce forward again.
  const onlyOperator = data?.count === 1 ? data.results[0] : undefined;
  if (onlyOperator) {
    return (
      <Navigate
        to="/operators/$operator_id"
        params={{ operator_id: onlyOperator.id }}
        replace
      />
    );
  }

  return (
    <Container title={t("operators.title")} subtitle={t("operators.subtitle")}>
      {data?.count === 0 ? (
        <p>{t("operators.empty")}</p>
      ) : (
        <div className="dc__operators__list">
          {data?.results.map((operator) => (
            <OperatorCard key={operator.id} operator={operator} />
          ))}
        </div>
      )}
    </Container>
  );
};

export const Route = createFileRoute("/operators/")({
  component: OperatorsPage,
});
