import {
  MutationCache,
  Query,
  QueryCache,
  QueryClient,
} from "@tanstack/react-query";
import { APIError, errorToString } from "@/features/api/APIError";
import {
  addToast,
  ToasterItem,
} from "@/features/ui/components/toaster/Toaster";

const onError = (
  error: Error,
  query: unknown,
  redirectedCodes: number[]
) => {
  if ((query as Query).meta?.noGlobalError) {
    return;
  }

  // fetchAPI redirects on these: a toast before the redirect would feel buggy.
  if (error instanceof APIError && redirectedCodes.includes(error.code)) {
    return;
  }

  addToast(
    <ToasterItem type="error">
      <span>{errorToString(error)}</span>
    </ToasterItem>
  );
};

export const queryClient = new QueryClient({
  mutationCache: new MutationCache({
    // A refused mutation does not redirect, see fetchAPI.
    onError: (error, variables, context, mutation) => {
      onError(error, mutation, [401]);
    },
  }),
  queryCache: new QueryCache({
    onError: (error, query) => onError(error, query, [401, 403]),
  }),
  defaultOptions: {
    queries: {
      retry: false,
    },
  },
});
