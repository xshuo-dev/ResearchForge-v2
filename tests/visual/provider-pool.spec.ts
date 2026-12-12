import { expect, test } from "@playwright/test";

/**
 * The static web preview has no Python sidecar. The provider pool must fall
 * back to a localStorage-backed registry so quick-add and model management
 * still work interactively.
 */
test.describe("provider pool preview", () => {
  test("quick-add a provider and show it in the list", async ({ page }) => {
    await page.goto("/#/models");
    await expect(page.locator(".rf-app-shell")).toBeVisible();
    // clear any prior preview state
    await page.evaluate(() => localStorage.removeItem("rf.provider-pool.preview"));
    await page.reload();
    await expect(page.locator(".rf-app-shell")).toBeVisible();

    const quickAdd = page.getByRole("button", { name: "+ DeepSeek" });
    await expect(quickAdd).toBeVisible();
    await quickAdd.click();

    // The provider name should appear as an expandable block.
    await expect(page.locator(".rf-provider-title")).toContainText("DeepSeek");
    const stored = await page.evaluate(() => localStorage.getItem("rf.provider-pool.preview"));
    expect(stored).toContain("deepseek");
    expect(stored).toContain("deepseek-chat");
  });
});
