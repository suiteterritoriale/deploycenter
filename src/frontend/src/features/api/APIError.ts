import i18n from "@/features/i18n/initI18n";
import { AppError } from "../errors/AppError";

export class APIError extends Error {
  // The parsed JSON body of the response, when it had one.
  data?: unknown;
  code: number;

  constructor(code: number, data?: unknown) {
    super();
    this.data = data;
    this.code = code;
  }
}

// One field of a DRF error body: a message, or a list of messages.
const fieldErrorToString = (value: unknown): string =>
  Array.isArray(value)
    ? value.map(fieldErrorToString).join("\n")
    : typeof value === "string"
      ? value
      : JSON.stringify(value);

export const errorToString = (error: unknown): string => {
  if (typeof error === "string") {
    return error;
  }
  if (error instanceof APIError) {
    /**
     * A JSON body holds full text errors from the API, like:
     *
     * "title": [
     *   "The title field is required."
     *  ]
     */
    if (typeof error.data === "string" && error.data) {
      return error.data;
    }
    if (error.data && typeof error.data === "object") {
      return Object.values(error.data).map(fieldErrorToString).join("\n");
    }
    // No JSON body: probably a complicated html error.
    return i18n.t("api.error.unexpected");
  }
  // We want to show the error message from the AppError only. Not message from the Error class as they
  // can be really technical and not helpful for the user. For those we show the generic error message.
  if (error instanceof AppError) {
    return error.message;
  }
  return i18n.t("api.error.unexpected");
};
