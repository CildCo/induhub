import { expect, test, type Page } from "@playwright/test";

const NOW = new Date().toISOString();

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
    name: "E2E PLC",
    config: {
      host: "127.0.0.1",
      port: 502,
      unit_id: 1,
      device_code: "E2E-PLC",
    },
    status: "running",
    device_code: "E2E-PLC",
    deploy_revision: 1,
    deployed_at: NOW,
    last_test_ok: true,
    last_test_error: null,
    last_test_at: NOW,
    created_at: NOW,
  };
}

function tag(id: number, name: string, address: string) {
  return {
    id,
    driver_instance_id: 1,
    name,
    comment: null,
    address,
    data_type: "uint16",
    cycle_ms: 1000,
    acquisition_mode: "cyclic",
    access: "read",
    point_code: name,
    scale: 1,
    offset: 0,
    enabled: true,
    created_at: NOW,
  };
}

test("collector diagnostics, preview, scan and bulk delete", async ({ page }) => {
  test.setTimeout(60_000);
  await login(page);

  const state = {
    tags: [
      tag(1, "T01", "HR:0"),
      tag(2, "T02", "HR:0"),
      tag(3, "T03", "HR:1"),
    ],
    deployed: false,
    deleted: 0,
    created: 0,
    traceEnabled: false,
    traceEvents: [] as Array<Record<string, unknown>>,
  };

  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    const method = request.method();
    const json = (body: unknown, status = 200) =>
      route.fulfill({ status, json: body });

    if (
      (path === "/api/v1/collector-catalog" && method === "GET") ||
      (path === "/api/v1/collector-catalog/ensure" && method === "POST")
    ) {
      return json({
        items: [
          {
            id: 1,
            code: "modbus-tcp",
            name: "Modbus TCP",
            version: "1.0.0",
            protocol: "modbus-tcp",
            manifest: {},
          },
        ],
      });
    }
    if (path === "/api/v1/driver-instances" && method === "GET") {
      return json({ items: [instance()] });
    }
    if (path === "/api/v1/driver-instances/1/tags") {
      if (method === "GET") return json({ items: state.tags });
      if (method === "POST") {
        const body = request.postDataJSON();
        state.created += 1;
        state.tags.push(tag(100 + state.created, body.name, body.address));
        return json(state.tags[state.tags.length - 1], 201);
      }
    }
    if (path === "/api/v1/driver-instances/1/tags/bulk-delete") {
      const ids = (request.postDataJSON().ids as number[]) ?? [];
      state.tags = state.tags.filter((item) => !ids.includes(item.id));
      state.deleted = ids.length;
      return json({ deleted: ids.length });
    }
    if (path === "/api/v1/driver-instances/1/diagnostics") {
      return json({
        instance: instance(),
        tags: state.tags.length,
        enabled_tags: state.tags.length,
        device_code: "E2E-PLC",
        health: null,
        last_test_ok: true,
        last_test_error: null,
        last_test_at: NOW,
      });
    }
    if (path === "/api/v1/driver-instances/1/test") {
      return json({
        ok: false,
        message: "Modbus 异常码 2",
        tested_at: NOW,
        checks: [
          { key: "tcp", label: "TCP 连通", status: "pass", message: "127.0.0.1:502 可连接" },
          { key: "protocol", label: "协议读取", status: "fail", message: "Modbus 异常码 2" },
        ],
      });
    }
    if (path === "/api/v1/driver-instances/1/trace") {
      if (method === "GET") {
        return json({
          enabled: state.traceEnabled,
          retention_minutes: 60,
          items: state.traceEvents,
        });
      }
      if (method === "PUT") {
        state.traceEnabled = Boolean(request.postDataJSON().enabled);
        if (state.traceEnabled && state.traceEvents.length === 0) {
          state.traceEvents.push({
            id: 1,
            direction: "up",
            kind: "reading",
            payload: { point_code: "T01", value: 42.5, raw: { register: 0 } },
            created_at: NOW,
          });
        }
        return json({ enabled: state.traceEnabled });
      }
      if (method === "DELETE") {
        state.traceEvents = [];
        return route.fulfill({ status: 204, body: "" });
      }
    }
    if (path === "/api/v1/driver-instances/1/deploy/diff" && method === "GET") {
      return json({
        has_snapshot: true,
        baseline_revision: 1,
        baseline_deployed_at: NOW,
        current_tags: state.tags.length,
        config_changes: [{ key: "port", before: 502, after: 1502 }],
        added: [tag(4, "T04", "HR:2")],
        removed: [tag(5, "OLD", "HR:9")],
        changed: [
          {
            id: 1,
            name: "T01",
            fields: [{ field: "cycle_ms", before: 1000, after: 5000 }],
          },
        ],
      });
    }
    if (path === "/api/v1/driver-instances/1/deploy/preview") {
      return json({
        ok: true,
        errors: [],
        warnings: ["地址 HR:0 被多个标签使用：T01, T02"],
        enabled_tags: state.tags.length,
        disabled_tags: 0,
        points_created: state.tags.length,
        points_reused: 0,
        device_code: "E2E-PLC",
        device_created: true,
        duplicate_addresses: ["HR:0"],
      });
    }
    if (path === "/api/v1/driver-instances/1/deploy") {
      state.deployed = true;
      return json({
        id: 1,
        deploy_revision: 2,
        status: "running",
        device_code: "E2E-PLC",
        device_created: false,
        points_created: state.tags.length,
        tags: state.tags.length,
      });
    }
    if (path === "/api/v1/driver-instances/1/discover") {
      return json({
        protocol: "modbus-tcp",
        supported: true,
        points: [
          { address: 0, value: 11, label: "HR:0" },
          { address: 1, value: 22, label: "HR:1" },
          { address: 2, value: 33, label: "HR:2" },
        ],
        error: null,
      });
    }
    if (path === "/api/v1/collectors" && method === "GET") {
      return json({ items: [] });
    }
    return route.continue();
  });

  await page.route(
    "**/api/v1/driver-instances/1/deploy",
    (route) => {
      state.deployed = true;
      return route.fulfill({
        json: {
          id: 1,
          deploy_revision: 2,
          status: "running",
          device_code: "E2E-PLC",
          device_created: false,
          points_created: state.tags.length,
          tags: state.tags.length,
        },
      });
    },
  );

  await page.goto("/collectors");
  const row = page.getByTestId("collector-row").filter({ hasText: "E2E PLC" });
  await expect(row).toBeVisible();
  await row.getByTestId("collector-tags").click();

  await expect(page.getByTestId("tag-duplicate-warning")).toContainText("HR:0");

  // Deployment diff against the stored baseline.
  await page.getByTestId("collector-diff-open").click();
  const diffDrawer = page.getByTestId("collector-deploy-diff");
  await expect(diffDrawer).toContainText("基线 v1");
  await expect(diffDrawer).toContainText("T04");
  await expect(diffDrawer).toContainText("T01");
  await expect(diffDrawer).toContainText("5000");
  await expect(diffDrawer).toContainText("1502");
  await diffDrawer.getByRole("button", { name: "关闭" }).click();

  // Trace drawer toggles, lists and clears events.
  await page.getByTestId("collector-trace-open").click();
  const traceDrawer = page.getByTestId("collector-trace-drawer");
  await expect(traceDrawer).toContainText("追踪未开启");
  await page.getByTestId("trace-toggle").click();
  await expect(page.getByTestId("trace-event")).toHaveCount(1);
  await expect(traceDrawer).toContainText("T01");
  await traceDrawer.getByRole("button", { name: "清空" }).click();
  const traceConfirm = page.locator(".el-message-box");
  await traceConfirm.getByRole("button", { name: "清空", exact: true }).click();
  await expect(page.getByTestId("trace-event")).toHaveCount(0);
  await traceDrawer.getByRole("button", { name: "关闭" }).click();

  // Structured test checks.
  await page.getByTestId("collector-more").first().click();
  await page.getByTestId("collector-test").click();
  const testDrawer = page.getByTestId("collector-test-drawer");
  await expect(testDrawer).toBeVisible();
  await expect(testDrawer).toContainText("TCP 连通");
  await expect(testDrawer).toContainText("协议读取");
  await expect(testDrawer).toContainText("测试未通过");
  await testDrawer.getByRole("button", { name: "关闭" }).click();

  // Deploy preview then confirm.
  await page.getByTestId("collector-deploy").click();
  const preview = page.getByTestId("collector-deploy-preview");
  await expect(preview).toBeVisible();
  await expect(preview).toContainText("新点位");
  await expect(preview).toContainText("3");
  await expect(page.getByTestId("collector-deploy-confirm")).toBeEnabled();
  const deployRequest = page.waitForRequest(
    (request) =>
      request.method() === "POST" &&
      new URL(request.url()).pathname === "/api/v1/driver-instances/1/deploy",
    { timeout: 5000 },
  );
  const deployResponse = page.waitForResponse(
    (response) =>
      response.request().method() === "POST" &&
      new URL(response.url()).pathname === "/api/v1/driver-instances/1/deploy",
  );
  await page.getByTestId("collector-deploy-confirm").click();
  await deployResponse;
  await deployRequest;
  expect(state.deployed).toBe(true);
  await expect(preview).toBeHidden();

  // Modbus scan and import.
  await page.getByTestId("tag-scan-open").click();
  const scan = page.getByTestId("collector-scan-drawer");
  await expect(scan).toBeVisible();
  await page.getByTestId("collector-scan-run").click();
  await expect(page.getByTestId("scan-point-row")).toHaveCount(3);
  await page.getByTestId("collector-scan-import").click();
  await expect(page.getByTestId("tag-row")).toHaveCount(6);
  expect(state.created).toBe(3);

  await scan.getByRole("button", { name: "关闭" }).click();
  await expect(scan).toBeHidden();

  // Bulk delete leaves the remaining tags.
  const firstTag = page.getByTestId("tag-row").first();
  await firstTag.getByLabel(/选择/).click();
  await page.getByTestId("tag-bulk-delete").click();
  const confirm = page.locator(".el-message-box");
  await confirm.getByRole("button", { name: "删除", exact: true }).click();
  await expect(page.getByTestId("tag-row")).toHaveCount(5);
  expect(state.deleted).toBe(1);
});

