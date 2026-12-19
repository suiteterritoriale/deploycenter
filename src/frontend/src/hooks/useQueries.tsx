import { useEffect, useState } from "react";
import { useQueries, useQuery } from "@tanstack/react-query";

import {
  DomainCheckEntry,
  domainsCheck,
  getDomainsCheckUrl,
  getOperatorsOrganizationsAccountsListQueryOptions,
  useOperatorsOrganizationsServicesList,
  WebsiteModeEnum,
} from "@/features/api/gen";

// The list is paginated, and the UI shows every service at once.
const ORGANIZATION_SERVICES_PAGE_SIZE = 100;

/**
 * The services of an organization, as seen by an operator. Every caller goes
 * through here, so that they share one query and one cache entry.
 */
export const useOrganizationServices = (
  operatorId: string,
  organizationId: string,
) =>
  useOperatorsOrganizationsServicesList(operatorId, organizationId, {
    page_size: ORGANIZATION_SERVICES_PAGE_SIZE,
  });

/**
 * The number of global admins of an organization, and of admins of one of its
 * services. The accounts queries they come from are refreshed with the others
 * of the organization.
 */
export const useServiceAdminCount = (
  operatorId: string,
  organizationId: string,
  serviceId: number,
  includeServiceCount: boolean = true,
) => {
  const enabled = !!operatorId && !!organizationId && !!serviceId;
  const [globalAdmins, serviceAdmins] = useQueries({
    queries: [
      getOperatorsOrganizationsAccountsListQueryOptions(
        operatorId,
        organizationId,
        { role: "org.admin" },
        { query: { enabled } },
      ),
      // Only fetched when it will be displayed.
      getOperatorsOrganizationsAccountsListQueryOptions(
        operatorId,
        organizationId,
        { role: `service.${serviceId}.admin` },
        { query: { enabled: enabled && includeServiceCount } },
      ),
    ],
  });

  return {
    // The count of the list, not the length of its first page.
    globalCount: globalAdmins.data?.data.count ?? 0,
    serviceCount: serviceAdmins.data?.data.count ?? 0,
  };
};

/**
 * DNS delegation and RPNT 1.2 checks for a list of domains.
 *
 * Each domain is checked once and its verdict kept, so adding one only resolves
 * that one — a check walks the DNS from the root and caches no answer, so
 * re-checking a list of ten to add an eleventh would cost eleven walks and could
 * run into the batch deadline. Answers are held for as long as the modal is open;
 * closing and reopening it checks everything again, which is how a user re-checks
 * a delegation they just fixed.
 *
 * A domain the backend drops from the results (not well-formed) still counts as
 * answered, or it would be asked for again on every render.
 *
 * A failed batch is reported through `checksFailed` rather than retried: the query
 * key is the list of unanswered domains, so it does not change while the batch is
 * unanswered and an automatic retry would just loop. `retryChecks` is the way back,
 * driven by the user.
 */
export const useDomainsChecks = (
  operatorId: string,
  organizationId: string,
  domains: string[],
  enabled = true,
) => {
  // domain -> its verdict, or null when the backend answered without one.
  const [answers, setAnswers] = useState<
    Record<string, DomainCheckEntry | null>
  >({});
  // The parts of the response that describe the service, not a domain.
  const [rules, setRules] = useState<{
    expectedNameservers: string[];
    modesWithTarget: WebsiteModeEnum[];
  } | null>(null);

  const missing = domains.filter((domain) => !(domain in answers)).sort();
  const { data, isFetching, isError, refetch } = useQuery({
    // A POST that reads, keyed under the organization's URL like the queries
    // of its routes.
    queryKey: [getDomainsCheckUrl(operatorId, organizationId), missing.join(",")],
    queryFn: ({ signal }) =>
      domainsCheck(operatorId, organizationId, { domains: missing }, { signal }),
    // The empty list is worth one call: it carries no lookup, but it carries the
    // nameservers and the mode rules the modal needs before any domain exists.
    enabled:
      enabled &&
      !!operatorId &&
      !!organizationId &&
      (missing.length > 0 || rules === null),
    staleTime: 5 * 60 * 1000,
    retry: false,
  });

  const requested = missing.join(",");
  useEffect(() => {
    if (!data) {
      return;
    }
    setRules({
      expectedNameservers: data.data.expected_nameservers,
      modesWithTarget: data.data.modes_with_target,
    });
    setAnswers((previous) => {
      const next = { ...previous };
      for (const domain of requested ? requested.split(",") : []) {
        next[domain] = null;
      }
      for (const result of data.data.results) {
        next[result.domain] = result;
      }
      return next;
    });
    // `requested` is the query key: it changes with `data`, and reading it here
    // keeps the merge tied to the batch that produced it.
  }, [data, requested]);

  return {
    checkOf: (domain: string) => answers[domain] ?? undefined,
    expectedNameservers: rules?.expectedNameservers ?? [],
    modesWithTarget: rules?.modesWithTarget ?? [],
    // Only a domain of the batch in flight is still waiting for its verdict.
    isCheckPending: (domain: string) => isFetching && !(domain in answers),
    // The last batch failed and its domains have no verdict; without this the
    // modal would show them blank with no way to ask again.
    checksFailed: isError && !isFetching,
    retryChecks: () => void refetch(),
  };
};
