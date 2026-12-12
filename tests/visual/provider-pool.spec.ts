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

  test("fetch models in preview mode returns simulated models", async ({ page }) => {
    await page.goto("/#/models");
    await expect(page.locator(".rf-app-shell")).toBeVisible();
    await page.evaluate(() => localStorage.removeItem("rf.provider-pool.preview"));
    await page.reload();
    await expect(page.locator(".rf-app-shell")).toBeVisible();

    await page.getByRole("button", { name: "+ DeepSeek" }).click();
    await page.getByRole("button", { name: "获取模型", exact: true }).click();

    // Should NOT show the failure toast; should show success notification.
    await expect(page.getByText("模型列表已更新")).toBeVisible();
    // And new simulated models should be added as chips.
    await expect(page.locator(".rf-model-chip").filter({ hasText: "deepseek-v4-flash" })).toBeVisible();
  });
});
