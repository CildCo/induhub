import { expect, test, type Page } from "@playwright/test";

const NOW = "2026-12-03T09:00:00.000Z";

async function login(page: Page) {
  await page.goto("/login");
  await page.getByPlaceholder("用户名").fill("admin");
  await page.getByPlaceholder("密码").fill("admin123");
  await page.getByRole("button", { name: "登录" }).click();
  await expect(page).toHaveURL(/\/overview/);
}

function instance() {
  return {
    id: 1,
    driver_id: 1,
    site_id: null,
    edge_node_id: null,
    channel_id: null,
    name: "Diagnostics PLC",
    config: { host: "127.0.0.1", port: 502 },
    runtime: "python",
    status: "running",
    device_code: "DIAG-PLC",
    collector_token_prefix: "oc_prefix",
    write_locked: false,
    deploy_revision: 1,
    deployed_at: NOW,
    last_test_ok: true,
    last_test_error: null,
    last_test_at: NOW,
    created_at: NOW,
  };
}

const diagnostics = {
  instance: instance(),
  tags: 1,
  enabled_tags: 1,
  device_code: "DIAG-PLC",
  health: {
    id: 1,
    driver_instance_id: 1,
    status: "connected",
    last_error: null,
    metrics: {
      groups: [
        {
          cycle_ms: 1000,
          tags: 1,
          scans: 120,
          errors: 0,
          last_duration_ms: 8.4,
          last_success_at: NOW,
        },
      ],
      buffer: { depth: 0, bytes: 0, oldest_age_seconds: 0, dropped: 0 },
    },
    updated_at: NOW,
  },
  live: [
    {
      point_code: "T01",
      point_name: "T01",
      unit: "C",
      value: 21.5,
      quality: 0,
      device_ts: NOW,
      received_ts: NOW,
    },
  ],
  logs: [
    { id: 1, level: "info", message: "已加载配置 rev-1", created_at: NOW },
  ],
  last_test_ok: true,
  last_test_error: null,
  last_test_at: NOW,
};

test("collector diagnostics show live values, groups, buffer and logs", async ({
  page,
}) => {
  await login(page);
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const method = request.method();
    const json = (body: unknown, status = 200) =>
      route.fulfill({ status, json: body });

    if (path === "/api/v1/me")
      return json({
        id: 1,
        username: "admin",
        email: null,
        status: "active",
        tenant_id: 1,
        tenant_code: "default",
        tenant_name: "Default",
        is_platform_admin: false,
        permissions: ["*"],
        scope: { site_ids: null, asset_ids: null, device_ids: null, group_ids: null },
      });
    if (path === "/api/v1/collector-catalog") return json({ items: [] });
    if (path === "/api/v1/drivers") return json({ items: [] });
    if (path === "/api/v1/driver-channels") return json({ items: [] });
    if (path === "/api/v1/sites") return json({ items: [] });
    if (path === "/api/v1/driver-instances" && method === "GET")
      return json({ items: [instance()] });
    if (path === "/api/v1/driver-instances/1/tags" && method === "GET")
      return json({
        items: [
          {
            id: 7,
            driver_instance_id: 1,
            name: "T01",
            comment: null,
            address: "HR:0",
            data_type: "uint16",
            cycle_ms: 1000,
            acquisition_mode: "cyclic",
            access: "read",
            point_code: "T01",
            scale: 1,
            offset: 0,
            write_min: null,
            write_max: null,
            write_values: null,
            write_confirm: false,
            enabled: true,
            created_at: NOW,
          },
        ],
      });
    if (path === "/api/v1/driver-instances/1/diagnostics")
      return json(diagnostics);
    return json({ items: [] });
  });

  await page.goto("/collectors");
  await page.getByTestId("collector-row").getByTestId("collector-tags").click();
  await page.getByTestId("tab-diagnostics").click();
  await expect(page.getByTestId("collector-live")).toContainText("21.5");
  await expect(page.getByTestId("collector-groups")).toContainText("8.4");
  await expect(page.getByTestId("collector-buffer")).toContainText("缓冲条数");
  await expect(page.getByTestId("collector-logs")).toContainText("已加载配置");
});
