import { expect, test, type Page } from "@playwright/test";

/** Live P3 dashboard authoring: create, undo/redo, settings, theme, preview. */

const LIVE = process.env.INDUHUB_LIVE_E2E === "1";
const ADMIN_USER = process.env.INDUHUB_ADMIN_USER ?? "admin";
const ADMIN_PASSWORD = process.env.INDUHUB_ADMIN_PASSWORD ?? "admin123";

async function login(page: Page) {
  await page.goto("/login");
  await page.evaluate(() => localStorage.clear());
  await page.reload();
  await page.getByPlaceholder("用户名").fill(ADMIN_USER);
  await page.getByPlaceholder("密码").fill(ADMIN_PASSWORD);
  await page.getByRole("button", { name: "登录" }).click();
  await expect(page.getByTestId("rail")).toBeVisible();
}

test.describe("P3 dashboard live", () => {
  test.skip(!LIVE, "P3 dashboard acceptance is opt-in; set INDUHUB_LIVE_E2E=1.");

  test("create dashboard, undo/redo, control-room settings and preview", async ({ page }) => {
    test.setTimeout(180_000);
    await login(page);
    const suffix = Date.now();
    const code = `E2E-P3-DASH-${suffix}`;
    const name = `E2E P3 看板 ${suffix}`;

    await page.goto("/dashboards");
    await page.getByTestId("dashboard-create-open").click();
    const dialog = page.getByRole("dialog").filter({ hasText: "新建看板" });
    await dialog.getByLabel("名称").fill(name);
    await dialog.getByLabel("编码").fill(code);
    await dialog.getByRole("button", { name: "保存" }).click();
    await expect(page.getByTestId("dashboard-card").filter({ hasText: code })).toBeVisible();

    await page
      .getByTestId("dashboard-card")
      .filter({ hasText: code })
      .getByTestId("dashboard-edit")
      .click();
    await expect(page.getByTestId("dashboard-editor")).toBeVisible();

    await page.getByTestId("palette-text").click();
    await expect(page.getByTestId("canvas-widget")).toHaveCount(1);
    await page.getByTestId("editor-undo").click();
    await expect(page.getByTestId("canvas-widget")).toHaveCount(0);
    await page.getByTestId("editor-redo").click();
    await expect(page.getByTestId("canvas-widget")).toHaveCount(1);

    await page.getByTestId("editor-settings").click();
    const settings = page.getByTestId("editor-settings-dialog");
    await settings.getByTestId("settings-range").click();
    await page.locator(".el-select-dropdown__item:visible", { hasText: "最近 7 天" }).first().click();
    await settings.getByTestId("settings-theme").click();
    await page.locator(".el-select-dropdown__item:visible", { hasText: "控制室" }).first().click();
    await settings.getByTestId("settings-mode").click();
    await page.locator(".el-select-dropdown__item:visible", { hasText: "自由组态" }).first().click();
    await settings.getByTestId("settings-close").click();

    await page.getByTestId("dashboard-save").click();
    await expect(page.getByTestId("editor-saved")).toBeVisible();

    await page.getByTestId("editor-preview").click();
    await expect(page).toHaveURL(new RegExp(`/dashboards/\\d+$`));
    await expect(page.getByTestId("stage-widget")).toHaveCount(1);
    await expect(page.getByTestId("dashboard-stage")).toHaveClass(/theme-control/);

    // Cleanup through the UI.
    await page.goto("/dashboards");
    const card = page.getByTestId("dashboard-card").filter({ hasText: code });
    await card.getByTestId("dashboard-more").click();
    await page.locator(".el-dropdown-menu:visible").getByTestId("dashboard-delete").click();
    const confirm = page.locator(".el-message-box");
    await confirm.getByRole("button", { name: "删除", exact: true }).click();
    await expect(page.getByTestId("dashboard-card").filter({ hasText: code })).toHaveCount(0);
  });
});
