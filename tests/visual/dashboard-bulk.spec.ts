import { expect, test, type Page } from "@playwright/test";

/**
 * Batch selection on the overview.
 *
 * The runs table lets the operator pick rows and export them as CSV. A batch
 * action needs two things this spec pins: the selection is visible before the
 * action (count + controls), and the action leaves a receipt, because the file
 * itself disappears into the download folder.
 */

const THEME_KEY = "rf-workbench-theme.v3";

async function open(page: Page) {
  await page.addInitScript(
    ([key, value]) => {
      try {
        window.localStorage.setItem(key, value);
      } catch {
        /* storage blocked: the default theme is used */
      }
    },
    [THEME_KEY, "dark"] as const,
  );
  await page.goto("/#/dashboard");
  await expect(page.locator(".rf-app-shell")).toBeVisible();
  await page.waitForTimeout(250);
}

test("selecting rows shows a batch bar and exports exactly those rows", async ({ page }) => {
  await open(page);

  const boxes = page.locator(".rf-check");
  const rowCount = await boxes.count();
  expect(rowCount).toBeGreaterThanOrEqual(3);
  await expect(page.locator(".rf-bulk-bar")).toHaveCount(0);

  await boxes.nth(0).check();
  await boxes.nth(1).check();
  await expect(page.locator(".rf-bulk-count")).toContainText("2");

  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: /导出 CSV|Export CSV/ }).click(),
  ]);
  expect(download.suggestedFilename()).toBe("researchforge-runs-2.csv");

  // Receipt, and the selection resets so a second export cannot repeat silently.
  await expect(page.locator(".rf-toast")).toContainText(/已导出|Exported/);
  await expect(page.locator(".rf-bulk-bar")).toHaveCount(0);
  await expect(boxes.nth(0)).not.toBeChecked();
});

test("clearing the selection hides the batch bar without exporting", async ({ page }) => {
  await open(page);

  await page.locator(".rf-check").first().check();
  await expect(page.locator(".rf-bulk-bar")).toHaveCount(1);

  await page.getByRole("button", { name: /清除选择|Clear/ }).click();
  await expect(page.locator(".rf-bulk-bar")).toHaveCount(0);
  await expect(page.locator(".rf-check").first()).not.toBeChecked();
});
