import { Link, useLocation, useParams } from "@tanstack/react-router";
import { useTranslation } from "react-i18next";
import { Icon } from "@gouvfr-lasuite/ui-components";
import { useAuth } from "@/features/auth/Auth";

type NavItem = {
  label: string;
  to:
    | "/operators/$operator_id"
    | "/operators/$operator_id/metrics"
    | "/operators/$operator_id/add-organizations"
    | "/operators/$operator_id/convention";
  icon: { type: "material"; name: string } | { type: "image"; src: string };
  isActive: (pathname: string) => boolean;
  badge?: string;
};

export const LeftPanel = () => {
  const { t } = useTranslation();
  const { pathname } = useLocation();
  const { user } = useAuth();
  const operatorId = useParams({ strict: false }).operator_id;
  const isSuperUser = user?.is_superuser ?? false;
  const base = `/operators/${operatorId}`;

  const items: NavItem[] = operatorId
    ? [
        {
          label: t("left_panel.organizations"),
          to: "/operators/$operator_id",
          icon: { type: "image", src: "/assets/icons/organization.svg" },
          isActive: (path) =>
            path === base || path.startsWith(`${base}/organizations`),
        },
        ...(isSuperUser
          ? [
              {
                label: t("left_panel.metrics"),
                to: "/operators/$operator_id/metrics" as const,
                icon: { type: "material" as const, name: "bar_chart" },
                isActive: (path: string) => path.startsWith(`${base}/metrics`),
                badge: t("left_panel.beta"),
              },
              {
                label: t("left_panel.add_organizations"),
                to: "/operators/$operator_id/add-organizations" as const,
                icon: { type: "material" as const, name: "library_add" },
                isActive: (path: string) =>
                  path.startsWith(`${base}/add-organizations`),
                badge: t("left_panel.beta"),
              },
              {
                label: t("left_panel.convention"),
                to: "/operators/$operator_id/convention" as const,
                icon: { type: "material" as const, name: "receipt_long" },
                isActive: (path: string) =>
                  path.startsWith(`${base}/convention`),
                badge: t("left_panel.beta"),
              },
            ]
          : []),
      ]
    : [];

  return (
    <nav className="dc__left-panel" aria-label={t("left_panel.aria_label")}>
      <ul className="dc__left-panel__nav">
        {items.map((item) => {
          const active = item.isActive(pathname);
          return (
            <li key={item.to}>
              <Link
                to={item.to}
                params={{ operator_id: operatorId! }}
                className={`dc__left-panel__nav__link${
                  active ? " dc__left-panel__nav__link--active" : ""
                }`}
                aria-current={active ? "page" : undefined}
              >
                <span className="dc__left-panel__nav__link__icon">
                  {item.icon.type === "image" ? (
                    <img src={item.icon.src} alt="" />
                  ) : (
                    <Icon name={item.icon.name} />
                  )}
                </span>
                <span>{item.label}</span>
                {item.badge && (
                  <span className="dc__left-panel__nav__link__badge">
                    {item.badge}
                  </span>
                )}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
};
