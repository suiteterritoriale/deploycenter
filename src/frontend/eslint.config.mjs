import { defineConfig, globalIgnores } from "eslint/config";
import reactHooks from "eslint-plugin-react-hooks";
import tseslint from "typescript-eslint";

const eslintConfig = defineConfig([
  globalIgnores([
    "node_modules/**",
    "dist/**",
    "src/routes.gen.ts",
    "src/features/api/gen/**",
  ]),
  ...tseslint.configs.recommendedTypeChecked,
  {
    languageOptions: {
      parserOptions: {
        projectService: true,
        tsconfigRootDir: import.meta.dirname,
      },
    },
  },
  reactHooks.configs.flat.recommended,
  {
    rules: {
      "@typescript-eslint/no-deprecated": "error",
      "react-hooks/exhaustive-deps": "off",
      // Flags 11 existing effects across 8 components (auth, the service and
      // account modals, the query hooks, the metrics page). Rewriting them is
      // a React change of its own, deferred for now.
      "react-hooks/set-state-in-effect": "off",
    },
  },
  {
    // Not part of the TypeScript project.
    files: ["eslint.config.mjs"],
    extends: [tseslint.configs.disableTypeChecked],
  },
]);

export default eslintConfig;
