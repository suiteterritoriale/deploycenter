import { createFileRoute, Navigate, useNavigate } from "@tanstack/react-router";
import { useEffect } from "react";
import { useTranslation } from "react-i18next";
import {
  Footer,
  Hero,
  HomeGutter,
  MainLayout,
  ProConnectButton,
} from "@gouvfr-lasuite/ui-components";

import banner from "@/assets/home/banner.svg";
import { login, useAuth } from "@/features/auth/Auth";
import { HeaderRight } from "@/features/layouts/components/header/Header";
import { LeftPanelMobile } from "@/features/layouts/components/left-panel/LeftPanelMobile";
import {
  addToast,
  Toaster,
  ToasterItem,
} from "@/features/ui/components/toaster/Toaster";
import { useThemeCustomization } from "@/hooks/useThemeCustomization";

// Set by fetchAPI when the API answers 401 or 403.
type HomeSearch = { reason?: "forbidden" | "unauthorized" };

const HomePage = () => {
  const { user } = useAuth();
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { reason } = Route.useSearch();
  const footerCustomization = useThemeCustomization("footer");

  useEffect(() => {
    if (reason) {
      addToast(
        <ToasterItem type="error">
          <span>{t(`home.access_denied.${reason}`)}</span>
        </ToasterItem>
      );
      void navigate({ to: "/", search: {}, replace: true });
    }
  }, [reason]);

  // Replace, so that the back button does not land here and bounce forward.
  if (user) {
    return <Navigate to="/operators" replace />;
  }

  return (
    <div className="drive__home">
      <MainLayout
        enableResize
        hideLeftPanelOnDesktop={true}
        leftPanelContent={<LeftPanelMobile />}
        icon={
          <div className="drive__header__left">
            <img src="/assets/logo-gouv.svg" alt="" />
            <div className="drive__header__logo" />
          </div>
        }
        rightHeaderContent={<HeaderRight />}
      >
        <HomeGutter>
          <Hero
            logo={<div className="drive__logo-icon" />}
            banner={banner}
            title={t("home.title")}
            subtitle={t("home.subtitle")}
            mainButton={
              <div className="c__hero__buttons">
                <div>
                  <ProConnectButton onClick={() => login()} />
                </div>
              </div>
            }
          />
        </HomeGutter>
        <Footer {...footerCustomization} />
        <Toaster />
      </MainLayout>
    </div>
  );
};

export const Route = createFileRoute("/")({
  validateSearch: (search: Record<string, unknown>): HomeSearch => ({
    reason:
      search.reason === "forbidden" || search.reason === "unauthorized"
        ? search.reason
        : undefined,
  }),
  component: HomePage,
});
