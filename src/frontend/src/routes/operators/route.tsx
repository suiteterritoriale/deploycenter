import { createFileRoute, Outlet } from "@tanstack/react-router";

import { ExplorerLayout } from "@/features/layouts/components/ExplorerLayout";

const OperatorsLayout = () => (
  <ExplorerLayout>
    <Outlet />
  </ExplorerLayout>
);

export const Route = createFileRoute("/operators")({
  component: OperatorsLayout,
});
