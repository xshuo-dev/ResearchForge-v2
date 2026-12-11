import { expect, test, type Page } from "@playwright/test";

import { NAV_GROUPS } from "../../packages/workbench-ui/src/lib/nav";
import { LEGACY_PATHS } from "../../packages/workbench-ui/src/lib/routes";

/**
 * Accessibility audit (structural).
 *
 * There is no axe-core dependency in this repo, so this spec pins the subset of
 * WCAG rules that can be checked from the DOM without a rule engine: every
 * control has an accessible name, every form field has a label, images have alt
 * text, ids are unique, heading levels never skip, landmarks exist, and no
 * anti-patterns (positive tabindex, nested interactive elements, focusable
 * content inside aria-hidden).
 *
 * Colour contrast lives in `theme-contrast.spec.ts`; keyboard focus lives in
 * `layout-audit.spec.ts`. Together the three cover the failures a screenshot
 * cannot describe.
 *
 * Theme does not change the DOM, so this runs once per route in dark.
 */

const THEME_KEY = "rf-workbench-theme.v3";
const ROUTES = [...NAV_GROUPS.flatMap((group) => group.items.map((item) => item.path)), ...LEGACY_PATHS];

export interface Violation {
  kind: string;
  detail: string;
}

export function auditDocument(): Violation[] {
  const violations: Violation[] = [];
  const push = (kind: string, detail: string) => violations.push({ kind, detail });

  const isVisible = (el: Element): boolean => {
    if (!(el instanceof HTMLElement)) return false;
    const style = getComputedStyle(el);
    if (style.visibility === "hidden" || style.display === "none") return false;
    const rect = el.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
  };

  const nameOf = (el: HTMLElement): string => {
    const aria = el.getAttribute("aria-label");
    if (aria && aria.trim()) return aria.trim();
    const by = el.getAttribute("aria-labelledby");
    if (by) {
      const text = by
        .split(/\s+/)
        .map((id) => document.getElementById(id)?.textContent || "")
        .join(" ")
        .trim();
      if (text) return text;
    }
    const labels = (el as HTMLInputElement).labels;
    if (labels && labels.length) {
      const text = Array.from(labels)
        .map((label) => (label.textContent || "").trim())
        .join(" ")
        .trim();
      if (text) return text;
    }
    const img = el.querySelector("img[alt]");
    if (img && img.getAttribute("alt")!.trim()) return img.getAttribute("alt")!.trim();
    const title = el.getAttribute("title");
    if (title && title.trim()) return title.trim();
    return (el.textContent || "").replace(/\s+/g, " ").trim();
  };

  // 1. interactive controls need an accessible name
  for (const el of document.querySelectorAll<HTMLElement>(
    "button, a[href], input, select, textarea, [role='button'], [role='tab'], [role='menuitem']",
  )) {
    if (!isVisible(el)) continue;
    if (el instanceof HTMLInputElement && el.type === "hidden") continue;
    if (!nameOf(el)) push("name-missing", el.outerHTML.slice(0, 110));
  }

  // 2. form controls must be associated with a label
  for (const el of document.querySelectorAll<HTMLElement>("input:not([type='hidden']), select, textarea")) {
    if (!isVisible(el)) continue;
    const labelled =
      ((el as HTMLInputElement).labels?.length ?? 0) > 0 ||
      el.getAttribute("aria-label") ||
      el.getAttribute("aria-labelledby") ||
      el.getAttribute("title");
    if (!labelled) push("label-missing", el.outerHTML.slice(0, 110));
  }

  // 3. images need alt
  for (const el of document.querySelectorAll("img")) {
    if (!el.hasAttribute("alt")) push("img-alt-missing", el.outerHTML.slice(0, 110));
  }

  // 4. ids must be unique
  const counts = new Map<string, number>();
  for (const el of document.querySelectorAll("[id]")) counts.set(el.id, (counts.get(el.id) ?? 0) + 1);
  for (const [id, count] of counts) if (count > 1) push("duplicate-id", `${id} x${count}`);

  // 5. heading levels must not skip
  let previous = 0;
  for (const el of document.querySelectorAll<HTMLElement>("h1, h2, h3, h4, h5, h6")) {
    if (!isVisible(el)) continue;
    const level = Number(el.tagName.slice(1));
    if (previous && level > previous + 1) push("heading-skip", `h${previous} -> h${level} (${(el.textContent || "").trim().slice(0, 24)})`);
    previous = level;
  }

  // 6. landmarks
  if (!document.querySelector("main")) push("landmark-missing", "main");
  if (!document.querySelector(".rf-sidebar")) push("landmark-missing", "navigation rail");

  // 7. positive tabindex is an anti-pattern
  for (const el of document.querySelectorAll("[tabindex]")) {
    const value = Number(el.getAttribute("tabindex"));
    if (value > 0) push("positive-tabindex", `${el.tagName.toLowerCase()} tabindex=${value}`);
  }

  // 8. interactive elements must not nest
  for (const el of document.querySelectorAll<HTMLElement>("button, a[href]")) {
    if (!isVisible(el)) continue;
    if (el.querySelector("button, a[href]")) push("nested-interactive", el.outerHTML.slice(0, 110));
  }

  // 9. aria-hidden must not contain focusable content
  for (const el of document.querySelectorAll("[aria-hidden='true']")) {
    if (el.querySelector("button, a[href], input, select, textarea")) {
      push("aria-hidden-focusable", el.outerHTML.slice(0, 110));
    }
  }

  return violations;
}

async function open(page: Page, route: string) {
  await page.addInitScript(
    ([key, value]) => {
      try {
        window.localStorage.setItem(key, value);
      } catch {
        /* storage blocked: the app falls back to its default theme */
      }
    },
    [THEME_KEY, "dark"] as const,
  );
  await page.goto(`/#${route}`);
  await expect(page.locator(".rf-app-shell")).toBeVisible();
  await page.waitForTimeout(300);
}

for (const route of ROUTES) {
  test(`accessible structure on ${route}`, async ({ page }) => {
    await open(page, route);
    const violations = await page.evaluate(auditDocument);
    expect(
      violations,
      violations.map((item) => `${item.kind}: ${item.detail}`).join("\n"),
    ).toHaveLength(0);
  });
}
