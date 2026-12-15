import { expect, test, type Page } from "@playwright/test";

const NOW = new Date().toISOString();

async function login(page: Page) {
  await page.goto("/login");
  await page.getByPlaceholder("用户名").fill("admin");
  await page.getByPlaceholder("密码").fill("admin123");
  await page.getByRole("button", { name: "登录" }).click();
  await expect(page).toHaveURL(/\/overview/);
}

test("connections page creates and deletes a reusable channel", async ({ page }) => {
  test.setTimeout(60_000);
  await login(page);

  const channels: Array<Record<string, unknown>> = [];
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const method = request.method();
    const json = (body: unknown, status = 200) =>
      route.fulfill({ status, json: body });

    if (path === "/api/v1/drivers" && method === "GET") return json({ items: [] });
    if (path === "/api/v1/driver-instances" && method === "GET")
      return json({ items: [] });
    if (path === "/api/v1/sites" && method === "GET") return json({ items: [] });
    if (path === "/api/v1/driver-channels" && method === "GET")
      return json({ items: channels });
    if (path === "/api/v1/driver-channels" && method === "POST") {
      const body = request.postDataJSON();
      const channel = {
        id: channels.length + 1,
        name: body.name,
        protocol: body.protocol,
        config: body.config,
        created_at: NOW,
        instance_count: 0,
      };
      channels.push(channel);
      return json(channel, 201);
    }
    if (path.startsWith("/api/v1/driver-channels/") && method === "PUT") {
      const id = Number(path.split("/").pop());
      const body = request.postDataJSON();
      const channel = channels.find((item) => item.id === id);
      if (channel) {
        channel.name = body.name;
        channel.protocol = body.protocol;
        channel.config = body.config;
      }
      return json(channel);
    }
    if (path.startsWith("/api/v1/driver-channels/") && method === "DELETE") {
      const id = Number(path.split("/").pop());
      const index = channels.findIndex((item) => item.id === id);
      if (index >= 0) channels.splice(index, 1);
      return route.fulfill({ status: 204, body: "" });
    }
    return route.continue();
  });

  await page.goto("/connections");
  await page.getByRole("tab", { name: "连接通道" }).click();
  await expect(page.getByTestId("channels-card")).toBeVisible();
  await page.getByTestId("channel-open-create").click();
  const dialog = page.getByTestId("channel-create-dialog");
  await dialog.getByTestId("channel-name").fill("车间 A 网络");
  await dialog.getByTestId("channel-ip").fill("10.0.0.5");
  await page.getByTestId("channel-create-submit").click();
  const row = page.getByTestId("channel-row").filter({ hasText: "车间 A 网络" });
  await expect(row).toBeVisible();
  await expect(row).toContainText("10.0.0.5");

  await row.getByTestId("channel-edit").click();
  const editDialog = page.getByTestId("channel-create-dialog");
  await editDialog.getByTestId("channel-name").fill("车间 A 网络 v2");
  await editDialog.getByTestId("channel-ip").fill("10.0.0.8");
  await page.getByTestId("channel-create-submit").click();
  const edited = page
    .getByTestId("channel-row")
    .filter({ hasText: "车间 A 网络 v2" });
  await expect(edited).toContainText("10.0.0.8");

  await edited.getByTestId("channel-delete").click();
  const confirm = page.locator(".el-message-box");
  await confirm.getByRole("button", { name: "删除", exact: true }).click();
  await expect(page.getByTestId("channel-row")).toHaveCount(0);
});

