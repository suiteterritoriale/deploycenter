import { AccountServiceLinkRoles, BalChannelEnum } from "@/features/api/gen";

/**
 * Centralized role definitions for accounts.
 * Roles are defined per service type, similar to how service cards work.
 */

export type RoleDefinition = {
  value: string;
  labelKey: string; // i18n key
};

/**
 * Global roles that apply at the organization level
 */
export const GLOBAL_ROLES: RoleDefinition[] = [
  { value: "admin", labelKey: "accounts.roles.admin" },
];

/**
 * Service-specific roles, keyed by service type. A type not listed has none.
 */
export const SERVICE_ROLES: Partial<Record<string, RoleDefinition[]>> = {
  rdvsp: [{ value: "admin", labelKey: "accounts.roles.admin" }],
  adc: [{ value: "admin", labelKey: "accounts.roles.admin" }],
  esd: [{ value: "admin", labelKey: "accounts.roles.admin" }],
  messages: [{ value: "admin", labelKey: "accounts.roles.admin" }],
  bal: [{ value: "admin", labelKey: "accounts.roles.admin" }],
};

/**
 * Get roles for a specific service type
 */
export const getServiceRoles = (serviceType: string): RoleDefinition[] =>
  SERVICE_ROLES[serviceType] ?? [];

/** The address channels a BAL commune exposes for administration. */
export const BAL_CHANNELS = Object.values(BalChannelEnum);

/**
 * The BAL channels the admin role grants: all of them when its scope has no
 * "channels" list, none without the role.
 */
export const getBalChannels = (
  roles: AccountServiceLinkRoles
): BalChannelEnum[] => {
  const admin = roles["admin"];
  if (!admin) return [];
  const channels = admin.scope.channels;
  if (!channels) return BAL_CHANNELS;
  return BAL_CHANNELS.filter((c) => channels.includes(c));
};

