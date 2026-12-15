import { expect, test, type Page } from "@playwright/test";

/**
 * Live role/acceptance data setup, entirely through the UI.
 *
 * Creates two sites, three roles and three users, then assigns roles with the
 * right data scopes. Idempotent: existing rows are left alone. The visibility
 * and closed-loop specs consume this data.
 *
 *   INDUHUB_LIVE_E2E=1 INDUHUB_WEB_URL=... npx playwright test e2e/d10-role-setup.spec.ts
 */

const LIVE = process.env.INDUHUB_LIVE_E2E === "1";
const ADMIN_USER = process.env.INDUHUB_ADMIN_USER ?? "admin";
const ADMIN_PASSWORD = process.env.INDUHUB_ADMIN_PASSWORD ?? "admin123";

const SITE_A = { code: "E2E-SITE-A", name: "E2E 站点 A" };
const SITE_B = { code: "E2E-SITE-B", name: "E2E 站点 B" };

const OPERATOR_PERMISSIONS = [
  "overview.overview.read",
  "dashboard.dashboard.read",
  "alarm.alarm.read",
  "alarm.alarm.write",
  "device.device.read",
  "device.device.write",
  "device.point.read",
  "device.point.write",
  "device.telemetry.read",
  "device.event.read",
  "device.command.read",
  "device.command.write",
  "device.tag.read",
  "device.tag.write",
  "product.product.read",
  "site.site.read",
  "site.asset.read",
  "device.group.read",
  "driver.driver.read",
  "edge.node.read",
  "edge.task.read",
];

const VIEWER_PERMISSIONS = OPERATOR_PERMISSIONS.filter(
  (permission) =>
    permission.endsWith(".read") && !permission.endsWith(".write"),
);

const ROLES = [
  { code: "e2e_operator", name: "E2E 运维员", permissions: OPERATOR_PERMISSIONS },
  { code: "e2e_viewer", name: "E2E 只读员", permissions: VIEWER_PERMISSIONS },
  { code: "e2e_site_operator", name: "E2E 站点运维员", permissions: OPERATOR_PERMISSIONS },
];

const USERS = [
  { username: "e2e_operator", password: "E2ePassw0rd!", role: "e2e_operator", site: null },
  { username: "e2e_viewer", password: "E2ePassw0rd!", role: "e2e_viewer", site: null },
  { username: "e2e_siteop", password: "E2ePassw0rd!", role: "e2e_site_operator", site: SITE_A.name },
];

async function login(page: Page, username = ADMIN_USER, password = ADMIN_PASSWORD) {
  await page.goto("/login");
  await page.getByPlaceholder("用户名").fill(username);
  await page.getByPlaceholder("密码").fill(password);
  await page.getByRole("button", { name: "登录" }).click();
  await expect(page.locator('[data-testid="rail"]')).toBeVisible();
}

async function ensureSite(page: Page, site: { code: string; name: string }) {
  await page.goto("/sites");
  await page.getByTestId("site-search").fill(site.code);
  await page.waitForTimeout(500);
  if ((await page.getByTestId("site-row").filter({ hasText: site.code }).count()) > 0) {
    return;
  }
  await page.getByRole("button", { name: "新建站点" }).click();
  const dialog = page.getByRole("dialog").filter({ hasText: "新建站点" });
  await dialog.getByPlaceholder("编码").fill(site.code);
  await dialog.getByPlaceholder("名称").fill(site.name);
  await dialog.getByPlaceholder("时区").fill("Asia/Shanghai");
  await dialog.getByRole("button", { name: "保存" }).click();
  await expect(page.getByTestId("site-row").filter({ hasText: site.code })).toBeVisible();
}

async function ensureProduct(page: Page) {
  await page.goto("/products");
  await page.waitForTimeout(900);
  if ((await page.getByTestId("product-row").filter({ hasText: "E2E-ACCEPT-P" }).count()) > 0) {
    return;
  }
  await page.getByRole("button", { name: "新建产品" }).click();
  const dialog = page.getByRole("dialog").filter({ hasText: "新建产品" });
  await dialog.getByPlaceholder("编码").fill("E2E-ACCEPT-P");
  await dialog.getByPlaceholder("名称").fill("E2E 验收产品");
  await dialog.getByRole("button", { name: "保存" }).click();
  await expect(page.getByTestId("product-row").filter({ hasText: "E2E-ACCEPT-P" })).toBeVisible();
}

