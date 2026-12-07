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
  },
});
