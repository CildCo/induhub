import { expect, test, type Page } from "@playwright/test";
import { openDeviceTab } from "./deviceTabs";

/**
 * Device data-flow timeline, fully mocked at the network boundary so the spec
 * does not need a seeded tenant or ingest pipeline.
 */

const ME = {
  id: 1,
  username: "timeline-e2e",
  email: null,
  status: "active",
  tenant_id: 1,
  tenant_code: "acme",
  tenant_name: "Acme",
  is_platform_admin: false,
  permissions: ["device.device.read", "device.telemetry.read"],
  scope: {
    site_ids: null,
    asset_ids: null,
    device_ids: null,
    group_ids: null,
  },
};

const DEVICE = {
  id: 7,
  code: "DEV-7",
  name: "数据流设备",
  product_id: 3,
  site_id: null,
  asset_id: null,
  lifecycle_status: "active",
  connectivity_status: "online",
  model_version_id: null,
};

const TIMELINE = [
  {
    time: "2026-11-25T04:00:00Z",
    kind: "alarm",
    title: "温度过高",
    detail: "critical/active",
    status: "active",
  },
  {
    time: "2026-11-25T03:00:00Z",
    kind: "command",
    title: "命令 reboot",
    detail: "failed: timeout",
    status: "failed",
  },
  {
    time: "2026-11-25T02:00:00Z",
    kind: "telemetry",
    title: "T01 = 23.5",
    detail: "2026-11-25T02:00:00+00:00",
    status: "ok",
  },
  {
    time: "2026-11-25T01:00:00Z",
    kind: "event",
    title: "overheat (warning)",
    detail: '{"temperature": 92.5}',
    status: "warning",
  },
];

const REFRESHED = {
  time: "2026-11-25T05:00:00Z",
  kind: "shadow",
  title: "影子更新",
  detail: "版本 v4",
  status: "ok",
};

async function mockSession(page: Page): Promise<void> {
  await page.addInitScript(() => {
    localStorage.setItem("induhub_token", "e2e-mocked-token");
  });
  await page.route("**/api/v1/me", (route) => route.fulfill({ json: ME }));
  await page.route(/\/api\/v1\/alarms(\?.*)?$/, (route) =>
    route.fulfill({ json: { items: [], total: 0, page: 1, limit: 1 } }),
  );
  await page.route(/\/api\/v1\/products$/, (route) =>
    route.fulfill({ json: { items: [] } }),
  );
  await page.route(/\/api\/v1\/sites$/, (route) =>
    route.fulfill({ json: { items: [] } }),
  );
  await page.route(/\/api\/v1\/devices\/7\/points$/, (route) =>
    route.fulfill({ json: { items: [] } }),
  );
  await page.route(/\/api\/v1\/devices\/7\/latest$/, (route) =>
    route.fulfill({ json: { items: [] } }),
  );
  await page.route(/\/api\/v1\/devices\/7$/, (route) =>
    route.fulfill({ json: DEVICE }),
  );
}

test("device data-flow timeline lists merged kinds newest first and refreshes", async ({
  page,
}) => {
  let timelineCalls = 0;
  await mockSession(page);
  await page.route(/\/api\/v1\/devices\/7\/timeline(\?.*)?$/, (route) => {
    timelineCalls += 1;
    const items = timelineCalls === 1 ? TIMELINE : [REFRESHED, ...TIMELINE];
    return route.fulfill({ json: { items } });
  });

  await page.goto("/devices/7");
  await openDeviceTab(page, "数据流");
  await expect(page).toHaveURL(/[?&]tab=timeline/);

  await expect(page.getByTestId("timeline-loading")).toHaveCount(0);
  const rows = page.getByTestId("timeline-item");
  await expect(rows).toHaveCount(4);

  // Newest first: alarm, command, telemetry, event.
  await expect(page.getByTestId("timeline-kind")).toHaveText([
    "告警",
    "命令",
    "遥测",
    "事件",
  ]);

  const alarmRow = rows.filter({ hasText: "温度过高" });
  await expect(alarmRow.getByTestId("timeline-status")).toContainText("active");
  await expect(alarmRow.getByTestId("timeline-detail")).toHaveText(
    "critical/active",
  );

  const commandRow = rows.filter({ hasText: "命令 reboot" });
  await expect(commandRow.getByTestId("timeline-status")).toContainText(
    "failed",
  );
  await expect(commandRow.getByTestId("timeline-detail")).toContainText(
    "timeout",
  );

  const telemetryRow = rows.filter({ hasText: "T01 = 23.5" });
  await expect(telemetryRow.getByTestId("timeline-status")).toContainText("ok");

  const eventRow = rows.filter({ hasText: "overheat (warning)" });
  await expect(eventRow.getByTestId("timeline-status")).toContainText(
    "warning",
  );

  expect(timelineCalls).toBe(1);

  await page.getByTestId("timeline-refresh").click();
  await expect(rows).toHaveCount(5);
  await expect(page.getByTestId("timeline-kind")).toHaveText([
    "影子",
    "告警",
    "命令",
    "遥测",
    "事件",
  ]);
  await expect(page.getByTestId("timeline-list")).toContainText("影子更新");
  expect(timelineCalls).toBe(2);
});
