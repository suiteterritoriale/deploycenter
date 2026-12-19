import { SortModel } from "@gouvfr-lasuite/ui-components";

/** A DataGrid sort model as the `ordering` query param of the API. */
export const sortModelToOrdering = (sortModel: SortModel): string => {
  return sortModel
    .map((sort) => {
      if (sort.sort === "asc") return `${sort.field}`;
      if (sort.sort === "desc") return `-${sort.field}`;
      return "";
    })
    .join(",");
};

export const getOrigin = () => {
  return import.meta.env.NEXT_PUBLIC_API_ORIGIN || window.location.origin;
};
export const baseApiUrl = (apiVersion: string = "1.0") => {
  const origin = getOrigin();
  return `${origin}/api/v${apiVersion}/`;
};

export const isJson = (str: string) => {
  try {
    JSON.parse(str);
    // eslint-disable-next-line @typescript-eslint/no-unused-vars
  } catch (e) {
    return false;
  }
  return true;
};
