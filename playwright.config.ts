import { defineConfig, devices } from "@playwright/test";

/**
 * Visual baseline for the design system.
 *
 * The web build ships a replay workbench (`/`) that renders every surface from a
 * static sample, so screenshots need no backend, no sidecar and no credentials.
 * Chromium is taken from RF_CHROMIUM_PATH when set (useful on machines whose
 * bundled browser cache is shared); otherwise Playwright's own download is used.
 */
const PORT = Number(process.env.RF_VISUAL_PORT ?? 4318);
const chromiumPath = process.env.RF_CHROMIUM_PATH;

export default defineConfig({
  testDir: "./tests/visual",
  timeout: 60_000,
  expect: { timeout: 10_000, toHaveScreenshot: { maxDiffPixelRatio: 0.02, animations: "disabled" } },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  snapshotPathTemplate: "{testDir}/__screenshots__/{platform}/{arg}{ext}",
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    viewport: { width: 1440, height: 900 },
    deviceScaleFactor: 1,
    colorScheme: "dark",
    launchOptions: chromiumPath ? { executablePath: chromiumPath } : {},
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    command: `node tools/visual-server.mjs --port ${PORT} --root apps/web/dist`,
    url: `http://127.0.0.1:${PORT}`,
    reuseExistingServer: true,
    timeout: 30_000,
  },
});
