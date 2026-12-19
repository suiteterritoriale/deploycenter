/**
 * A search param as a non-empty string, for a route's validateSearch.
 *
 * The router's query string decoder turns numeric-looking values and
 * "true"/"false" into numbers and booleans (`?service=2` reads back as 2)
 * before the identity parser of main.tsx sees them, so they are taken back to
 * strings here.
 */
export const optionalString = (value: unknown) => {
  if (typeof value === "number" || typeof value === "boolean") {
    return String(value);
  }
  return typeof value === "string" && value ? value : undefined;
};
