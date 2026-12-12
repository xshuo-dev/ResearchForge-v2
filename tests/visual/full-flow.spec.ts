import { expect, test, type Page } from "@playwright/test";

/**
 * Full user journey for the Magpie-style provider pool in static preview:
 * add provider -> add account -> fetch models -> select models -> switch in chat.
 * Every assertion mirrors what a real user expects to see.
 */
test.describe("FULL FLOW: provider pool to conversation", () => {
  test.beforeEach(async ({ page }) => {
    await page.goto("/#/models");
    await expect(page.locator(".rf-app-shell")).toBeVisible();
    await page.evaluate(() => localStorage.removeItem("rf.provider-pool.preview"));
    await page.reload();
    await expect(page.locator(".rf-app-shell")).toBeVisible();
  });

  async function openDeepSeek(page: Page) {
    await page.getByRole("button", { name: "+ DeepSeek" }).click();
    await expect(page.locator(".rf-provider-title")).toContainText("DeepSeek");
    // the provider block should be expanded by default after quick-add
    await expect(page.getByPlaceholder("账号标签（可选）")).toBeVisible();
  }

  test("complete flow works without silent failures", async ({ page }) => {
    // 1. Add provider
    await openDeepSeek(page);

    // 2. Add an account (API key)
    await page.getByPlaceholder("粘贴 API 密钥").fill("sk-test-1234567890abcdef");
    await page.getByRole("button", { name: "添加账号", exact: true }).click();
    await expect(page.locator(".rf-account-row")).toContainText("sk-...");

    // 3. Fetch models — must succeed and add model chips
    await page.getByRole("button", { name: "获取模型", exact: true }).click();
    await expect(page.getByText("模型列表已更新")).toBeVisible();
    await expect(page.locator(".rf-model-chip").filter({ hasText: "deepseek-v4-flash" })).toBeVisible();

    // 4. Select all / toggle a model and verify active state
    const reasoner = page.locator(".rf-model-chip").filter({ hasText: "deepseek-reasoner" });
    await expect(reasoner).toBeVisible();
    // initial preset has reasoner selected; toggle off then on
    await reasoner.locator(".rf-chip-action").first().click();
    await expect(reasoner).not.toHaveClass(/is-active/);
    await reasoner.locator(".rf-chip-action").first().click();
    await expect(reasoner).toHaveClass(/is-active/);

    // 5. Batch test selected models — must show results, no failures
    await page.getByRole("button", { name: "测试已选", exact: true }).click();
    await expect(page.getByText("批量测试完成")).toBeVisible();

    // 6. Detect protocol
    await page.getByPlaceholder("https://.../v1").fill("https://api.deepseek.com");
    await page.getByRole("button", { name: "检测协议", exact: true }).click();
    await expect(page.getByText(/检测到 openai/)).toBeVisible();

    // 7. Switch to conversation page and verify the configured models are present
    await page.goto("/#/conversation");
    await expect(page.locator(".rf-app-shell")).toBeVisible();
    const selector = page.locator(".rf-conv-agent-select").first();
    await expect(selector).toBeVisible();
    const options = await selector.locator("option").allTextContents();
    expect(options.some((o) => o.includes("deepseek-chat"))).toBe(true);
    expect(options.some((o) => o.includes("DeepSeek"))).toBe(true);

    // 8. Actually switch the model in chat — must not show failure toast
    await selector.selectOption({ label: options.find((o) => o.includes("deepseek-v4-flash"))! });
    await expect(page.getByText("已切换模型")).toBeVisible();
    await expect(page.getByText("切换模型失败")).toHaveCount(0);

    // 9. No fatal errors anywhere
    const body = await page.locator("body").innerText();
    expect(body).not.toContain("启动失败");
    expect(body).not.toContain("Cannot read properties");
  });
});
