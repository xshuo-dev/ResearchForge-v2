import { expect, test, type Page } from "@playwright/test";

/**
 * Layout audit.
 *
 * Screenshots prove "this is what it looked like"; this spec proves the layout
 * properties a human would check by eye: nothing overflows horizontally, the
 * responsive grid actually collapses at narrow widths, controls keep a usable
 * hit target, and content is not clipped by a fixed-height shell.
 */

const THEME_KEY = "rf-workbench-theme.v3";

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

  test("narrow viewport collapses the KPI strip", async ({ page }) => {
    await page.setViewportSize({ width: 1024, height: 800 });
    await open(page, "/dashboard", "dark");
    const tracks = await page.evaluate(() => {
      const strip = document.querySelector(".rf-kpi-strip") as HTMLElement | null;
      if (!strip) return null;
      return getComputedStyle(strip).gridTemplateColumns.split(" ").filter(Boolean).length;
    });
    expect(tracks).not.toBeNull();
    expect(tracks!).toBeLessThanOrEqual(2);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow).toBeLessThanOrEqual(1);
  });

  test("wide viewport keeps the four-up strip and the overview rail", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await open(page, "/dashboard", "dark");
    const layout = await page.evaluate(() => {
      const strip = document.querySelector(".rf-kpi-strip") as HTMLElement | null;
      const workbench = document.querySelector(".rf-workbench") as HTMLElement | null;
      return {
        tracks: strip ? getComputedStyle(strip).gridTemplateColumns.split(" ").filter(Boolean).length : null,
        columns: workbench ? getComputedStyle(workbench).gridTemplateColumns.split(" ").filter(Boolean).length : null,
        rail: Boolean(document.querySelector(".rf-workbench-rail")),
      };
    });
    expect(layout.tracks).toBe(4);
    expect(layout.columns).toBe(2);
    expect(layout.rail).toBe(true);
  });

  test("theme choice survives navigation", async ({ page }) => {
    await open(page, "/dashboard", "light");
    await page.locator(".rf-nav-item").nth(2).click();
    await page.waitForTimeout(250);
    await expect(page.locator(".rf-app-shell")).toHaveAttribute("data-theme", "light");
    const stored = await page.evaluate((key) => window.localStorage.getItem(key), THEME_KEY);
    expect(stored).toBe("light");
  });

  // The four desktop sizes the product must fit: 1366x768 is the tightest
  // laptop, 1920x1080 the widest common monitor.
  const VIEWPORTS = [
    { width: 1366, height: 768 },
    { width: 1440, height: 900 },
    { width: 1600, height: 900 },
    { width: 1920, height: 1080 },
  ] as const;

  for (const viewport of VIEWPORTS) {
    test(`${viewport.width}x${viewport.height}: every page fits without overflow`, async ({ page }) => {
      await page.setViewportSize({ width: viewport.width, height: viewport.height });
      for (const route of PAGES) {
        await open(page, route, "dark");
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        expect(overflow, `${route} overflow at ${viewport.width}x${viewport.height}`).toBeLessThanOrEqual(1);
      }
    });
  }

  test("keyboard focus is visible on the first tab stop", async ({ page }) => {
    await open(page, "/dashboard", "dark");
    await page.locator(".rf-app-shell").click({ position: { x: 5, y: 5 } });
    await page.keyboard.press("Tab");
    const outline = await page.evaluate(() => {
      const el = document.activeElement as HTMLElement | null;
      if (!el) return null;
      const style = getComputedStyle(el);
      return {
        tag: el.tagName,
        outlineStyle: style.outlineStyle,
        outlineWidth: parseFloat(style.outlineWidth || "0"),
        matchesFocusVisible: el.matches(":focus-visible"),
      };
    });
    expect(outline).not.toBeNull();
    // A focused control must show either an outline or a visible focus ring class.
    expect(outline!.matchesFocusVisible).toBe(true);
    expect(outline!.outlineStyle !== "none" || outline!.outlineWidth > 0).toBe(true);
  });

  test("skip link is the first tab stop and moves focus into the page", async ({ page }) => {
    await open(page, "/dashboard", "dark");
    await page.keyboard.press("Tab");
    const first = await page.evaluate(() => (document.activeElement as HTMLElement | null)?.className ?? "");
    expect(first).toContain("rf-skip-link");

    await page.keyboard.press("Enter");
    const landing = await page.evaluate(() => document.activeElement?.id ?? "");
    expect(landing).toBe("rf-main");

    // The next tab stop must be page content, not the 26th sidebar item.
    await page.keyboard.press("Tab");
    const next = await page.evaluate(() => ({
      className: (document.activeElement as HTMLElement | null)?.className ?? "",
      insideMain: Boolean(document.activeElement?.closest("#rf-main")),
    }));
    expect(next.className).not.toContain("rf-nav-item");
    expect(next.insideMain).toBe(true);
  });

  test("exactly one navigation item is marked as the current page", async ({ page }) => {
    for (const route of ["/dashboard", "/projects", "/settings"] as const) {
      await open(page, route, "dark");
      const state = await page.evaluate(() => ({
        current: document.querySelectorAll('.rf-nav-item[aria-current="page"]').length,
        activeWithoutCurrent: document.querySelectorAll('.rf-nav-item.is-active:not([aria-current="page"])').length,
      }));
      expect(state.current, `${route} aria-current count`).toBe(1);
      expect(state.activeWithoutCurrent, `${route} active without aria-current`).toBe(0);
    }
  });

  test("compact density tightens vertical rhythm, keeps the type scale, survives a reload", async ({ page }) => {
    const measure = (target: Page) =>
      target.evaluate(() => {
        const head = document.querySelector(".rf-card-head") as HTMLElement | null;
        const title = document.querySelector(".rf-card-title h2") as HTMLElement | null;
        return {
          padding: head ? parseFloat(getComputedStyle(head).paddingTop) : null,
          height: head ? Math.round(head.getBoundingClientRect().height) : null,
          fontSize: title ? parseFloat(getComputedStyle(title).fontSize) : null,
        };
      });

    await open(page, "/settings", "dark");
    const comfortable = await measure(page);
    expect(comfortable.padding).not.toBeNull();

    await page.getByRole("button", { name: /紧凑|Compact/ }).click();
    await expect(page.locator("html")).toHaveAttribute("data-density", "compact");

    const compact = await measure(page);
    expect(compact.padding!).toBeLessThan(comfortable.padding!);
    expect(compact.height!).toBeLessThan(comfortable.height!);
    // Density must not shrink text: the type scale is identical in both modes.
    expect(compact.fontSize).toBe(comfortable.fontSize);

    await page.reload();
    await expect(page.locator(".rf-app-shell")).toBeVisible();
    await expect(page.locator("html")).toHaveAttribute("data-density", "compact");
  });
});
