import { expect, test, type Page } from "@playwright/test";

/** Live quota enforcement through the platform console and the tenant UI. */

const LIVE = process.env.INDUHUB_LIVE_E2E === "1";
const ADMIN_USER = process.env.INDUHUB_ADMIN_USER ?? "admin";
const ADMIN_PASSWORD = process.env.INDUHUB_ADMIN_PASSWORD ?? "admin123";
const PLATFORM_USER = process.env.INDUHUB_PLATFORM_USER ?? "";
const PLATFORM_PASSWORD = process.env.INDUHUB_PLATFORM_PASSWORD ?? "";

async function login(page: Page, username: string, password: string) {
  await page.goto("/login");
  await page.evaluate(() => localStorage.clear());
  await page.reload();
  await page.getByPlaceholder("用户名").fill(username);
  await page.getByPlaceholder("密码").fill(password);
  await page.getByRole("button", { name: "登录" }).click();
  await expect(page.getByTestId("rail")).toBeVisible();
}

async function setDashboardLimit(page: Page, value: string) {
  await page.goto("/system/tenants");
  await page.getByTestId("tenant-quota-action").first().click();
  const dialog = page.getByRole("dialog").filter({ hasText: "租户配额" });
  await expect(dialog).toBeVisible();
  await dialog.getByLabel("看板上限").fill(value);
  const saved = page.waitForResponse(
    (response) =>
      response.request().method() === "PUT" &&
      /\/platform\/tenants\/\d+\/quota$/.test(new URL(response.url()).pathname),
  );
  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  expect((await saved).ok()).toBeTruthy();
  await expect(dialog).toBeHidden();
}

test.describe("quota enforcement", () => {
  test.skip(!LIVE, "Quota enforcement is opt-in; set INDUHUB_LIVE_E2E=1.");
  test.skip(!PLATFORM_USER || !PLATFORM_PASSWORD, "Platform credentials not configured.");

  test("platform limit blocks dashboard creation and is restored", async ({ page }) => {
    test.setTimeout(180_000);
    await login(page, PLATFORM_USER, PLATFORM_PASSWORD);
    await setDashboardLimit(page, "0");

    try {
      await login(page, ADMIN_USER, ADMIN_PASSWORD);
      await page.goto("/dashboards");
      await page.getByTestId("dashboard-create-open").click();
      const dialog = page.getByRole("dialog").filter({ hasText: "新建看板" });
      await dialog.getByLabel("名称").fill(`配额看板 ${Date.now()}`);
      await dialog.getByLabel("编码").fill(`quota-${Date.now()}`);
      await dialog.getByRole("button", { name: "保存" }).click();
      await expect(dialog).toContainText("超出配额：看板数上限 0");
    } finally {
      await login(page, PLATFORM_USER, PLATFORM_PASSWORD);
      await setDashboardLimit(page, "");
    }
  });
});
