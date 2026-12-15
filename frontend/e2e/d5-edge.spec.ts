import { expect, test, type Page } from "@playwright/test";

/**
 * Edge console (P2-5 Task 4) with every API response mocked. These tests run
 * without a backend and verify the UI contract: list rendering, the one-time
 * node token surface, and the assign flow's exact PUT request.
 */

interface MockEdgeNode {
  id: number;
  site_id: number | null;
  code: string;
  name: string;
  status: string;
  version: string;
  capabilities: Record<string, unknown>;
  desired_revision: number;
  last_seen_at: string | null;
  maintenance_mode: boolean;
  created_at: string;
  updated_at: string;
  instance_count: number;
}

interface MockInstance {
  id: number;
  driver_id: number;
  site_id: number | null;
  edge_node_id: number | null;
  name: string;
  config: Record<string, unknown>;
  status: string;
  created_at: string;
}

const BASE_NODE: MockEdgeNode = {
  id: 1,
  site_id: null,
  code: "E2E-EDGE-01",
  name: "E2E 边缘节点",
  status: "online",
  version: "1.2.3",
  capabilities: { runner: "podman", arch: "amd64" },
  desired_revision: 3,
  last_seen_at: "2026-11-25T03:00:00",
  maintenance_mode: false,
  created_at: "2026-11-24T00:00:00",
  updated_at: "2026-11-25T03:00:00",
  instance_count: 1,
};

function instance(
  id: number,
  name: string,
  edgeNodeId: number | null,
  status: string,
): MockInstance {
  return {
    id,
    driver_id: 1,
    site_id: null,
    edge_node_id: edgeNodeId,
    name,
    config: {},
    status,
    created_at: "2026-11-24T00:00:00",
  };
}

interface MockState {
  node: MockEdgeNode;
  instances: MockInstance[];
  assigned: { method: string; url: string; body: string }[];
  /** Node-level PUT/DELETE calls, captured for request-shape assertions. */
  mutations: { method: string; url: string; body: string }[];
  deleted: boolean;
}

/**
 * One catch-all route keeps the mocked backend stateful so a create or assign
 * is visible to the next list/detail read, matching a real server.
 */
