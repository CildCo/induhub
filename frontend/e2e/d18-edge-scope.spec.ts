import { expect, test, type Page } from "@playwright/test";

/** Live site-scope check for edge nodes. */

const LIVE = process.env.INDUHUB_LIVE_E2E === "1";
const ADMIN_USER = process.env.INDUHUB_ADMIN_USER ?? "admin";
const ADMIN_PASSWORD = process.env.INDUHUB_ADMIN_PASSWORD ?? "admin123";
const SITEOP = "e2e_siteop";
const PASSWORD = "E2ePassw0rd!";
const SITE_A = "E2E 站点 A";
const SITE_B = "E2E 站点 B";
const NODE_A = "E2E-EDGE-SCOPE-A";
const NODE_B = "E2E-EDGE-SCOPE-B";

async function loginAs(page: Page, username: string, password: string) {
  await page.goto("/login");
  await page.evaluate(() => localStorage.clear());
  await page.reload();
  await page.getByPlaceholder("用户名").fill(username);
  await page.getByPlaceholder("密码").fill(password);
  await page.getByRole("button", { name: "登录" }).click();
  await expect(page.getByTestId("rail")).toBeVisible();
}

async function ensureNode(page: Page, code: string, site: string) {
  await page.goto("/edge");
  await page.waitForTimeout(900);
  if ((await page.getByTestId("edge-node-row").filter({ hasText: code }).count()) > 0) {
    return;
  }
  await page.getByTestId("edge-create-open").click();
  const dialog = page.getByTestId("edge-create-dialog");
  await dialog.getByLabel("编码").fill(code);
  await dialog.getByLabel("名称").fill(code);
  await dialog.locator(".el-select").click();
  await page.locator(".el-select-dropdown__item:visible", { hasText: site }).first().click();
  await dialog.getByRole("button", { name: "创建" }).click();
  // Token is shown once; dismiss it without copying.
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("edge-node-row").filter({ hasText: code })).toBeVisible();
}

test.describe("edge site scope", () => {
  test.skip(!LIVE, "Edge site-scope acceptance is opt-in; set INDUHUB_LIVE_E2E=1.");

  test("site operator sees only nodes bound to the assigned site", async ({ page }) => {
    test.setTimeout(180_000);
    await loginAs(page, ADMIN_USER, ADMIN_PASSWORD);
    await ensureNode(page, NODE_A, SITE_A);
    await ensureNode(page, NODE_B, SITE_B);

    await loginAs(page, SITEOP, PASSWORD);
    await page.goto("/edge");
    await expect(page.getByTestId("edge-node-row").filter({ hasText: NODE_A })).toBeVisible();
    await expect(page.getByTestId("edge-node-row").filter({ hasText: NODE_B })).toHaveCount(0);
  });
});
