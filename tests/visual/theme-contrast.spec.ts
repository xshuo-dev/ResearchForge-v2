import { expect, test, type Page } from "@playwright/test";

/**
 * Theme + contrast guard.
 *
 * The screenshots catch layout regressions; this spec catches the failure mode a
 * screenshot cannot describe: tokens that collapse in one theme so text stops
 * being readable. Every check reads the *computed* custom properties from the
 * live page, so it exercises the real token cascade, not a copy of it.
 */

const THEME_KEY = "rf-workbench-theme.v2";

const CONTRAST_TARGETS = [
  { token: "--text", min: 7, label: "正文" },
  { token: "--text-dim", min: 4.5, label: "次要文本" },
  { token: "--text-mute", min: 3, label: "弱化文本" },
  { token: "--bad", min: 3, label: "错误色" },
  { token: "--warn", min: 3, label: "警告色" },
  { token: "--ok", min: 3, label: "成功色" },
] as const;

async function open(page: Page, theme: "dark" | "light") {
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
  await page.goto("/#/dashboard");
  await expect(page.locator(".rf-app-shell")).toBeVisible();
}

async function readMetrics(page: Page) {
  return page.evaluate((targets) => {
    const root = document.querySelector(".rf-app-shell") as HTMLElement | null;
    const styles = getComputedStyle(root ?? document.documentElement);
    const read = (name: string) => styles.getPropertyValue(name).trim();

    const parse = (value: string): [number, number, number] | null => {
      const hex = value.match(/^#([0-9a-f]{6})$/i);
      if (hex) {
        const int = parseInt(hex[1], 16);
        return [(int >> 16) & 255, (int >> 8) & 255, int & 255];
      }
      const rgb = value.match(/rgba?\(([^)]+)\)/);
      if (rgb) {
        const parts = rgb[1].split(",").map((part) => Number(part.trim()));
        return [parts[0], parts[1], parts[2]];
      }
      return null;
    };

    const luminance = ([r, g, b]: [number, number, number]) => {
      const channel = (value: number) => {
        const c = value / 255;
        return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
      };
      return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b);
    };

    const bg = parse(read("--bg")) ?? parse(getComputedStyle(document.body).backgroundColor);
    const panel = parse(read("--panel")) ?? bg;

    const ratios: Record<string, number | null> = {};
    for (const target of targets) {
      const fg = parse(read(target.token));
      if (!fg || !bg) {
        ratios[target.token] = null;
        continue;
      }
      const [l1, l2] = [luminance(fg), luminance(bg)].sort((a, b) => b - a);
      ratios[target.token] = (l1 + 0.05) / (l2 + 0.05);
    }

    return {
      bgLuminance: bg ? luminance(bg) : null,
      panelLuminance: panel ? luminance(panel) : null,
      ratios,
    };
  }, CONTRAST_TARGETS.map((target) => ({ token: target.token })));
}

for (const theme of ["dark", "light"] as const) {
  test.describe(`${theme} theme`, () => {
    test("background luminance matches the theme", async ({ page }) => {
      await open(page, theme);
      const metrics = await readMetrics(page);
      expect(metrics.bgLuminance).not.toBeNull();
      if (theme === "dark") {
        expect(metrics.bgLuminance!).toBeLessThan(0.05);
      } else {
        expect(metrics.bgLuminance!).toBeGreaterThan(0.8);
      }
    });

    test("semantic text tokens keep readable contrast", async ({ page }) => {
      await open(page, theme);
      const metrics = await readMetrics(page);
      for (const target of CONTRAST_TARGETS) {
        const ratio = metrics.ratios[target.token];
        expect(ratio, `${target.label} ${target.token}`).not.toBeNull();
        expect(ratio!, `${target.label} ${target.token}`).toBeGreaterThanOrEqual(target.min);
      }
    });

    test("theme attribute is applied to the shell and the document", async ({ page }) => {
      await open(page, theme);
      await expect(page.locator(".rf-app-shell")).toHaveAttribute("data-theme", theme);
      const documentTheme = await page.evaluate(() =>
        document.documentElement.getAttribute("data-theme"),
      );
      expect(documentTheme).toBe(theme);
    });
  });
}
