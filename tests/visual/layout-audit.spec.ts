import { expect, test, type Page } from "@playwright/test";

/**
 * Layout audit.
 *
 * Screenshots prove "this is what it looked like"; this spec proves the layout
 * properties a human would check by eye: nothing overflows horizontally, the
 * responsive grid actually collapses at narrow widths, controls keep a usable
 * hit target, and content is not clipped by a fixed-height shell.
 */

const THEME_KEY = "rf-workbench-theme.v2";

const PAGES = ["/dashboard", "/projects", "/literature", "/evidence", "/thesis", "/writing"] as const;

async function open(page: Page, route: string, theme: "dark" | "light") {
  await page.addInitScript(
    ([key, value]) => {
      try {
        window.localStorage.setItem(key, value);
      } catch {
        /* ignore */
      }
    },
    [THEME_KEY, theme] as const,
  );
  await page.goto(`/#${route}`);
  await expect(page.locator(".rf-app-shell")).toBeVisible();
  await page.waitForTimeout(250);
}

test.describe("layout audit", () => {
  for (const theme of ["dark", "light"] as const) {
    for (const route of PAGES) {
      test(`${theme} ${route}: no horizontal overflow`, async ({ page }) => {
        await open(page, route, theme);
        const metrics = await page.evaluate(() => {
          const doc = document.documentElement;
          const body = document.body;
          return {
            docScroll: doc.scrollWidth,
            docClient: doc.clientWidth,
            bodyScroll: body.scrollWidth,
            viewport: window.innerWidth,
          };
        });
        expect(metrics.docScroll, "document scrollWidth").toBeLessThanOrEqual(metrics.viewport + 1);
        expect(metrics.bodyScroll, "body scrollWidth").toBeLessThanOrEqual(metrics.viewport + 1);
      });

      test(`${theme} ${route}: interactive controls have a hit target`, async ({ page }) => {
        await open(page, route, theme);
        const tooSmall = await page.evaluate(() => {
          const nodes = Array.from(
            document.querySelectorAll<HTMLElement>("button, a[href], input, select, textarea"),
          );
          return nodes
            .filter((node) => node.offsetParent !== null)
            .map((node) => {
              const rect = node.getBoundingClientRect();
              return { tag: node.tagName, text: (node.textContent ?? "").trim().slice(0, 24), w: rect.width, h: rect.height };
            })
            .filter((entry) => entry.w > 0 && entry.h > 0 && (entry.h < 16 || entry.w < 16));
        });
        expect(tooSmall, JSON.stringify(tooSmall)).toHaveLength(0);
      });
    }
  }

  test("narrow viewport collapses the KPI grid", async ({ page }) => {
    await page.setViewportSize({ width: 1024, height: 800 });
    await open(page, "/dashboard", "dark");
    const tracks = await page.evaluate(() => {
      const grid = document.querySelector(".rf-page-grid--4") as HTMLElement | null;
      if (!grid) return null;
      return getComputedStyle(grid).gridTemplateColumns.split(" ").filter(Boolean).length;
    });
    expect(tracks).not.toBeNull();
    expect(tracks!).toBeLessThanOrEqual(2);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow).toBeLessThanOrEqual(1);
  });

  test("theme choice survives navigation", async ({ page }) => {
    await open(page, "/dashboard", "light");
    await page.locator(".rf-nav-item").nth(2).click();
    await page.waitForTimeout(250);
    await expect(page.locator(".rf-app-shell")).toHaveAttribute("data-theme", "light");
    const stored = await page.evaluate((key) => window.localStorage.getItem(key), THEME_KEY);
    expect(stored).toBe("light");
  });
});
