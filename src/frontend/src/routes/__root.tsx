import { createRootRoute, Link, Outlet } from "@tanstack/react-router";
import { QueryClientProvider } from "@tanstack/react-query";
import { CunninghamProvider } from "@gouvfr-lasuite/ui-components";
import { useEffect } from "react";
import { useTranslation } from "react-i18next";

import { queryClient } from "@/features/api/queryClient";
import { Auth } from "@/features/auth/Auth";
import { capitalizeRegion } from "@/features/i18n/utils";

const RootShell = () => {
  const { t, i18n } = useTranslation();

  useEffect(() => {
    document.title = t("app_title");
  }, [t]);

  return (
    <QueryClientProvider client={queryClient}>
      <CunninghamProvider
        currentLocale={capitalizeRegion(i18n.language)}
        theme={"default"}
      >
        <Auth>
          <Outlet />
        </Auth>
      </CunninghamProvider>
    </QueryClientProvider>
  );
};

const NotFound = () => {
  const { t } = useTranslation();
  return (
    <div className="dc__not-found">
      <p>{t("not_found")}</p>
      <Link to="/">{t("app_title")}</Link>
    </div>
  );
};

export const Route = createRootRoute({
  component: RootShell,
  notFoundComponent: NotFound,
});