test("collector creation reuses a channel without network fields", async ({
  page,
}) => {
  test.setTimeout(60_000);
  await login(page);

  let createdBody: Record<string, unknown> | null = null;
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const method = request.method();
    const json = (body: unknown, status = 200) =>
      route.fulfill({ status, json: body });

    if (
      (path === "/api/v1/collector-catalog/ensure" && method === "POST") ||
      (path === "/api/v1/collector-catalog" && method === "GET")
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
    if (path === "/api/v1/driver-channels" && method === "GET") {
      return json({
        items: [
          {
            id: 5,
            name: "车间网络",
            protocol: "modbus-tcp",
            config: { host: "10.0.0.5", port: 502, unit_id: 1 },
            created_at: NOW,
            instance_count: 0,
          },
        ],
      });
    }
    if (path === "/api/v1/driver-instances" && method === "GET")
      return json({ items: [] });
    if (path === "/api/v1/driver-instances" && method === "POST") {
      createdBody = request.postDataJSON();
      return json(
        {
          id: 99,
          driver_id: 1,
          site_id: null,
          edge_node_id: null,
          channel_id: 5,
          name: createdBody.name,
          config: { device_code: "CH-1", host: "10.0.0.5", port: 502 },
          status: "stopped",
          device_code: "CH-1",
          deploy_revision: 0,
          deployed_at: null,
          last_test_ok: null,
          last_test_error: null,
          last_test_at: null,
          created_at: NOW,
        },
        201,
      );
    }
    if (path === "/api/v1/driver-instances/99/tags") return json({ items: [] });
    if (path === "/api/v1/driver-instances/99/diagnostics") {
      return json({
        instance: {
          id: 99,
          name: "通道采集器",
          status: "stopped",
          device_code: "CH-1",
          deploy_revision: 0,
          deployed_at: null,
        },
        tags: 0,
        enabled_tags: 0,
        device_code: "CH-1",
        health: null,
        last_test_ok: null,
        last_test_error: null,
        last_test_at: null,
      });
    }
    if (path === "/api/v1/collectors" && method === "GET")
      return json({ items: [] });
    return route.continue();
  });

  await page.goto("/collectors");
  await page.getByTestId("collector-create-open").click();
  const dialog = page.getByTestId("collector-create-dialog");
  await dialog.getByTestId("collector-name").fill("通道采集器");
  await dialog.getByTestId("collector-device-code").fill("CH-1");
  await dialog.getByTestId("collector-channel").click();
  await page
    .locator(".el-select-dropdown:visible")
    .getByRole("option", { name: /车间网络/ })
    .click();
  await expect(dialog.getByTestId("collector-channel-hint")).toContainText(
    "车间网络",
  );
  await expect(dialog.getByTestId("collector-host")).toHaveCount(0);
  await dialog.getByTestId("collector-create-submit").click();

  await expect
    .poll(() => createdBody)
    .not.toBeNull();
  expect(createdBody).toMatchObject({
    channel_id: 5,
    device_code: "CH-1",
    config: { device_code: "CH-1" },
  });
});

test("instance deletion removes the collector and releases the channel", async ({
  page,
}) => {
  test.setTimeout(60_000);
  await login(page);

  let instances = [
    {
      id: 77,
      driver_id: 1,
      site_id: null,
      edge_node_id: null,
      channel_id: 5,
      name: "通道采集器",
      config: { device_code: "CH-1", host: "10.0.0.5", port: 502 },
      status: "stopped",
      device_code: "CH-1",
      deploy_revision: 1,
      deployed_at: NOW,
      last_test_ok: true,
      last_test_error: null,
      last_test_at: NOW,
      created_at: NOW,
    },
  ];
  let deleted = false;

  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const method = request.method();
    const json = (body: unknown, status = 200) =>
      route.fulfill({ status, json: body });

    if (path === "/api/v1/drivers" && method === "GET")
      return json({
        items: [
          {
            id: 1,
            code: "modbus-tcp",
            name: "Modbus TCP",
            version: "1.0.0",
            protocol: "modbus-tcp",
            manifest: {},
            package_uri: null,
            checksum: "sha256",
            status: "active",
            created_at: NOW,
          },
        ],
      });
    if (path === "/api/v1/driver-instances" && method === "GET")
      return json({ items: instances });
    if (path === "/api/v1/driver-instances/77" && method === "DELETE") {
      deleted = true;
      instances = [];
      return route.fulfill({ status: 204, body: "" });
    }
    if (path === "/api/v1/sites" && method === "GET") return json({ items: [] });
    if (path === "/api/v1/driver-channels" && method === "GET")
      return json({
        items: [
          {
            id: 5,
            name: "车间网络",
            protocol: "modbus-tcp",
            config: { host: "10.0.0.5", port: 502 },
            created_at: NOW,
            instance_count: 1,
          },
        ],
      });
    return route.continue();
  });

  await page.goto("/connections");
  const row = page.getByTestId("instance-row").filter({ hasText: "通道采集器" });
  await expect(row).toBeVisible();
  await row.getByTestId("instance-delete").click();
  const confirm = page.locator(".el-message-box");
  await confirm.getByRole("button", { name: "删除", exact: true }).click();
  await expect(page.getByTestId("instance-row")).toHaveCount(0);
  expect(deleted).toBe(true);
});
