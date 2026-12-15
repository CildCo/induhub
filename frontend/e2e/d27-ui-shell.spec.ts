import { expect, test, type Page } from "@playwright/test";

/** Live UI shell acceptance for the asset-workspace layout. */

const LIVE = process.env.INDUHUB_LIVE_E2E === "1";
const ADMIN_USER = process.env.INDUHUB_ADMIN_USER ?? "admin";
const ADMIN_PASSWORD = process.env.INDUHUB_ADMIN_PASSWORD ?? "admin123";

async function login(page: Page) {
  await page.goto("/login");
  await page.evaluate(() => sessionStorage.clear());
  await page.reload();
  await page.getByPlaceholder("用户名").fill(ADMIN_USER);
  await page.getByPlaceholder("密码").fill(ADMIN_PASSWORD);
  await page.getByRole("button", { name: "登录" }).click();
  await expect(page.getByTestId("rail")).toBeVisible();
}

test.describe("UI shell live", () => {
  test.skip(!LIVE, "Shell acceptance is opt-in; set INDUHUB_LIVE_E2E=1.");

  test("sidebar groups, workspace tabs and mobile drawer", async ({ page }) => {
    await login(page);
    const rail = page.getByTestId("rail");
    await expect(rail.getByRole("link", { name: "设备", exact: true })).toBeVisible();
    await expect(rail.locator(".nav-group")).toHaveText(["运营", "资产", "接入", "系统"]);

    await page.goto("/devices");
    await expect(page.getByRole("heading", { name: "设备", level: 1 })).toBeVisible();
    const tabs = page.getByTestId("workspace-tabs");
    await expect(tabs).toContainText("总览");
    await expect(tabs).toContainText("设备");

    await tabs.getByRole("button", { name: "总览", exact: true }).click();
    await expect(page).toHaveURL(/\/overview$/);

    await tabs.getByRole("button", { name: "设备", exact: true }).click();
    await expect(page).toHaveURL(/\/devices$/);
    await tabs.getByRole("button", { name: "关闭 设备" }).click();
    await expect(tabs.getByRole("button", { name: "设备", exact: true })).toHaveCount(0);

    await page.setViewportSize({ width: 760, height: 900 });
    await expect(page.getByTestId("sidebar-toggle")).toBeVisible();
    await page.getByTestId("sidebar-toggle").click();
    await expect(page.getByTestId("rail")).toHaveClass(/is-open/);
    await page.locator(".sidebar-backdrop").click();
    await expect(page.getByTestId("rail")).not.toHaveClass(/is-open/);

    // No decorative English eyebrow survives the redesign on the main pages.
    for (const route of ["/overview", "/devices"]) {
      await page.goto(route);
      await page.waitForTimeout(500);
      await expect(page.locator(".eyebrow:visible")).toHaveCount(0);
    }

    const overflow = await page.evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      innerWidth: window.innerWidth,
    }));
    expect(overflow.scrollWidth).toBeLessThanOrEqual(overflow.innerWidth + 1);
  });
});
