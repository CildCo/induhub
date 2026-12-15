import { expect, test, type Page } from "@playwright/test";

const NOW = "2026-12-03T08:00:00.000Z";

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
    name: "Write PLC",
    config: { host: "127.0.0.1", port: 502 },
    runtime: "python",
    status: "running",
    device_code: "WRITE-PLC",
    collector_token_prefix: "oc_prefix",
    write_locked: false,
    deploy_revision: 2,
    deployed_at: NOW,
    last_test_ok: true,
    last_test_error: null,
    last_test_at: NOW,
    created_at: NOW,
  };
}

function tag() {
  return {
    id: 7,
    driver_instance_id: 1,
    name: "T01",
    comment: null,
    address: "HR:0",
    data_type: "uint16",
    cycle_ms: 1000,
    acquisition_mode: "cyclic",
    access: "readwrite",
    point_code: "T01",
    scale: 1,
    offset: 0,
    write_min: 0,
    write_max: 100,
    write_values: null,
    write_confirm: false,
    enabled: true,
    created_at: NOW,
  };
}

function write(status: string, readback: unknown, error: string | null = null) {
  return {
    id: 1,
    write_id: "wr_1",
    driver_instance_id: 1,
    tag_id: 7,
    point_code: "T01",
    address: "HR:0",
    data_type: "uint16",
    value: 42,
    status,
    confirm: false,
    requested_by: 1,
    requested_at: NOW,
    expires_at: NOW,
    readback,
    error,
    completed_at: status === "pending" ? null : NOW,
  };
}

test("write dialog submits and reports readback", async ({ page }) => {
  await login(page);
  let created = false;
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
      return json({ items: [tag()] });
    if (path === "/api/v1/driver-instances/1/diagnostics" && method === "GET")
      return json({
        instance: instance(),
        tags: 1,
        enabled_tags: 1,
        device_code: "WRITE-PLC",
        health: {
          id: 1,
          driver_instance_id: 1,
          status: "connected",
          last_error: null,
          metrics: { groups: [] },
          updated_at: NOW,
        },
        last_test_ok: true,
        last_test_error: null,
        last_test_at: NOW,
      });
    if (path === "/api/v1/driver-instances/1/writes" && method === "POST") {
      created = true;
      return json(write("pending", null), 201);
    }
    if (path === "/api/v1/driver-instances/1/writes" && method === "GET")
      return json({ items: [write(created ? "verified" : "pending", created ? 42 : null)] });
    return json({ items: [] });
  });

  await page.goto("/collectors");
  await page.getByTestId("collector-row").getByTestId("collector-tags").click();
  await page.getByTestId("tag-more").click();
  await page.getByTestId("tag-write").click();
  await page.getByTestId("tag-write-value").fill("42");
  await page.getByTestId("tag-write-submit").click();

  const result = page.getByTestId("tag-write-result");
  await expect(result).toContainText("回读一致");
  await expect(result).toContainText("42");
  expect(created).toBe(true);
});

test("deploy history can roll back an earlier revision", async ({ page }) => {
  await login(page);
  let rolledBack: number | null = null;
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
      return json({ items: [tag()] });
    if (path === "/api/v1/driver-instances/1/diagnostics" && method === "GET")
      return json({
        instance: instance(),
        tags: 1,
        enabled_tags: 1,
        device_code: "WRITE-PLC",
        health: {
          id: 1,
          driver_instance_id: 1,
          status: "connected",
          last_error: null,
          metrics: { groups: [] },
          updated_at: NOW,
        },
        last_test_ok: true,
        last_test_error: null,
        last_test_at: NOW,
      });
    if (path === "/api/v1/driver-instances/1/deploy/history")
      return json({
        items: [
          { id: 2, revision: 2, deployed_by: 1, deployed_at: NOW, rolled_back_from: null, tag_count: 1, config_keys: ["host"] },
          { id: 1, revision: 1, deployed_by: 1, deployed_at: NOW, rolled_back_from: null, tag_count: 1, config_keys: ["host"] },
        ],
      });
    if (path === "/api/v1/driver-instances/1/deploy/rollback" && method === "POST") {
      rolledBack = request.postDataJSON().revision;
      return json({ id: 1, deploy_revision: 3, status: "running", device_code: "WRITE-PLC", device_created: false, points_created: 0, tags: 1 });
    }
    return json({ items: [] });
  });

  await page.goto("/collectors");
  await page.getByTestId("collector-row").getByTestId("collector-tags").click();
  await page.getByTestId("collector-history-open").click();
  await expect(page.getByTestId("collector-history-table")).toContainText("v1");
  await page.getByTestId("collector-rollback-1").click();
  await page
    .getByRole("dialog", { name: "回滚部署" })
    .getByRole("button", { name: "回滚", exact: true })
    .click();
  await expect.poll(() => rolledBack).toBe(1);
});