test("OPC UA browse imports node ids as tags", async ({ page }) => {
  test.setTimeout(60_000);
  await login(page);

  const opcuaInstance = {
    ...instance(),
    id: 2,
    driver_id: 2,
    name: "OPC UA PLC",
    device_code: "OPC-UA",
    config: { endpoint: "opc.tcp://127.0.0.1:4840", device_code: "OPC-UA" },
  };
  const created: Array<Record<string, unknown>> = [];

  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const method = request.method();
    const json = (body: unknown, status = 200) =>
      route.fulfill({ status, json: body });

    if (
      (path === "/api/v1/collector-catalog" && method === "GET") ||
      (path === "/api/v1/collector-catalog/ensure" && method === "POST")
    ) {
      return json({
        items: [
          {
            id: 2,
            code: "opcua",
            name: "OPC UA",
            version: "1.0.0",
            protocol: "opcua",
            manifest: {},
          },
        ],
      });
    }
    if (path === "/api/v1/driver-instances" && method === "GET") {
      return json({ items: [opcuaInstance] });
    }
    if (path === "/api/v1/driver-instances/2/tags") {
      if (method === "GET") return json({ items: created });
      if (method === "POST") {
        const body = request.postDataJSON();
        created.push({ ...tag(200 + created.length, body.name, body.address), driver_instance_id: 2 });
        return json(created[created.length - 1], 201);
      }
    }
    if (path === "/api/v1/driver-instances/2/diagnostics") {
      return json({
        instance: opcuaInstance,
        tags: created.length,
        enabled_tags: created.length,
        device_code: "OPC-UA",
        health: null,
        last_test_ok: null,
        last_test_error: null,
        last_test_at: null,
      });
    }
    if (path === "/api/v1/driver-instances/2/discover") {
      return json({
        protocol: "opcua",
        supported: true,
        points: [
          {
            address: 0,
            value: null,
            label: "Plant",
            node_id: "ns=2;s=Plant",
            node_class: "NodeClass.Object",
          },
          {
            address: 0,
            value: null,
            label: "Temperature",
            node_id: "ns=2;s=Temperature",
            node_class: "NodeClass.Variable",
          },
        ],
        error: null,
      });
    }
    if (path === "/api/v1/collectors" && method === "GET") {
      return json({ items: [] });
    }
    return route.continue();
  });

  await page.goto("/collectors");
  await page
    .getByTestId("collector-row")
    .filter({ hasText: "OPC UA PLC" })
    .getByTestId("collector-tags")
    .click();
  await page.getByTestId("tag-scan-open").click();
  const scan = page.getByTestId("collector-scan-drawer");
  await expect(scan).toContainText("浏览 OPC UA 节点");
  await page.getByTestId("collector-scan-run").click();
  await expect(page.getByTestId("scan-point-row")).toHaveCount(2);
  await expect(scan).toContainText("ns=2;s=Plant");
  await page.getByTestId("collector-scan-import").click();
  await expect(page.getByTestId("tag-row")).toHaveCount(2);
  expect(created.map((item) => item.address)).toEqual([
    "ns=2;s=Plant",
    "ns=2;s=Temperature",
  ]);
});