async function mockBackend(page: Page): Promise<MockState> {
  const state: MockState = {
    node: { ...BASE_NODE },
    instances: [
      instance(5, "E2E 已分配实例", 1, "running"),
      instance(7, "E2E 待分配实例", null, "stopped"),
      instance(8, "E2E 其他节点实例", 2, "running"),
    ],
    assigned: [],
    mutations: [],
    deleted: false,
  };

  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname.replace(/^\/api\/v1/, "");
    const method = request.method();

    const json = (body: unknown, status = 200) =>
      route.fulfill({
        status,
        contentType: "application/json",
        body: JSON.stringify(body),
      });

    if (path === "/me") {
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
        scope: {
          site_ids: null,
          asset_ids: null,
          device_ids: null,
          group_ids: null,
        },
      });
    }
    if (path === "/alarms") {
      return json({ items: [], total: 0, page: 1, limit: 1 });
    }
    if (path === "/sites") {
      return json({
        items: [
          {
            id: 3,
            code: "E2E-SITE",
            name: "E2E 站点",
            timezone: "Asia/Shanghai",
          },
        ],
      });
    }

    if (path === "/driver-instances" && method === "GET") {
      return json({ items: state.instances });
    }

    if (path === "/edge/nodes" && method === "GET") {
      const needle = (url.searchParams.get("q") ?? "").toLowerCase();
      const status = url.searchParams.get("status");
      let items = state.deleted ? [] : [state.node];
      if (needle) {
        items = items.filter(
          (node) =>
            node.code.toLowerCase().includes(needle) ||
            node.name.toLowerCase().includes(needle),
        );
      }
      if (status) items = items.filter((node) => node.status === status);
      return json({ items, total: items.length, page: 1, limit: 20 });
    }

    if (path === "/edge/nodes" && method === "POST") {
      const body = request.postDataJSON() as { code: string; name: string };
      state.node = {
        ...BASE_NODE,
        id: 11,
        code: body.code,
        name: body.name,
        status: "offline",
        version: "",
        capabilities: {},
        desired_revision: 1,
        last_seen_at: null,
        instance_count: 0,
      };
      return json({ node: state.node, token: "edge-token-once-abc123" }, 201);
    }

    const nodeMatch = path.match(/^\/edge\/nodes\/(\d+)$/);
    if (nodeMatch) {
      if (method === "GET") {
        if (state.deleted) return json({ message: "节点不存在" }, 404);
        return json(state.node);
      }
      if (method === "PUT") {
        state.mutations.push({
          method,
          url: request.url(),
          body: request.postData() ?? "",
        });
        const body = request.postDataJSON() as {
          name?: string;
          site_id?: number | null;
          maintenance_mode?: boolean;
        };
        if (typeof body.name === "string") {
          state.node = { ...state.node, name: body.name };
        }
        if ("site_id" in body) {
          state.node = { ...state.node, site_id: body.site_id ?? null };
        }
        if (typeof body.maintenance_mode === "boolean") {
          state.node = {
            ...state.node,
            maintenance_mode: body.maintenance_mode,
            status: body.maintenance_mode ? "maintenance" : "online",
          };
        }
        return json(state.node);
      }
      if (method === "DELETE") {
        state.mutations.push({
          method,
          url: request.url(),
          body: request.postData() ?? "",
        });
        state.deleted = true;
        return route.fulfill({ status: 204, body: "" });
      }
    }

    if (/^\/edge\/nodes\/\d+\/metrics$/.test(path)) {
      return json({
        items: [
          {
            id: 1,
            node_id: 1,
            time: "2026-11-25T03:00:00",
            cpu: 42.5,
            memory: 63.2,
            storage: 51.8,
            temperature: 47.3,
            disk_free: 107374182400,
          },
        ],
      });
    }

    if (/^\/edge\/nodes\/\d+\/tasks$/.test(path)) {
      if (method === "POST") {
        const body = request.postDataJSON() as {
          instance_id: number;
          action: string;
        };
        return json(
          {
            id: 9,
            node_id: 1,
            instance_id: body.instance_id,
            action: body.action,
            status: "pending",
            progress: 0,
            error: null,
            created_at: "2026-11-25T03:00:00",
            started_at: null,
            finished_at: null,
          },
          201,
        );
      }
      return json({
        items: [
          {
            id: 9,
            node_id: 1,
            instance_id: 5,
            action: "install",
            status: "succeeded",
            progress: 100,
            error: null,
            created_at: "2026-11-25T03:00:00",
            started_at: "2026-11-25T03:00:02",
            finished_at: "2026-11-25T03:00:05",
          },
        ],
        total: 1,
        page: 1,
        limit: 20,
      });
    }

    if (/^\/edge\/nodes\/\d+\/logs$/.test(path)) {
      return json({
        items: [
          {
            id: 1,
            instance_id: 5,
            time: "2026-11-25T03:00:00",
            line: "driver ready",
          },
        ],
      });
    }

    const assignMatch = path.match(
      /^\/edge\/nodes\/(\d+)\/instances\/(\d+)$/,
    );
    if (assignMatch) {
      const instanceId = Number(assignMatch[2]);
      state.assigned.push({
        method,
        url: request.url(),
        body: request.postData() ?? "",
      });
      if (method === "PUT") {
        state.instances = state.instances.map((entry) =>
          entry.id === instanceId ? { ...entry, edge_node_id: 1 } : entry,
        );
        state.node = {
          ...state.node,
          instance_count: state.instances.filter(
            (entry) => entry.edge_node_id === 1,
          ).length,
          desired_revision: state.node.desired_revision + 1,
        };
      }
      if (method === "DELETE") {
        state.instances = state.instances.map((entry) =>
          entry.id === instanceId ? { ...entry, edge_node_id: null } : entry,
        );
      }
      return json(state.node);
    }

    return json({ message: `unmocked ${method} ${path}` }, 404);
  });

  return state;
}

async function openEdge(page: Page): Promise<MockState> {
  const state = await mockBackend(page);
  await page.addInitScript(() =>
    localStorage.setItem("induhub_token", "e2e-token"),
  );
  return state;
}

test("edge list renders nodes with status, version and instance count", async ({
  page,
}) => {
  await openEdge(page);
  await page.goto("/edge");

  await expect(
    page.getByRole("heading", { name: "边缘", level: 1 }),
  ).toBeVisible();

  const row = page.getByTestId("edge-node-row");
  await expect(row).toHaveCount(1);
  await expect(row).toContainText("E2E-EDGE-01");
  await expect(row).toContainText("E2E 边缘节点");
  await expect(row.locator(".status-text")).toContainText("在线");
  await expect(row).toContainText("1.2.3");
  await expect(row).toContainText("1");
  await expect(page.getByTestId("rail").getByRole("link", { name: "边缘" }))
    .toHaveClass(/is-active/);

  // Search is server-side in the mock; a miss shows a filter-specific empty
  // state instead of an empty-looking page.
  await page.getByTestId("edge-search").fill("不存在");
  await expect(
    page.getByText("该筛选条件下暂无边缘节点", { exact: true }),
  ).toBeVisible();
  await page.getByTestId("edge-search").fill("E2E-EDGE");
  await expect(page.getByTestId("edge-node-row")).toHaveCount(1);
});

