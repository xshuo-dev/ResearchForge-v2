import { defineConfig } from "vitest/config";
import path from "node:path";

const repo = path.resolve(__dirname);
const ui = path.join(repo, "packages", "workbench-ui", "src");

export default defineConfig({
  resolve: {
    alias: {
      "@rf/contracts": path.join(repo, "packages", "contracts", "ts", "index.ts"),
      // Longest prefix first: `@rf/workbench-ui/src/lib/*` must win over the
      // bare package alias, or rollup rewrites it to index.ts/src/lib/...
      "@rf/workbench-ui/src": ui,
      "@rf/workbench-ui": path.join(ui, "index.ts"),
    },
  },
  test: {
    include: ["tests/unit/**/*.test.ts"],
    environment: "node",
    // Coverage is scoped to the pure-logic layer these tests actually own, not to
    // React components that Playwright renders. The floor is checked in CI.
    coverage: {
      provider: "v8",
      include: [
        "packages/workbench-ui/src/lib/**/*.ts",
        "packages/contracts/ts/**/*.ts",
      ],
      reporter: ["text-summary"],
      // Measured baseline on the pure-logic layer: 81.9% lines, 88.6% branches,
      // 62.5% functions. The floor sits just under it so a refactor that deletes
      // tests fails, while ordinary churn does not.
      thresholds: { lines: 80, branches: 86, functions: 60 },
    },
  },
});
