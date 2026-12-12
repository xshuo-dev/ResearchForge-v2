import { expect, test } from "@playwright/test";

/** Models configured in Model Center must appear in the conversation selector. */
test.describe("conversation model selector", () => {
  test("shows models configured in the provider pool", async ({ page }) => {
    await page.goto("/#/models");
    await expect(page.locator(".rf-app-shell")).toBeVisible();
    await page.evaluate(() => localStorage.removeItem("rf.provider-pool.preview"));
    await page.reload();
    await expect(page.locator(".rf-app-shell")).toBeVisible();

    // Add DeepSeek with its default selected models.
    await page.getByRole("button", { name: "+ DeepSeek" }).click();
    await expect(page.locator(".rf-provider-title")).toContainText("DeepSeek");

    // Go to the conversation page and open the model selector.
    await page.goto("/#/conversation");
    await expect(page.locator(".rf-app-shell")).toBeVisible();
    const selector = page.locator(".rf-conv-agent-select").first();
    await expect(selector).toBeVisible();
    const options = await selector.locator("option").allTextContents();
    expect(options.some((text) => text.includes("deepseek-chat"))).toBe(true);
    expect(options.some((text) => text.includes("DeepSeek"))).toBe(true);
  });
});
