import { getOrigin, isJson } from "./utils";
import { APIError } from "./APIError";

/**
 * Retrieves the CSRF token from the document's cookies.
 *
 * @returns {string|null} The CSRF token if found in the cookies, or null if not present.
 */
function getCSRFToken() {
  return document.cookie
    .split(";")
    .filter((cookie) => cookie.trim().startsWith("csrftoken="))
    .map((cookie) => cookie.split("=")[1])
    .pop();
}

export const SESSION_STORAGE_REDIRECT_AFTER_LOGIN_URL =
  "redirect_after_login_url";

const redirect = (url: string, saveRedirectAfterLoginUrl = true) => {
  if (saveRedirectAfterLoginUrl) {
    sessionStorage.setItem(
      SESSION_STORAGE_REDIRECT_AFTER_LOGIN_URL,
      window.location.href
    );
  }
  window.location.href = url;
};

// The error type of the generated hooks. Orval passes the error body type of
// the operation, which the API does not describe.
// https://github.com/orval-labs/orval/issues/258
// eslint-disable-next-line @typescript-eslint/no-unused-vars
export type ErrorType<_E> = APIError;

export interface fetchAPIOptions {
  redirectOn40x?: boolean;
}

/**
 * The fetch of the generated API client: `pathname` is the absolute path of
 * the route, `/api/v1.0/...`. Resolves to `{status, data, headers}`, the shape
 * the generated response types describe.
 */
export const fetchAPI = async <T>(
  pathname: string,
  { redirectOn40x = true, ...init }: RequestInit & fetchAPIOptions = {}
): Promise<T> => {
  const csrfToken = getCSRFToken();
  const response = await fetch(`${getOrigin()}${pathname}`, {
    ...init,
    credentials: "include",
    headers: {
      ...init.headers,
      "Content-Type": "application/json",
      ...(csrfToken && { "X-CSRFToken": csrfToken }),
    },
  });

  if (response.status === 401 && redirectOn40x) {
    redirect("/?reason=unauthorized");
    // So that the app can handle the error and not show a toast by verifying the error code.
    throw new APIError(response.status);
  }

  // Only a page the user cannot see redirects. A refused action throws, and
  // its error shows where the action was made.
  const isRead = (init.method ?? "GET").toUpperCase() === "GET";
  if (response.status === 403 && redirectOn40x && isRead) {
    // We don't want to save the attempted url when having a 403 error because
    // it would be a redirect loop and it means we know that the user is not
    // allowed to access the page.
    redirect("/?reason=forbidden", false);
    // So that the app can handle the error and not show a toast by verifying the error code.
    throw new APIError(response.status);
  }

  if (response.ok) {
    const data: unknown = response.status === 204 ? null : await response.json();
    return { status: response.status, data, headers: response.headers } as T;
  }

  const data = await response.text();
  if (isJson(data)) {
    throw new APIError(response.status, JSON.parse(data));
  }
  throw new APIError(response.status);
};
