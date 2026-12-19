import "@/styles/globals.scss";
import "@/features/i18n/initI18n";

import { createRoot } from "react-dom/client";
import {
  createRouter,
  parseSearchWith,
  RouterProvider,
  stringifySearchWith,
} from "@tanstack/react-router";

import { routeTree } from "./routes.gen";

// The default encoding JSON-wraps every search value (`?page=2` becomes
// `?page=%222%22`). Identity parsers keep the plain values the deep links and
// the backend use. Each route types its own params in validateSearch.
const router = createRouter({
  routeTree,
  parseSearch: parseSearchWith((value) => value),
  stringifySearch: stringifySearchWith((value) =>
    value == null ? "" : String(value)
  ),
});

declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}

const container = document.getElementById("root");
if (!container) throw new Error("#root element not found in index.html");

createRoot(container).render(<RouterProvider router={router} />);
