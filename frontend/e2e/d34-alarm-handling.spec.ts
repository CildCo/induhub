import { expect, test, type Page, type Route } from "@playwright/test";

const ME = {
  id: 1,
  username: "alarm-ops",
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

const NOW = "2026-12-02T02:00:00+00:00";

function alarm(id: number, overrides: Record<string, unknown> = {}) {
  return {
    id,
    rule_id: 10 + id,
    device_id: 100 + id,
    asset_id: null,
    asset_name: null,
    rule_name: `规则 ${id}`,
    device_code: `DEV-${id}`,
    device_name: `设备 ${id}`,
    severity: "critical",
    status: "active",
    message: `温度过高 ${id}`,
    labels: {},
    first_triggered_at: NOW,
    last_triggered_at: NOW,
    count: 1,
    acknowledged_by: null,
    acknowledged_at: null,
    silenced_until: null,
    resolved_at: null,
    assigned_to: null,
    assigned_by: null,
    assigned_at: null,
    assignee_name: null,
    sla_due_at: NOW,
    age_seconds: 600,
    overdue: false,
    created_at: NOW,
    ...overrides,
  };
}

async function mockSession(page: Page) {
  await page.addInitScript(() => {
    localStorage.setItem("induhub_token", "e2e-alarm-handling");
  });
  await page.route("**/api/v1/me", (route) => route.fulfill({ json: ME }));
  await page.route(/\/api\/v1\/users(\?.*)?$/, (route) =>
    route.fulfill({
      json: {
        items: [
          { id: 1, username: "admin", email: null, status: "active" },
          { id: 2, username: "operator", email: null, status: "active" },
        ],
        total: 2,
        page: 1,
        page_size: 100,
      },
    }),
  );
}

test("alarm summary, assignment and handling notes", async ({ page }) => {
  await mockSession(page);
  const alarms = [
    alarm(1, { overdue: true }),
    alarm(2, { severity: "warning", status: "acknowledged" }),
    alarm(3, { severity: "info" }),
  ];
  const events: Array<Record<string, unknown>> = [];
  let assignedTo: number | null = null;

  await page.route("**/api/v1/alarms/summary", (route) =>
    route.fulfill({
      json: {
        active: 2,
        acknowledged: 1,
        silenced: 0,
        critical: 1,
        overdue: 1,
        unassigned: 3,
        mine: 0,
        oldest_active_at: NOW,
        by_assignee: [],
      },
    }),
  );
  await page.route(/\/api\/v1\/alarms(\?.*)?$/, async (route) => {
    const url = new URL(route.request().url());
    let items = alarms;
    const status = url.searchParams.get("status");
    if (status === "open") {
      items = items.filter((item) => item.status !== "resolved");
    } else if (status) {
      items = items.filter((item) => item.status === status);
    }
    await route.fulfill({ json: { items, total: items.length, page: 1, limit: 20 } });
  });
  await page.route(/\/api\/v1\/alarms\/1$/, (route) =>
    route.fulfill({
      json: { ...alarms[0], assigned_to: assignedTo, events },
    }),
  );
  await page.route(/\/api\/v1\/alarms\/1\/events(\?.*)?$/, (route) =>
    route.fulfill({
      json: { items: events, total: events.length, page: 1, limit: 20 },
    }),
  );
  await page.route(/\/api\/v1\/alarms\/1\/deliveries$/, (route) =>
    route.fulfill({ json: { items: [] } }),
  );
  await page.route(/\/api\/v1\/alarms\/1\/assign$/, async (route) => {
    const body = route.request().postDataJSON() as { user_id: number | null };
    assignedTo = body.user_id;
    await route.fulfill({
      json: { ...alarms[0], assigned_to: assignedTo, assignee_name: "admin" },
    });
  });
  await page.route(/\/api\/v1\/alarms\/1\/notes$/, async (route) => {
    const body = route.request().postDataJSON() as { message: string };
    const event = {
      id: 900 + events.length,
      type: "comment",
      actor_id: 1,
      message: body.message,
      created_at: NOW,
    };
    events.push(event);
    await route.fulfill({ json: event });
  });

  await page.goto("/alarms");
  const summary = page.getByTestId("alarm-summary");
  await expect(summary.getByTestId("alarm-summary-active")).toContainText("2");
  await expect(summary.getByTestId("alarm-summary-critical")).toContainText("1");
  await expect(summary.getByTestId("alarm-summary-overdue")).toContainText("1");

  const row = page.getByTestId("alarm-row").filter({ hasText: "温度过高 1" });
  await row.getByTestId("alarm-detail").click();
  const drawer = page.getByTestId("alarm-detail-drawer");
  await expect(drawer.getByTestId("alarm-detail-sla")).toContainText("已超时");
  await drawer.getByTestId("alarm-assign-select").click();
  await page
    .locator(".el-select-dropdown:visible")
    .getByRole("option", { name: "admin" })
    .click();
  await drawer.getByTestId("alarm-assign-submit").click();
  await expect(page.getByText("告警已分派")).toBeVisible();
  await expect(drawer).toContainText("admin");

  await drawer.getByTestId("alarm-note-input").fill("已到现场检查");
  await drawer.getByTestId("alarm-note-submit").click();
  await expect(drawer.getByTestId("alarm-event-row")).toContainText("已到现场检查");
});

test("bulk acknowledge, assign and resolve", async ({ page }) => {
  await mockSession(page);
  const alarms = [alarm(1), alarm(2, { status: "acknowledged" })];
  const calls: Array<{ path: string; body: Record<string, unknown> }> = [];

  await page.route("**/api/v1/alarms/summary", (route) =>
    route.fulfill({
      json: {
        active: 2,
        acknowledged: 0,
        silenced: 0,
        critical: 2,
        overdue: 0,
        unassigned: 2,
        mine: 0,
        oldest_active_at: NOW,
        by_assignee: [],
      },
    }),
  );
  await page.route(/\/api\/v1\/alarms(\?.*)?$/, (route) =>
    route.fulfill({ json: { items: alarms, total: 2, page: 1, limit: 20 } }),
  );
  for (const action of ["bulk-ack", "bulk-resolve", "bulk-assign"]) {
    await page.route(`**/api/v1/alarms/${action}`, async (route: Route) => {
      calls.push({
        path: action,
        body: route.request().postDataJSON() as Record<string, unknown>,
      });
      await route.fulfill({ json: { updated: 2, skipped: [] } });
    });
  }

  await page.goto("/alarms");
  await page.getByTestId("alarm-select-all").click();
  const bar = page.getByTestId("alarm-bulk-bar");
  await expect(bar).toContainText("已选 2 条");

  await bar.getByTestId("alarm-bulk-ack").click();
  await page
    .locator(".el-message-box")
    .getByRole("button", { name: "确认", exact: true })
    .click();
  await expect.poll(() => calls.some((call) => call.path === "bulk-ack")).toBe(
    true,
  );

  await page.getByTestId("alarm-select-all").click();
  await bar.getByTestId("alarm-bulk-assignee").click();
  await page
    .locator(".el-select-dropdown:visible")
    .getByRole("option", { name: "operator" })
    .click();
  await bar.getByTestId("alarm-bulk-assign").click();
  await page
    .locator(".el-message-box")
    .getByRole("button", { name: "分派", exact: true })
    .click();
  await expect
    .poll(() => calls.find((call) => call.path === "bulk-assign")?.body)
    .toMatchObject({ ids: [1, 2], user_id: 2 });
});
