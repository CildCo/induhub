import { expect, test, type Page } from "@playwright/test";

/**
 * Live role visibility acceptance.
 *
 * Uses the roles/users created by d10-role-setup.spec.ts and drives the real
 * console. Each role must see only its permitted navigation, pages and
 * mutation controls; site-scoped users must not see another site's device.
 */

const LIVE = process.env.INDUHUB_LIVE_E2E === "1";
const PLATFORM_USER = process.env.INDUHUB_PLATFORM_USER ?? "";
const PLATFORM_PASSWORD = process.env.INDUHUB_PLATFORM_PASSWORD ?? "";
const PASSWORD = "E2ePassw0rd!";

async function loginAs(page: Page, username: string, password: string) {
  await page.goto("/login");
  await page.evaluate(() => localStorage.clear());
  await page.reload();
  await page.getByPlaceholder("用户名").fill(username);
  await page.getByPlaceholder("密码").fill(password);
  await page.getByRole("button", { name: "登录" }).click();
  await expect(page.getByTestId("rail")).toBeVisible();
}

function railLink(page: Page, name: RegExp | string) {
  return page.getByTestId("rail").getByRole("link", { name });
}

test.describe("role visibility", () => {
  test.skip(!LIVE, "Role visibility is opt-in; set INDUHUB_LIVE_E2E=1.");

  test("operator sees operational modules but no IAM, audit or tenant admin", async ({
    page,
  }) => {
    await loginAs(page, "e2e_operator", PASSWORD);
    for (const name of ["总览", "看板", "告警", "设备", "产品", "站点", "连接", "边缘", "资产", "分组"]) {
      await expect(railLink(page, new RegExp(`^${name}`))).toBeVisible();
    }
    await expect(railLink(page, /^系统$/)).toHaveCount(0);

    await page.goto("/devices");
    await expect(page.getByRole("button", { name: "注册设备" })).toBeVisible();

    await page.goto("/system/users");
    await expect(page).toHaveURL(/\/forbidden$/);
    await page.goto("/system/tenants");
    await expect(page).toHaveURL(/\/forbidden$/);
  });

  test("viewer sees read-only pages and no mutation buttons", async ({ page }) => {
    await loginAs(page, "e2e_viewer", PASSWORD);
    await expect(railLink(page, /^设备/)).toBeVisible();
    await expect(railLink(page, /^系统$/)).toHaveCount(0);

    await page.goto("/devices");
    await expect(page.getByRole("button", { name: "注册设备" })).toHaveCount(0);

    const firstRow = page.getByTestId("device-row").first();
    if ((await firstRow.count()) > 0) {
      await firstRow.click();
      await expect(page.getByRole("heading", { name: "设备详情", level: 1 })).toBeVisible();
      for (const name of ["编辑", "停用", "启用", "退役", "删除"]) {
        await expect(page.getByRole("button", { name, exact: true })).toHaveCount(0);
      }
    }

    await page.goto("/alarms");
    await expect(page.getByRole("button", { name: "确认", exact: true })).toHaveCount(0);
  });

  test("viewer sweep shows no create or edit controls on permitted pages", async ({
    page,
  }) => {
    await loginAs(page, "e2e_viewer", PASSWORD);
    const pages: { path: string; heading: string; buttons: string[] }[] = [
      { path: "/dashboards", heading: "看板", buttons: ["新建看板"] },
      { path: "/devices", heading: "设备", buttons: ["注册设备"] },
      { path: "/products", heading: "产品", buttons: ["新建产品"] },
      { path: "/sites", heading: "站点", buttons: ["新建站点"] },
      { path: "/connections", heading: "连接", buttons: ["注册驱动", "新建采集器"] },
      { path: "/edge", heading: "边缘", buttons: ["新建节点"] },
      { path: "/assets", heading: "资产", buttons: ["添加根资产"] },
      { path: "/groups", heading: "设备分组", buttons: ["新建分组"] },
    ];
    for (const item of pages) {
      await page.goto(item.path);
      await expect(
        page.getByRole("heading", { name: item.heading, level: 1 }),
      ).toBeVisible();
      for (const button of item.buttons) {
        await expect(page.getByRole("button", { name: button })).toHaveCount(0);
      }
    }
    await page.goto("/dashboards/1/edit");
    await expect(page).toHaveURL(/\/forbidden$/);
  });

  test("site operator only sees devices in the assigned site", async ({ page }) => {
    await loginAs(page, "e2e_siteop", PASSWORD);
    await page.goto("/devices");
    await expect(page.getByTestId("device-row").filter({ hasText: "E2E-SITE-A-DEV" })).toBeVisible();
    await expect(page.getByTestId("device-row").filter({ hasText: "E2E-SITE-B-DEV" })).toHaveCount(0);
  });

  test("platform admin sees tenants and platform audit only", async ({ page }) => {
    test.skip(!PLATFORM_USER || !PLATFORM_PASSWORD, "Platform credentials not configured.");
    await loginAs(page, PLATFORM_USER, PLATFORM_PASSWORD);
    await expect(page).toHaveURL(/\/admin\/tenants$/);
    await expect(railLink(page, /^租户$/)).toBeVisible();
    await expect(railLink(page, /^平台审计$/)).toBeVisible();
    await expect(railLink(page, /^总览$/)).toHaveCount(0);
    await expect(railLink(page, /^设备$/)).toHaveCount(0);

    await page.goto("/overview");
    await expect(page).toHaveURL(/\/admin\/tenants$/);
    await page.goto("/system/audit");
    await expect(page.getByRole("heading", { name: "审计", level: 1 })).toBeVisible();
  });
});
