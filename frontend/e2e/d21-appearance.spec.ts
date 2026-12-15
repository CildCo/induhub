import { expect, test, type Page } from "@playwright/test";

/**
 * D21: global appearance, saved list views and the web app manifest.
 *
 * The control plane is mocked at the network boundary. Appearance is applied
 * to <html> and persisted in localStorage, so a reload proves persistence
 * without a backend.
 */

async function chooseSelect(page: Page, testId: string, label: string) {
  await page.getByTestId(testId).click();
  await page.locator(".el-select-dropdown__item:visible").filter({ hasText: label }).click();
}

const ME = {
  id: 1,
  username: "appearance-e2e",
  email: null,
  status: "active",
  tenant_id: 1,
  tenant_code: "acme",
  tenant_name: "Acme",
  is_platform_admin: false,
  permissions: [
    "overview.overview.read",
    "device.device.read",
    "device.device.write",
    "alarm.alarm.read",
    "alarm.alarm.write",
  ],
  scope: {
    site_ids: null,
    asset_ids: null,
    device_ids: null,
    group_ids: null,
  },
};

const PRODUCT = {
  id: 1,
  code: "PROD-1",
  name: "演示产品",
  category: null,
  thing_model: {},
  profile: {},
  auto_activate: true,
  current_model_version_id: null,
};

const SITE = { id: 1, code: "SITE-1", name: "一号站点", timezone: "Asia/Shanghai" };

const ACTIVE_DEVICE = {
  id: 1,
  code: "DEV-001",
  name: "一号设备",
  product_id: 1,
  site_id: 1,
  asset_id: null,
  lifecycle_status: "active",
  connectivity_status: "online",
  model_version_id: null,
};

const PRE_DEVICE = {
  id: 2,
  code: "DEV-002",
  name: "二号设备",
  product_id: 1,
  site_id: 1,
  asset_id: null,
  lifecycle_status: "pre_registered",
  connectivity_status: "offline",
  model_version_id: null,
};

const ALARM = {
  id: 12,
  rule_id: 3,
  device_id: 7,
  severity: "critical",
  status: "active",
  message: "温度过高 90",
  labels: { site: "plant-a" },
  first_triggered_at: "2026-11-25T02:00:00+00:00",
  last_triggered_at: "2026-11-25T02:05:00+00:00",
  count: 2,
  acknowledged_by: null,
  acknowledged_at: null,
  silenced_until: null,
  resolved_at: null,
  created_at: "2026-11-25T02:00:00+00:00",
};

interface MockHandles {
  alarmQueries: string[];
}

async function mockApp(page: Page): Promise<MockHandles> {
  const alarmQueries: string[] = [];

  await page.addInitScript(() => {
    localStorage.setItem("induhub_token", "e2e-mock-token");
  });

  await page.route("**/api/v1/**", (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;

    const json = (status: number, payload: unknown) =>
      route.fulfill({
        status,
        contentType: "application/json",
        body: JSON.stringify(payload),
      });
    const pageOf = <T>(items: T[]) => ({
      items,
      total: items.length,
      page: 1,
      page_size: 20,
      limit: 20,
    });

    if (path.endsWith("/api/v1/me")) return json(200, ME);
    if (path === "/api/v1/devices") {
      const lifecycle = url.searchParams.get("lifecycle_status");
      const query = (url.searchParams.get("q") ?? "").toLowerCase();
      const items = [ACTIVE_DEVICE, PRE_DEVICE].filter((device) => {
        if (lifecycle && device.lifecycle_status !== lifecycle) return false;
        if (!query) return true;
        return `${device.name} ${device.code}`.toLowerCase().includes(query);
      });
      return json(200, pageOf(items));
    }
    if (path === "/api/v1/products") return json(200, pageOf([PRODUCT]));
    if (path === "/api/v1/sites") return json(200, pageOf([SITE]));
    if (path === "/api/v1/alarms") {
      alarmQueries.push(url.search);
      return json(200, pageOf([ALARM]));
    }

    return json(200, pageOf([]));
  });

  return { alarmQueries };
}