test("create dialog shows the node token exactly once", async ({ page }) => {
  const state = await openEdge(page);
  await page.goto("/edge");

  await page.getByTestId("edge-create-open").click();
  const createDialog = page
    .getByRole("dialog")
    .filter({ hasText: "新建边缘节点" });
  await expect(createDialog).toBeVisible();

  await createDialog.getByTestId("edge-code").fill("E2E-EDGE-NEW");
  await createDialog.getByTestId("edge-name").fill("E2E 新节点");
  await createDialog.getByTestId("edge-save").click();

  const tokenDialog = page
    .getByRole("dialog")
    .filter({ hasText: "边缘节点已创建" });
  await expect(tokenDialog).toBeVisible();
  await expect(
    tokenDialog.getByText(/仅显示一次/),
  ).toBeVisible();
  const token = (
    await tokenDialog.getByTestId("one-time-secret").inputValue()
  ).trim();
  expect(token).toBe("edge-token-once-abc123");
  expect(state.node.code).toBe("E2E-EDGE-NEW");

  // The token is never part of the list behind the modal.
  await expect(
    page.getByTestId("edge-node-row").filter({ hasText: "E2E-EDGE-NEW" }),
  ).toBeVisible();
  const listContainsToken = await page
    .getByTestId("edge-node-row")
    .evaluateAll(
      (rows, secret) =>
        rows.some((row) => (row.textContent ?? "").includes(secret)),
      token,
    );
  expect(listContainsToken).toBe(false);

  await tokenDialog.getByRole("button", { name: "关闭" }).click();
  await expect(tokenDialog).toBeHidden();
  await expect(page.getByTestId("one-time-secret")).toHaveCount(0);
  const domContainsToken = await page.evaluate(
    (secret) => document.body.innerText.includes(secret),
    token,
  );
  expect(domContainsToken).toBe(false);
});

test("detail instances tab assigns an instance and sends the exact PUT", async ({
  page,
}) => {
  const state = await openEdge(page);
  await page.goto("/edge/1");

  await expect(
    page.getByRole("heading", { name: "边缘节点", level: 1 }),
  ).toBeVisible();
  await expect(page.getByTestId("edge-detail")).toContainText("E2E-EDGE-01");
  await expect(page.getByTestId("edge-metric").first()).toContainText("42.5%");
  await expect(page.getByTestId("edge-capabilities")).toContainText("podman");

  await page.getByRole("tab", { name: "实例" }).click();
  const assignedRow = page
    .getByTestId("edge-instance-row")
    .filter({ hasText: "E2E 已分配实例" });
  await expect(assignedRow).toBeVisible();
  await expect(assignedRow.locator(".status-pill")).toHaveText("运行中");

  await page.getByTestId("edge-assign-open").click();
  const dialog = page.getByTestId("assign-instance-dialog");
  await expect(dialog).toBeVisible();

  // Instances already on this node and on another node are not selectable.
  await expect(
    dialog.getByTestId("assign-instance-option-5"),
  ).toHaveCount(0);
  await expect(
    dialog.getByTestId("assign-instance-option-8"),
  ).toHaveCount(0);
  await expect(dialog).toContainText("已分配到本节点");

  await dialog.getByTestId("assign-instance-option-7").click();
  await dialog.getByTestId("assign-instance-save").click();

  await expect.poll(() => state.assigned.length).toBe(1);
  const captured = state.assigned[0];
  expect(captured.method).toBe("PUT");
  expect(new URL(captured.url).pathname).toBe(
    "/api/v1/edge/nodes/1/instances/7",
  );

  await expect(dialog).toBeHidden();
  await expect(
    page
      .getByTestId("edge-instance-row")
      .filter({ hasText: "E2E 待分配实例" }),
  ).toBeVisible();

  // The authoritative node response (revision + count) is reflected.
  await expect(page.getByTestId("edge-detail")).toContainText("期望修订 #4");
});

