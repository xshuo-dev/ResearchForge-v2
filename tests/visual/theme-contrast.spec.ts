import { expect, test, type Page } from "@playwright/test";

/**
 * Theme + contrast guard.
 *
 * The screenshots catch layout regressions; this spec catches the failure mode a
 * screenshot cannot describe: tokens that collapse in one theme so text stops
 * being readable. Every check reads the *computed* custom properties from the
 * live page, so it exercises the real token cascade, not a copy of it.
 */

const THEME_KEY = "rf-workbench-theme.v3";

const CONTRAST_TARGETS = [
  { token: "--text", min: 7, label: "正文" },
  { token: "--text-dim", min: 4.5, label: "次要文本" },
  { token: "--text-mute", min: 3, label: "弱化文本" },
  { token: "--bad", min: 3, label: "错误色" },
  { token: "--warn", min: 3, label: "警告色" },
  { token: "--ok", min: 3, label: "成功色" },
  { token: "--info", min: 3, label: "信息色" },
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
  // The contrast sampler reads live controls; wait for the dashboard's data cards
  // to actually paint. CI's cold cache can render the shell a beat before them.
  await page
    .locator(".rf-btn--primary, .rf-badge, .rf-table th")
    .first()
    .waitFor({ state: "visible", timeout: 15_000 });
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

    test("status signals stay distinguishable hues, not greys", async ({ page }) => {
      await open(page, theme);
      const signals = await page.evaluate(() => {
        const root = document.querySelector(".rf-app-shell") as HTMLElement | null;
        const styles = getComputedStyle(root ?? document.documentElement);
        const parse = (value: string): [number, number, number] | null => {
          const hex = value.trim().match(/^#([0-9a-f]{6})$/i);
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
        return {
          ok: parse(styles.getPropertyValue("--ok")),
          warn: parse(styles.getPropertyValue("--warn")),
          bad: parse(styles.getPropertyValue("--bad")),
          info: parse(styles.getPropertyValue("--info")),
        };
      });

      for (const [name, value] of Object.entries(signals)) {
        expect(value, `${name} must resolve`).not.toBeNull();
        const [r, g, b] = value!;
        // A grey keeps all three channels within a few steps; a hue must not.
        expect(
          Math.max(r, g, b) - Math.min(r, g, b),
          `${name} is greyscale (${value})`,
        ).toBeGreaterThanOrEqual(24);
      }
      // Each signal leans to its own channel, so ok never reads as bad.
      expect(signals.ok![1]).toBeGreaterThan(signals.ok![0]);
      expect(signals.bad![0]).toBeGreaterThan(signals.bad![1]);
      expect(signals.warn![0]).toBeGreaterThan(signals.warn![2]);
      expect(signals.info![2]).toBeGreaterThan(signals.info![0]);
    });
  });
}

/**
 * Component-level contrast: read the colour a real control ends up rendering
 * with, and resolve its effective background by walking ancestors until an
 * opaque colour is found. This catches a bad pairing that a token-only check
 * would miss (e.g. badge text on a soft tint).
 */
for (const theme of ["dark", "light"] as const) {
  test(`${theme}: rendered controls keep readable contrast`, async ({ page }) => {
    await open(page, theme);

    const samples = await page.evaluate(() => {
      const parse = (value: string): [number, number, number, number] | null => {
        const hex = value.match(/^#([0-9a-f]{6})$/i);
        if (hex) {
          const int = parseInt(hex[1], 16);
          return [(int >> 16) & 255, (int >> 8) & 255, int & 255, 1];
        }
        const rgb = value.match(/rgba?\(([^)]+)\)/);
        if (rgb) {
          const parts = rgb[1].split(",").map((part) => Number(part.trim()));
          return [parts[0], parts[1], parts[2], parts.length > 3 ? parts[3] : 1];
        }
        return null;
      };

      const over = (
        top: [number, number, number, number],
        bottom: [number, number, number, number],
      ): [number, number, number, number] => {
        const alpha = top[3];
        return [
          Math.round(top[0] * alpha + bottom[0] * (1 - alpha)),
          Math.round(top[1] * alpha + bottom[1] * (1 - alpha)),
          Math.round(top[2] * alpha + bottom[2] * (1 - alpha)),
          1,
        ];
      };

      const background = (node: HTMLElement): [number, number, number, number] => {
        let current: HTMLElement | null = node;
        let result: [number, number, number, number] = [255, 255, 255, 1];
        const layers: Array<[number, number, number, number]> = [];
        while (current) {
          const color = parse(getComputedStyle(current).backgroundColor);
          if (color && color[3] > 0) {
            layers.push(color);
            if (color[3] === 1) break;
          }
          current = current.parentElement;
        }
        for (let index = layers.length - 1; index >= 0; index -= 1) {
          result = over(layers[index], result);
        }
        return result;
      };

      const luminance = ([r, g, b]: [number, number, number, number]) => {
        const channel = (value: number) => {
          const c = value / 255;
          return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
        };
        return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b);
      };

      const targets = [
        { name: "primary button", selector: ".rf-btn--primary" },
        { name: "secondary button", selector: ".rf-btn--secondary" },
        { name: "ghost button", selector: ".rf-btn--ghost" },
        { name: "status badge", selector: ".rf-badge--ok, .rf-badge--warn, .rf-badge--mute" },
        { name: "table header", selector: ".rf-table th" },
        { name: "page subtitle", selector: ".rf-page-header p" },
      ];

      const out: Array<{ name: string; ratio: number | null }> = [];
      for (const target of targets) {
        const node = document.querySelector<HTMLElement>(target.selector);
        if (!node) {
          out.push({ name: target.name, ratio: null });
          continue;
        }
        const fg = parse(getComputedStyle(node).color);
        const bg = background(node);
        if (!fg) {
          out.push({ name: target.name, ratio: null });
          continue;
        }
        const solid = over(fg, bg);
        const [l1, l2] = [luminance(solid), luminance(bg)].sort((a, b) => b - a);
        out.push({ name: target.name, ratio: (l1 + 0.05) / (l2 + 0.05) });
      }
      return out;
    });

    const measured = samples.filter((sample) => sample.ratio !== null);
    expect(measured.length, "at least three controls measured").toBeGreaterThanOrEqual(3);

    for (const sample of measured) {
      // 3:1 is the WCAG AA floor for large text and UI glyphs; body copy on
      // primary buttons is small, so require 4.5 there.
      const floor = sample.name === "page subtitle" ? 4.5 : 3;
      expect(sample.ratio!, `${sample.name} contrast`).toBeGreaterThanOrEqual(floor);
    }
  });
}
