import { expect, test, type Page } from "@playwright/test";

import { NAV_GROUPS } from "../../packages/workbench-ui/src/lib/nav";

/**
 * Design-system visual baseline.
 *
 * Two layers:
 *   1. a route smoke matrix over every sidebar surface, so a page that throws or
 *      renders the fatal shell is caught immediately;
 *   2. pixel snapshots for the six core surfaces in both themes.
 *
 * The replay workbench is used on purpose: it renders real components from a
 * checked-in sample, so nothing here depends on a live runtime or network.
 */

const THEME_KEY = "rf-workbench-theme.v2";
const ROUTES = NAV_GROUPS.flatMap((group) => group.items.map((item) => item.path));

const SNAPSHOT_ROUTES = [
  "/dashboard",
  "/projects",
  "/literature",
  "/evidence",
  "/thesis",
  "/writing",
] as const;

const THEMES = ["dark", "light"] as const;

async function openRoute(page: Page, route: string, theme: (typeof THEMES)[number]) {
  await page.addInitScript(
    ([key, value]) => {
      try {
        window.localStorage.setItem(key, value);
      } catch {
        /* storage blocked: the app still applies its default theme */
      }
    },
    [THEME_KEY, theme] as const,
  );
  await page.goto(`/#${route}`);
  await expect(page.locator(".rf-app-shell")).toBeVisible();
  // Let fonts, the shell transition and any initial async state settle.
  await page.waitForTimeout(400);
}

async function expectNoFatal(page: Page) {
  const body = await page.locator("body").innerText();
  expect(body).not.toContain("启动失败");
  expect(body).not.toContain("Cannot read properties");
}

test.describe("route smoke", () => {
  for (const route of ROUTES) {
    test(`renders ${route}`, async ({ page }) => {
      await openRoute(page, route, "dark");
      await expectNoFatal(page);
      // The shell chrome is always present; the conversation surface uses its own
      // header instead of PageHeader, so assert on content rather than the title.
      await expect(page.locator(".rf-sidebar").first()).toBeVisible();
      const mainText = await page.locator("main.rf-page-scroll").first().innerText();
      expect(mainText.trim().length).toBeGreaterThan(20);
    });
  }
});

test.describe("theme snapshots", () => {
  for (const theme of THEMES) {
    for (const route of SNAPSHOT_ROUTES) {
      test(`${theme} ${route}`, async ({ page }) => {
        await openRoute(page, route, theme);
        await expect(page.locator(".rf-app-shell")).toHaveAttribute("data-theme", theme);
        await expect(page).toHaveScreenshot(`${theme}${route.replace(/\//g, "-")}.png`, {
          fullPage: false,
        });
      });
    }
  }
});