test("control theme and compact density persist across reload", async ({
  page,
}) => {
  await mockApp(page);
  await page.goto("/devices");
  await expect(page.getByTestId("device-row")).toHaveCount(2);

  await page.getByTestId("appearance-toggle").click();
  await page.getByTestId("appearance-theme-control").click();
  await expect(page.locator("html")).toHaveClass(/theme-control/);
  await page.getByTestId("appearance-density-compact").click();
  await expect(page.locator("html")).toHaveClass(/density-compact/);

  expect(await page.evaluate(() => localStorage.getItem("induhub_theme"))).toBe(
    "control",
  );
  expect(
    await page.evaluate(() => localStorage.getItem("induhub_density")),
  ).toBe("compact");

  await page.reload();
  await expect(page.getByTestId("device-row")).toHaveCount(2);
  await expect(page.locator("html")).toHaveClass(/theme-control/);
  await expect(page.locator("html")).toHaveClass(/density-compact/);

  // Themes are exclusive; choosing light clears the control class.
  await page.getByTestId("appearance-toggle").click();
  await page.getByTestId("appearance-theme-light").click();
  await expect(page.locator("html")).not.toHaveClass(/theme-control/);
});

test("device saved view persists filters across reload", async ({ page }) => {
  await mockApp(page);
  await page.goto("/devices");
  await expect(page.getByTestId("device-row")).toHaveCount(2);
  await page.getByRole("button", { name: "高级筛选" }).click();

  await page.getByTestId("filter-lifecycle").click();
  await page.getByRole("option", { name: "在用", exact: true }).click();
  await expect(page.getByTestId("device-row")).toHaveCount(1);

  await page.getByTestId("filter-tag-key").fill("line");
  await page.getByTestId("filter-tag-value").fill("A");
  const tagRequest = page.waitForRequest(
    (request) =>
      request.url().includes("/api/v1/devices") &&
      request.url().includes("tag_key=line"),
  );
  await page.getByTestId("tag-query").click();
  await tagRequest;

  await page.getByTestId("device-view-name").fill("在用主线");
  await page.getByTestId("device-view-save").click();
  await expect(page.getByTestId("device-view-select")).toContainText("在用主线");

  await page.getByRole("button", { name: "清除筛选" }).click();
  await expect(page.getByTestId("filter-tag-key")).toHaveValue("");
  await expect(page.getByTestId("filter-tag-value")).toHaveValue("");
  await expect(page.getByTestId("device-row")).toHaveCount(2);

  await page.reload();
  await expect(page.getByTestId("device-row")).toHaveCount(2);
  await page.getByRole("button", { name: "高级筛选" }).click();

  await page.getByTestId("device-view-select").click();
  await page.getByRole("option", { name: "在用主线", exact: true }).click();
  await expect(page.getByTestId("filter-tag-key")).toHaveValue("line");
  await expect(page.getByTestId("filter-tag-value")).toHaveValue("A");
  await expect(page.getByTestId("filter-lifecycle")).toContainText("在用");
  await expect(page.getByTestId("device-row")).toHaveCount(1);
});

test("alarm saved view persists filters across reload", async ({ page }) => {
  const mock = await mockApp(page);
  await page.goto("/alarms");
  await expect(page.getByTestId("alarm-row")).toHaveCount(1);

  await chooseSelect(page, "alarm-filter-status", "活动");
  await chooseSelect(page, "alarm-filter-severity", "严重");
  await page.getByTestId("alarm-filter-device").fill("7");
  await page.getByRole("button", { name: "筛选", exact: true }).click();
  await expect
    .poll(() => mock.alarmQueries.some((query) => query.includes("device_id=7")))
    .toBe(true);

  await page.getByTestId("alarm-view-name").fill("严重活动告警");
  await page.getByTestId("alarm-view-save").click();
  await expect(page.getByTestId("alarm-view-select")).toContainText("严重活动告警");

  await chooseSelect(page, "alarm-filter-status", "全部状态");
  await chooseSelect(page, "alarm-filter-severity", "全部级别");
  await page.getByTestId("alarm-filter-device").fill("");
  await page.getByTestId("alarm-refresh").click();

  await page.reload();
  await expect(page.getByTestId("alarm-row")).toHaveCount(1);

  const applyRequest = page.waitForRequest(
    (request) =>
      request.url().includes("/api/v1/alarms") &&
      request.url().includes("device_id=7"),
  );
  await chooseSelect(page, "alarm-view-select", "严重活动告警");
  await applyRequest;

  await expect(page.getByTestId("alarm-filter-status")).toContainText("活动");
  await expect(page.getByTestId("alarm-filter-severity")).toContainText("严重");
  await expect(page.getByTestId("alarm-filter-device")).toHaveValue("7");
});
