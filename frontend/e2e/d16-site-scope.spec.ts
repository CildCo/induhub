import { expect, test, type Page } from "@playwright/test";

/** Live site-scope check for assets, sites and groups. */

const LIVE = process.env.INDUHUB_LIVE_E2E === "1";
const ADMIN_USER = process.env.INDUHUB_ADMIN_USER ?? "admin";
const ADMIN_PASSWORD = process.env.INDUHUB_ADMIN_PASSWORD ?? "admin123";
const SITEOP = "e2e_siteop";
const PASSWORD = "E2ePassw0rd!";
const SITE_A_CODE = "E2E-SITE-A";
const SITE_B_CODE = "E2E-SITE-B";
const ASSET_A = "E2E-ASSET-A";
const ASSET_B = "E2E-ASSET-B";
const TYPE_NAME = "E2E 验收资产类型";

async function loginAs(page: Page, username: string, password: string) {
  await page.goto("/login");
  await page.evaluate(() => localStorage.clear());
  await page.reload();
  await page.getByPlaceholder("用户名").fill(username);
  await page.getByPlaceholder("密码").fill(password);
  await page.getByRole("button", { name: "登录" }).click();
  await expect(page.getByTestId("rail")).toBeVisible();
}

async function siteId(page: Page, code: string): Promise<number> {
  await page.goto("/sites");
  const row = page.getByTestId("site-row").filter({ hasText: code });
  await expect(row).toBeVisible();
  await row.getByRole("button", { name: "查看资产" }).click();
  await expect(page).toHaveURL(/\/assets\?site_id=\d+/);
  const match = page.url().match(/site_id=(\d+)/);
  if (!match) throw new Error("site id missing");
  return Number(match[1]);
}

async function ensureAssetType(page: Page) {
  await page.getByRole("button", { name: "资产类型" }).click();
  const dialog = page.getByRole("dialog");
  await page.waitForTimeout(700);
  if ((await dialog.getByText(TYPE_NAME).count()) === 0) {
    await dialog.getByPlaceholder("编码").fill("E2E-ASSET-TYPE");
    await dialog.getByPlaceholder("名称").fill(TYPE_NAME);
    await dialog.getByRole("button", { name: "保存", exact: true }).click();
    await expect(dialog.getByText(TYPE_NAME)).toBeVisible();
  }
  await dialog.getByRole("button", { name: "关闭" }).click();
}

async function ensureAsset(page: Page, code: string) {
  await page.waitForTimeout(900);
  if ((await page.getByRole("treeitem").filter({ hasText: code }).count()) === 0) {
    await page.getByRole("button", { name: "添加根资产" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByPlaceholder("编码").fill(code);
    await dialog.getByPlaceholder("名称").fill(code);
    await dialog.locator(".el-select").click();
    await page.locator(".el-select-dropdown__item:visible", { hasText: TYPE_NAME }).first().click();
    await dialog.getByRole("button", { name: "保存", exact: true }).click();
    await page.waitForTimeout(500);
    if (await dialog.isVisible().catch(() => false)) {
      // A previous run already created it; the tree just had not loaded yet.
      await dialog.getByRole("button", { name: "取消" }).click();
    }
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await expect(page.getByRole("treeitem").filter({ hasText: code })).toBeVisible();
  }
}

test.describe("site scope", () => {
  test.skip(!LIVE, "Site-scope acceptance is opt-in; set INDUHUB_LIVE_E2E=1.");

  test("site operator sees only the assigned site and its assets", async ({ page }) => {
    test.setTimeout(180_000);
    await loginAs(page, ADMIN_USER, ADMIN_PASSWORD);
    const idA = await siteId(page, SITE_A_CODE);
    await ensureAssetType(page);
    await ensureAsset(page, ASSET_A);
    const idB = await siteId(page, SITE_B_CODE);
    await ensureAsset(page, ASSET_B);

    await loginAs(page, SITEOP, PASSWORD);
    await page.goto("/sites");
    await expect(page.getByTestId("site-row").filter({ hasText: SITE_A_CODE })).toBeVisible();
    await expect(page.getByTestId("site-row").filter({ hasText: SITE_B_CODE })).toHaveCount(0);

    await page.goto(`/assets?site_id=${idA}`);
    await expect(page.getByRole("treeitem").filter({ hasText: ASSET_A })).toBeVisible();
    await expect(page.getByRole("treeitem").filter({ hasText: ASSET_B })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "添加根资产" })).toHaveCount(0);

    // A direct link to the other site must not leak its asset tree.
    await page.goto(`/assets?site_id=${idB}`);
    await expect(page.getByRole("treeitem").filter({ hasText: ASSET_B })).toHaveCount(0);
  });
});
