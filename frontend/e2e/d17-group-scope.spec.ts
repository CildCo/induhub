import { expect, test, type Page } from "@playwright/test";

/** Live site-scope check for device group names and members. */

const LIVE = process.env.INDUHUB_LIVE_E2E === "1";
const ADMIN_USER = process.env.INDUHUB_ADMIN_USER ?? "admin";
const ADMIN_PASSWORD = process.env.INDUHUB_ADMIN_PASSWORD ?? "admin123";
const SITEOP = "e2e_siteop";
const PASSWORD = "E2ePassw0rd!";
const GROUP_A = { code: "E2E-SCOPE-G-A", name: "E2E 站点A分组" };
const GROUP_B = { code: "E2E-SCOPE-G-B", name: "E2E 站点B分组" };
const DEVICE_A_NAME = "E2E 站点 A 设备";
const DEVICE_B_NAME = "E2E 站点 B 设备";

async function loginAs(page: Page, username: string, password: string) {
  await page.goto("/login");
  await page.evaluate(() => localStorage.clear());
  await page.reload();
  await page.getByPlaceholder("用户名").fill(username);
  await page.getByPlaceholder("密码").fill(password);
  await page.getByRole("button", { name: "登录" }).click();
  await expect(page.getByTestId("rail")).toBeVisible();
}

async function ensureGroup(page: Page, group: { code: string; name: string }) {
  await page.waitForTimeout(900);
  if ((await page.getByTestId("group-row").filter({ hasText: group.code }).count()) > 0) {
    return;
  }
  await page.getByRole("button", { name: "新建分组" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByPlaceholder("编码").fill(group.code);
  await dialog.getByPlaceholder("名称").fill(group.name);
  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  await page.waitForTimeout(500);
  if (await dialog.isVisible().catch(() => false)) {
    await dialog.getByRole("button", { name: "取消" }).click();
  }
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByTestId("group-row").filter({ hasText: group.code })).toBeVisible();
}

async function addMember(page: Page, groupCode: string, deviceCode: string) {
  const row = page.getByTestId("group-row").filter({ hasText: groupCode });
  await row.getByRole("button", { name: "查看成员" }).click();
  const members = page.getByTestId("members-card");
  await expect(members).toBeVisible();
  await page.waitForTimeout(900);
  if ((await members.getByTestId("member-row").filter({ hasText: deviceCode }).count()) > 0) {
    return;
  }
  await members.getByRole("button", { name: "添加成员" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.locator(".el-select").click();
  await dialog.getByRole("combobox").fill(deviceCode);
  await page.waitForTimeout(500);
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Enter");
  await dialog.getByRole("button", { name: "添加", exact: true }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(members.getByTestId("member-row").filter({ hasText: deviceCode })).toBeVisible();
}

test.describe("site scope groups", () => {
  test.skip(!LIVE, "Site-scope group acceptance is opt-in; set INDUHUB_LIVE_E2E=1.");

  test("site operator only sees groups with visible members", async ({ page }) => {
    test.setTimeout(180_000);
    await loginAs(page, ADMIN_USER, ADMIN_PASSWORD);
    await page.goto("/groups");
    await ensureGroup(page, GROUP_A);
    await addMember(page, GROUP_A.code, "E2E-SITE-A-DEV");
    await ensureGroup(page, GROUP_B);
    await addMember(page, GROUP_B.code, "E2E-SITE-B-DEV");

    await loginAs(page, SITEOP, PASSWORD);
    await page.goto("/groups");
    await expect(page.getByTestId("group-row").filter({ hasText: GROUP_A.code })).toBeVisible();
    await expect(page.getByTestId("group-row").filter({ hasText: GROUP_B.code })).toHaveCount(0);
  });
});
