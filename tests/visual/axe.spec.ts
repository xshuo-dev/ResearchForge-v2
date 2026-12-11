import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

import { NAV_GROUPS } from "../../packages/workbench-ui/src/lib/nav";
import { LEGACY_PATHS } from "../../packages/workbench-ui/src/lib/routes";

/**
 * axe-core audit.
 *
 * `a11y.spec.ts` pins the rules we can express as DOM assertions; this spec adds
 * the engine we do not want to re-implement: ARIA attribute validity, role
 * semantics, the accessible-name algorithm, landmark structure and *rendered*
 * colour contrast. Both run per route, so a surface folded into a hub keeps its
 * coverage.
 *
 * Only the tags below are enabled: `best-practice` includes opinionated rules
 * (e.g. region coverage) that would turn a design choice into a build failure.
 */

const THEME_KEY = "rf-workbench-theme.v3";
const ROUTES = [...NAV_GROUPS.flatMap((group) => group.items.map((item) => item.path)), ...LEGACY_PATHS];
const THEMES = ["dark", "light"] as const;

async function open(page: Page, route: string, theme: (typeof THEMES)[number]) {
  await page.addInitScript(
    ([key, value]) => {
      try {
        window.localStorage.setItem(key, value);
      } catch {
        /* storage blocked: the app falls back to its default theme */
      }
    },
    [THEME_KEY, theme] as const,
  );
  await page.goto(`/#${route}`);
  await expect(page.locator(".rf-app-shell")).toBeVisible();
  await page.waitForTimeout(250);
}

for (const theme of THEMES) {
  for (const route of ROUTES) {
    test(`axe ${theme} ${route}`, async ({ page }) => {
      await open(page, route, theme);
      const results = await new AxeBuilder({ page })
        .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
        .analyze();

      const report = results.violations.map(
        (violation) => `${violation.id} [${violation.impact}] x${violation.nodes.length}: ${violation.help}`,
      );
      expect(results.violations, report.join("\n")).toHaveLength(0);
    });
  }
}