test("S7 block scan imports word tags", async ({ page }) => {
  test.setTimeout(60_000);
  await login(page);

  const s7Instance = {
    ...instance(),
    id: 3,
    driver_id: 3,
    name: "S7 PLC",
    device_code: "S7-PLC",
    config: {
      ip_address: "127.0.0.1",
      rack_number: 0,
      slot_number: 1,
      device_code: "S7-PLC",
    },
  };
  const created: Array<Record<string, unknown>> = [];

  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const method = request.method();
    const json = (body: unknown, status = 200) =>
      route.fulfill({ status, json: body });

    if (
      (path === "/api/v1/collector-catalog" && method === "GET") ||
      (path === "/api/v1/collector-catalog/ensure" && method === "POST")
    ) {
      return json({
        items: [
          {
            id: 3,
            code: "s7",
            name: "Siemens S7",
            version: "1.0.0",
            protocol: "s7",
            manifest: {},
          },
        ],
      });
    }
    if (path === "/api/v1/driver-instances" && method === "GET") {
      return json({ items: [s7Instance] });
    }
    if (path === "/api/v1/driver-instances/3/tags") {
      if (method === "GET") return json({ items: created });
      if (method === "POST") {
        const body = request.postDataJSON();
        created.push({
          ...tag(300 + created.length, body.name, body.address),
          driver_instance_id: 3,
        });
        return json(created[created.length - 1], 201);
      }
    }
    if (path === "/api/v1/driver-instances/3/diagnostics") {
      return json({
        instance: s7Instance,
        tags: created.length,
        enabled_tags: created.length,
        device_code: "S7-PLC",
        health: null,
        last_test_ok: null,
        last_test_error: null,
        last_test_at: null,
      });
    }
    if (path === "/api/v1/driver-instances/3/discover") {
      return json({
        protocol: "s7",
        supported: true,
        points: [
          {
            address: 0,
            value: 11,
            label: "DB1.DBW0",
            node_class: "word",
          },
          {
            address: 0,
            value: 22,
            label: "DB1.DBW2",
            node_class: "word",
          },
        ],
        error: null,
      });
    }
    if (path === "/api/v1/collectors" && method === "GET") {
      return json({ items: [] });
    }
    return route.continue();
  });

  await page.goto("/collectors");
  await page
    .getByTestId("collector-row")
    .filter({ hasText: "S7 PLC" })
    .getByTestId("collector-tags")
    .click();
  await page.getByTestId("tag-scan-open").click();
  const scan = page.getByTestId("collector-scan-drawer");
  await expect(scan).toContainText("扫描 S7 数据块");
  await page.getByTestId("collector-scan-run").click();
  await expect(page.getByTestId("scan-point-row")).toHaveCount(2);
  await expect(scan).toContainText("DB1.DBW0");
  await page.getByTestId("collector-scan-import").click();
  await expect(page.getByTestId("tag-row")).toHaveCount(2);
  expect(created.map((item) => item.address)).toEqual([
    "DB1.DBW0",
    "DB1.DBW2",
  ]);
});
