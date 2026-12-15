import { expect, test, type Page } from "@playwright/test";

/**
 * Quota console, fully mocked at the network boundary so the suite does not
 * need a seeded tenant or platform-admin fixture.
 */

const TENANT_ME = {
  id: 1,
  username: "quota-e2e",
  email: null,
  status: "active",
  tenant_id: 1,
  tenant_code: "acme",
  tenant_name: "Acme",
  is_platform_admin: false,
  permissions: ["quota.quota.read"],
  scope: {
    site_ids: null,
    asset_ids: null,
    device_ids: null,
    group_ids: null,
  },
};

const PLATFORM_ME = {
  ...TENANT_ME,
  id: 2,
  username: "platform-e2e",
  tenant_id: null,
  tenant_code: null,
  tenant_name: null,
  is_platform_admin: true,
  permissions: ["*"],
};

async function mockSession(
  page: Page,
  me: Record<string, unknown> = TENANT_ME,
): Promise<void> {
  await page.addInitScript(() => {
    localStorage.setItem("induhub_token", "e2e-mocked-token");
  });
  await page.route("**/api/v1/me", (route) => route.fulfill({ json: me }));
  await page.route(/\/api\/v1\/alarms(\?.*)?$/, (route) =>
    route.fulfill({
      json: { items: [], total: 0, page: 1, page_size: 1 },
    }),
  );
}

test("quota page shows usage, limits and unlimited rows", async ({ page }) => {
  await mockSession(page);
  await page.route("**/api/v1/quota", (route) =>
    route.fulfill({
      json: {
        limits: {
          max_devices: 5,
          max_users: 0,
          max_dashboards: null,
          max_readings_per_day: null,
        },
        usage: {
          devices: 3,
          users: 0,
          dashboards: 7,
          readings_today: 1200,
        },
      },
    }),
  );

  await page.goto("/system/quota");
  await expect(
    page.getByRole("heading", { name: "配额与用量", level: 1 }),
  ).toBeVisible();

  const devices = page.getByTestId("quota-row-devices");
  await expect(devices).toContainText("设备");
  await expect(devices).toContainText("3");
  await expect(devices).toContainText("5");
  await expect(devices.getByRole("progressbar")).toHaveAttribute(
    "aria-valuenow",
    "3",
  );
  await expect(devices).not.toHaveClass(/is-danger/);

  // 0/0 is at the limit, which the console renders in the danger tone.
  const users = page.getByTestId("quota-row-users");
  await expect(users).toContainText("0");
  await expect(users).toHaveClass(/is-danger/);

  // A null limit reads as 不限 and has no determinate progress bar.
  const dashboards = page.getByTestId("quota-row-dashboards");
  await expect(dashboards).toContainText("7");
  await expect(dashboards).toContainText("不限");
  await expect(dashboards.getByRole("progressbar")).toHaveCount(0);

  await expect(page.getByTestId("quota-row-readings_today")).toContainText(
    "不限",
  );
});

test("tenant quota dialog loads limits and saves all four fields", async ({
  page,
}) => {
  // The tenant picker lives on the platform-only tenant page.
  await mockSession(page, PLATFORM_ME);

  await page.route("**/api/v1/tenants", (route) =>
    route.fulfill({
      json: {
        items: [
          { id: 7, code: "acme", name: "ACME", status: "active" },
        ],
      },
    }),
  );

  let putBody: Record<string, unknown> | null = null;
  await page.route("**/api/v1/platform/tenants/7/quota", async (route) => {
    const request = route.request();
    if (request.method() === "PUT") {
      putBody = request.postDataJSON() as Record<string, unknown>;
      await route.fulfill({ json: putBody });
      return;
    }
    await route.fulfill({
      json: {
        max_devices: 10,
        max_users: 20,
        max_dashboards: null,
        max_readings_per_day: 500,
      },
    });
  });

  await page.goto("/system/tenants");
  await expect(page.getByRole("heading", { name: "租户", level: 1 })).toBeVisible();

  const row = page.getByTestId("tenant-row").filter({ hasText: "ACME" });
  await row.getByTestId("tenant-quota-action").click();

  const dialog = page.getByRole("dialog", { name: "租户配额" });
  await expect(dialog).toBeVisible();
  await expect(dialog.getByPlaceholder("设备上限（留空为不限）")).toHaveValue(
    "10",
  );
  await expect(dialog.getByPlaceholder("用户上限（留空为不限）")).toHaveValue(
    "20",
  );
  await expect(dialog.getByPlaceholder("看板上限（留空为不限）")).toHaveValue("");
  await expect(
    dialog.getByPlaceholder("每日采集上限（留空为不限）"),
  ).toHaveValue("500");

  await dialog.getByPlaceholder("设备上限（留空为不限）").fill("12");
  await dialog.getByPlaceholder("用户上限（留空为不限）").fill("");
  await dialog.getByPlaceholder("看板上限（留空为不限）").fill("4");
  await dialog.getByPlaceholder("每日采集上限（留空为不限）").fill("600");
  await dialog.getByRole("button", { name: "保存" }).click();

  await expect.poll(() => putBody).not.toBeNull();
  expect(putBody).toEqual({
    max_devices: 12,
    max_users: null,
    max_dashboards: 4,
    max_readings_per_day: 600,
  });
  await expect(dialog).toBeHidden();
  await expect(page.getByText("已更新租户 ACME 的配额")).toBeVisible();
});