test("tasks and logs tabs render state, errors and filters", async ({ page }) => {
  await openEdge(page);
  await page.goto("/edge/1");

  await page.getByRole("tab", { name: "任务" }).click();
  const taskRow = page.getByTestId("edge-task-row");
  await expect(taskRow).toHaveCount(1);
  await expect(taskRow).toContainText("安装");
  await expect(taskRow.locator(".status-pill")).toHaveText("成功");
  await expect(taskRow).toContainText("100%");
  await expect(taskRow).toContainText("E2E 已分配实例");

  await page.getByRole("tab", { name: "日志" }).click();
  const logs = page.getByTestId("edge-log-viewer");
  await expect(logs).toContainText("driver ready");
  await expect(logs).toContainText("E2E 已分配实例");

  // The instance filter narrows the request; the mock answers regardless.
  await page.getByTestId("edge-log-filter").click();
  await page
    .locator(".el-select-dropdown:visible")
    .getByRole("option", { name: "E2E 已分配实例 (#5)" })
    .click();
  await expect(logs).toContainText("driver ready");
});

test("detail edit renames the node and delete removes it", async ({ page }) => {
  const state = await openEdge(page);
  // Give the node a site so the edit dialog has an existing selection.
  state.node.site_id = 3;
  await page.goto("/edge/1");

  await expect(page.getByTestId("edge-detail")).toContainText("E2E 边缘节点");

  await page.getByTestId("edge-edit-open").click();
  const editDialog = page
    .getByRole("dialog")
    .filter({ hasText: "编辑边缘节点" });
  await expect(editDialog).toBeVisible();
  await expect(editDialog.getByTestId("edge-edit-name")).toHaveValue(
    "E2E 边缘节点",
  );
  // The node's current site is preselected from the sites list.
  await expect(editDialog).toContainText("E2E 站点");

  // Clearing the optional site must send an explicit null, not omit the key.
  const siteSelect = editDialog.getByTestId("edge-edit-site");
  await siteSelect.hover();
  await siteSelect.locator(".el-select__clear").click();
  await expect(siteSelect).toContainText("不绑定站点");

  await editDialog
    .getByTestId("edge-edit-name")
    .fill("E2E 已重命名节点");
  await editDialog.getByTestId("edge-edit-save").click();

  await expect
    .poll(
      () =>
        state.mutations.filter(
          (entry) =>
            entry.method === "PUT" &&
            new URL(entry.url).pathname === "/api/v1/edge/nodes/1",
        ).length,
    )
    .toBe(1);
  const put = state.mutations.find((entry) => entry.method === "PUT");
  expect(put).toBeDefined();
  expect(JSON.parse(put!.body)).toMatchObject({
    name: "E2E 已重命名节点",
    site_id: null,
  });

  await expect(editDialog).toBeHidden();
  await expect(page.getByTestId("edge-detail")).toContainText(
    "E2E 已重命名节点",
  );

  await page.getByTestId("edge-delete-open").click();
  const confirmBox = page.locator(".el-message-box");
  await expect(confirmBox).toBeVisible();
  await expect(confirmBox).toContainText("任务记录和日志会一并删除");
  await confirmBox.getByRole("button", { name: "删除" }).click();

  await expect
    .poll(
      () =>
        state.mutations.filter(
          (entry) =>
            entry.method === "DELETE" &&
            new URL(entry.url).pathname === "/api/v1/edge/nodes/1",
        ).length,
    )
    .toBe(1);
  await expect(page).toHaveURL(/\/edge$/);
  await expect(page.getByTestId("edge-node-row")).toHaveCount(0);
});

test("list row delete is offered only for nodes without instances", async ({
  page,
}) => {
  const state = await openEdge(page);
  state.node.instance_count = 1;
  await page.goto("/edge");

  await expect(page.getByTestId("edge-node-row")).toHaveCount(1);
  await expect(page.getByTestId("edge-row-delete")).toHaveCount(0);

  // Once the node has no assigned instance the row offers deletion.
  state.node.instance_count = 0;
  await page.getByTestId("edge-refresh").click();
  const rowDelete = page.getByTestId("edge-row-delete");
  await expect(rowDelete).toBeVisible();
  await rowDelete.click();

  const confirmBox = page.locator(".el-message-box");
  await expect(confirmBox).toBeVisible();
  await expect(confirmBox).toContainText("任务记录和日志会一并删除");
  await confirmBox.getByRole("button", { name: "删除" }).click();

  await expect
    .poll(
      () =>
        state.mutations.filter(
          (entry) =>
            entry.method === "DELETE" &&
            new URL(entry.url).pathname === "/api/v1/edge/nodes/1",
        ).length,
    )
    .toBe(1);
  await expect(page.getByTestId("edge-node-row")).toHaveCount(0);
});
