import { expect, test, type Page } from "@playwright/test";

/**
 * Alarm detail notification deliveries, fully mocked at the network boundary
 * so the spec does not need a seeded tenant or a delivery worker.
 */

const ME = {
  id: 1,
  username: "alarms-e2e",
  email: null,
  status: "active",
  tenant_id: 1,
  tenant_code: "acme",
  tenant_name: "Acme",
  is_platform_admin: false,
  permissions: ["alarm.alarm.read", "alarm.alarm.write"],
  scope: {
    site_ids: null,
    asset_ids: null,
    device_ids: null,
    group_ids: null,
  },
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

const DELIVERIES = {
  items: [
    {
      id: 21,
      channel_id: 4,
      channel_name: "hook-ok",
      status: "sent",
      attempts: 1,
      last_error: null,
      next_attempt_at: "2026-11-25T02:00:00+00:00",
      sent_at: "2026-11-25T02:00:05+00:00",
      created_at: "2026-11-25T02:00:00+00:00",
    },
    {
      id: 22,
      channel_id: 5,
      channel_name: "hook-fail",
      status: "failed",
      attempts: 2,
      last_error: "HTTP 500",
      next_attempt_at: "2026-11-25T02:05:00+00:00",
      sent_at: null,
      created_at: "2026-11-25T02:01:00+00:00",
    },
  ],
};

async function mockSession(page: Page): Promise<void> {
  await page.addInitScript(() => {
    localStorage.setItem("induhub_token", "e2e-mocked-token");
  });
  await page.route("**/api/v1/me", (route) => route.fulfill({ json: ME }));
  await page.route(/\/api\/v1\/alarms(\?.*)?$/, (route) =>
    route.fulfill({
      json: { items: [ALARM], total: 1, page: 1, limit: 20 },
    }),
  );
  await page.route("**/api/v1/alarms/summary", (route) =>
    route.fulfill({
      json: {
        active: 1,
        acknowledged: 0,
        silenced: 0,
        critical: 1,
        overdue: 0,
        unassigned: 1,
        mine: 0,
        oldest_active_at: ALARM.first_triggered_at,
        by_assignee: [],
      },
    }),
  );
  await page.route(/\/api\/v1\/users(\?.*)?$/, (route) =>
    route.fulfill({ json: { items: [], total: 0, page: 1, page_size: 100 } }),
  );
  await page.route(/\/api\/v1\/alarms\/12$/, (route) =>
    route.fulfill({ json: { ...ALARM, events: [] } }),
  );
  await page.route(/\/api\/v1\/alarms\/12\/events(\?.*)?$/, (route) =>
    route.fulfill({
      json: { items: [], total: 0, page: 1, limit: 20 },
    }),
  );
  await page.route(/\/api\/v1\/alarms\/12\/deliveries$/, (route) =>
    route.fulfill({ json: DELIVERIES }),
  );
}

test("alarm detail shows sent and failed notification deliveries", async ({
  page,
}) => {
  await mockSession(page);
  await page.goto("/alarms");

  const alarmRow = page.getByTestId("alarm-row").filter({ hasText: "温度过高 90" });
  await expect(alarmRow).toBeVisible();
  await alarmRow.getByTestId("alarm-detail").click();

  const section = page.getByTestId("alarm-delivery-section");
  await expect(section).toBeVisible();
  await expect(section.getByRole("heading", { name: "通知投递" })).toBeVisible();
  await expect(section.getByTestId("alarm-delivery-loading")).toHaveCount(0);

  const rows = section.getByTestId("alarm-delivery-row");
  await expect(rows).toHaveCount(2);

  const sentRow = rows.filter({ hasText: "hook-ok" });
  await expect(sentRow.getByTestId("alarm-delivery-status")).toContainText(
    "已发送",
  );
  await expect(sentRow.getByTestId("alarm-delivery-attempts")).toHaveText("1");
  await expect(sentRow.getByTestId("alarm-delivery-sent")).not.toHaveText("—");

  const failedRow = rows.filter({ hasText: "hook-fail" });
  await expect(failedRow.getByTestId("alarm-delivery-status")).toContainText(
    "失败",
  );
  await expect(
    failedRow.getByTestId("alarm-delivery-last-error"),
  ).toContainText("HTTP 500");
});