async function ensureDevice(
  page: Page,
  device: { code: string; name: string; site: string },
) {
  await page.goto("/devices");
  await page.waitForTimeout(1200);
  if ((await page.getByTestId("device-row").filter({ hasText: device.code }).count()) > 0) {
    return;
  }
  await page.getByRole("button", { name: "注册设备" }).click();
  const dialog = page.getByRole("dialog").filter({ hasText: "注册设备" });
  await dialog.getByPlaceholder("编码").fill(device.code);
  await dialog.getByPlaceholder("名称").fill(device.name);
  await dialog.locator(".el-select").nth(0).click();
  await page.locator(".el-select-dropdown__item:visible", { hasText: "E2E 验收产品" }).first().click();
  await dialog.locator(".el-select").nth(1).click();
  await page.locator(".el-select-dropdown__item:visible", { hasText: device.site }).first().click();
  await dialog.getByRole("button", { name: "保存" }).click();
  await expect(page.getByTestId("device-row").filter({ hasText: device.code })).toBeVisible();
}

/** Accumulated acceptance data can exceed the default page size. */
async function showAllRows(page: Page): Promise<void> {
  const sizeSelect = page.getByLabel("每页条数");
  if ((await sizeSelect.count()) === 0) return;
  await sizeSelect.selectOption("100");
  await page.waitForTimeout(400);
}

async function ensureRole(page: Page, role: (typeof ROLES)[number]) {
  await page.goto("/system/roles");
  await page.waitForTimeout(900);
  await showAllRows(page);
  if ((await page.getByTestId("role-row").filter({ hasText: role.code }).count()) > 0) {
    return;
  }
  await page.getByRole("button", { name: "新建角色" }).click();
  const dialog = page.getByRole("dialog").filter({ hasText: "新建角色" });
  await dialog.getByPlaceholder("编码").fill(role.code);
  await dialog.getByPlaceholder("名称").fill(role.name);
  for (const permission of role.permissions) {
    await dialog.getByRole("checkbox", { name: permission, exact: true }).check();
  }
  await dialog.getByRole("button", { name: "保存" }).click();
  await expect(page.getByTestId("role-row").filter({ hasText: role.code })).toBeVisible();
}

async function ensureUser(page: Page, user: (typeof USERS)[number]) {
  await page.goto("/system/users");
  await page.waitForTimeout(900);
  await showAllRows(page);
  if ((await page.getByTestId("user-row").filter({ hasText: user.username }).count()) > 0) {
    return;
  }
  await page.getByRole("button", { name: "新建用户" }).click();
  const dialog = page.getByRole("dialog").filter({ hasText: "新建用户" });
  await dialog.getByPlaceholder("用户名").fill(user.username);
  await dialog.getByPlaceholder("密码").fill(user.password);
  await dialog.getByRole("button", { name: "保存" }).click();
  await expect(page.getByTestId("user-row").filter({ hasText: user.username })).toBeVisible();
}

async function assignRole(page: Page, user: (typeof USERS)[number]) {
  await page.goto("/system/users");
  const row = page.getByTestId("user-row").filter({ hasText: user.username });
  await row.getByRole("button", { name: `为 ${user.username} 分配角色` }).click();
  const dialog = page.getByRole("dialog").filter({ hasText: "分配角色" });
  await dialog.getByLabel("角色").click();
  await page.getByRole("option", { name: new RegExp(user.role) }).click();
  if (user.site) {
    await dialog.getByLabel("授权范围类型").selectOption({ label: "站点" });
    await dialog.getByLabel("授权对象").selectOption({ label: `${SITE_A.code} · ${user.site}` });
  }
  await dialog.getByRole("button", { name: "分配角色" }).click();
  await expect(dialog).toBeHidden();
}

test.describe("role acceptance data", () => {
  test.skip(!LIVE, "Role setup is opt-in; set INDUHUB_LIVE_E2E=1.");

  test("roles, users and sites exist", async ({ page }) => {
    test.setTimeout(300_000);
    await login(page);

    await ensureSite(page, SITE_A);
    await ensureSite(page, SITE_B);
    for (const role of ROLES) await ensureRole(page, role);
    for (const user of USERS) await ensureUser(page, user);
    for (const user of USERS) await assignRole(page, user);
    await ensureProduct(page);
    await ensureDevice(page, {
      code: "E2E-SITE-A-DEV",
      name: "E2E 站点 A 设备",
      site: SITE_A.name,
    });
    await ensureDevice(page, {
      code: "E2E-SITE-B-DEV",
      name: "E2E 站点 B 设备",
      site: SITE_B.name,
    });
  });
});
