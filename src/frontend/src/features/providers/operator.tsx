import { createContext, PropsWithChildren, useContext } from "react";
import { useParams } from "@tanstack/react-router";

import { Operator, useOperatorsRetrieve } from "@/features/api/gen";

type OperatorContextValue = {
  operatorId: string;
  operator: Operator | null;
  isOperatorLoading: boolean;
};

const OperatorContext = createContext<OperatorContextValue | null>(null);

/**
 * The operator of the current route, empty on routes outside
 * /operators/$operator_id.
 */
export const OperatorProvider = ({ children }: PropsWithChildren) => {
  const operatorId = useParams({ strict: false }).operator_id ?? "";
  const operatorQuery = useOperatorsRetrieve(operatorId, {
    query: { enabled: !!operatorId },
  });
  return (
    <OperatorContext.Provider
      value={{
        operatorId,
        operator: operatorQuery.data?.data ?? null,
        isOperatorLoading: operatorQuery.isLoading,
      }}
    >
      {children}
    </OperatorContext.Provider>
  );
};

export const useOperatorContext = () => {
  const context = useContext(OperatorContext);
  if (!context) {
    throw new Error("useOperatorContext must be used within an OperatorProvider");
  }
  return context;
};
