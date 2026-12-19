import { QueryClient, QueryKey } from "@tanstack/react-query";

import {
  getOperatorsOrganizationsAccountsListUrl,
  getOperatorsOrganizationsListUrl,
  getOperatorsOrganizationsRetrieveUrl,
  getOperatorsOrganizationsServicesListUrl,
} from "@/features/api/gen";

// Generated query keys start with the request URL, so the queries of a route
// and of the routes nested under it all share its URL as a prefix.
const queryUrl = ({ queryKey }: { queryKey: QueryKey }) =>
  typeof queryKey[0] === "string" ? queryKey[0] : "";

const invalidateUrlPrefix = (queryClient: QueryClient, prefix: string) =>
  queryClient.invalidateQueries({
    predicate: (query) => queryUrl(query).startsWith(prefix),
  });

/** The organizations of an operator, and everything nested under them. */
export const invalidateOrganizations = (
  queryClient: QueryClient,
  operatorId: string
) =>
  invalidateUrlPrefix(queryClient, getOperatorsOrganizationsListUrl(operatorId));

/** An organization, its services, its accounts and its domain checks. */
export const invalidateOrganization = (
  queryClient: QueryClient,
  operatorId: string,
  organizationId: string
) =>
  invalidateUrlPrefix(
    queryClient,
    getOperatorsOrganizationsRetrieveUrl(operatorId, organizationId)
  );

export const invalidateOrganizationServices = (
  queryClient: QueryClient,
  operatorId: string,
  organizationId: string
) =>
  invalidateUrlPrefix(
    queryClient,
    getOperatorsOrganizationsServicesListUrl(operatorId, organizationId)
  );

/** The accounts of an organization, the admin counts among them. */
export const invalidateOrganizationAccounts = (
  queryClient: QueryClient,
  operatorId: string,
  organizationId: string
) =>
  invalidateUrlPrefix(
    queryClient,
    getOperatorsOrganizationsAccountsListUrl(operatorId, organizationId)
  );
