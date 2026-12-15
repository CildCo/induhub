import { expect, test, type Page } from "@playwright/test";

/**
 * Role-aware shell with a mocked control plane.
 *
 * These tests never depend on a running backend: `/api/v1/me` is the only
 * payload that decides visibility, so it is intercepted per role and every
 * other API call gets an empty, well-formed collection. That keeps the
 * assertions about navigation and route guards deterministic.
 */

interface MockMe {
  id: number;
  username: string;
  email: string | null;
  status: string;
  tenant_id: number | null;
  tenant_code: string | null;
  tenant_name: string | null;
  is_platform_admin: boolean;
  permissions: string[];
  scope: {
    site_ids: number[] | null;
    asset_ids: number[] | null;
    device_ids: number[] | null;
    group_ids: number[] | null;
  };
}

const VIEWER: MockMe = {
  id: 7,
  username: "viewer",
  email: "viewer@example.com",
  status: "active",
  tenant_id: 1,
  tenant_code: "acme",
  tenant_name: "Acme",
  is_platform_admin: false,
  permissions: [
    "overview.overview.read",
    "alarm.alarm.read",
    "device.device.read",
  ],
  scope: {
    site_ids: null,
    asset_ids: null,
    device_ids: null,
    group_ids: null,
  },
};

const PLATFORM_ADMIN: MockMe = {
  id: 1,
  username: "platform",
  email: null,
  status: "active",
  tenant_id: null,
  tenant_code: null,
  tenant_name: null,
  is_platform_admin: true,
  permissions: ["*"],
  scope: {
    site_ids: null,
    asset_ids: null,
    device_ids: null,
    group_ids: null,
  },
};

/**
 * Seed a token so the router guard performs its `/me` restore, then answer
 * `/me` with the role under test and every other API call with an empty page.
 */
async function mockRole(page: Page, me: MockMe): Promise<void> {
  await page.addInitScript(() => {
    localStorage.setItem("induhub_token", "e2e-mock-token");
  });
  await page.route("**/api/v1/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/api/v1/me")) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(me),
      });
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        items: [],
        total: 0,
        page: 1,
        page_size: 1,
        limit: 1,
      }),
    });
  });
}

test("viewer sees only permitted rail entries and is redirected off admin pages", async ({
  page,
}) => {
  await mockRole(page, VIEWER);
  await page.goto("/overview");
  await expect(
    page.getByRole("heading", { name: "总览", level: 1 }),
  ).toBeVisible();

  const rail = page.getByTestId("rail");
  await expect(
    rail.getByRole("link", { name: "总览", exact: true }),
  ).toBeVisible();
  await expect(
    rail.getByRole("link", { name: "设备", exact: true }),
  ).toBeVisible();
  await expect(
    rail.getByRole("link", { name: "告警", exact: true }),
  ).toBeVisible();

  // No read permission: the rail must not advertise the module at all.
  await expect(
    rail.getByRole("link", { name: "产品", exact: true }),
  ).toHaveCount(0);
  await expect(
    rail.getByRole("link", { name: "连接", exact: true }),
  ).toHaveCount(0);
  await expect(
    rail.getByRole("link", { name: "系统", exact: true }),
  ).toHaveCount(0);

  // The tenant code is surfaced beside the account name.
  await expect(page.getByTestId("tenant-tag")).toHaveText("acme");

  // Direct navigation to a route outside the grants lands on /forbidden.
  await page.goto("/system/users");
  await expect(page).toHaveURL(/\/forbidden$/);
  await expect(page.getByTestId("forbidden-page")).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "无权限访问", level: 1 }),
  ).toBeVisible();
});

test("platform administrator sees only the tenant console", async ({ page }) => {
  await mockRole(page, PLATFORM_ADMIN);

  // `/` resolves to the platform landing target through the route guard.
  await page.goto("/");
  await expect(page).toHaveURL(/\/admin\/tenants$/);
  await expect(
    page.getByRole("heading", { name: "租户", level: 1 }),
  ).toBeVisible();

  const rail = page.getByTestId("rail");
  await expect(
    rail.getByRole("link", { name: "租户管理", exact: true }),
  ).toBeVisible();
  await expect(
    rail.getByRole("link", { name: "总览", exact: true }),
  ).toHaveCount(0);
  await expect(
    rail.getByRole("link", { name: "设备", exact: true }),
  ).toHaveCount(0);

  await expect(page.getByTestId("tenant-tag")).toHaveText("平台");

  // The command palette follows the same allow-list: no tenant business pages.
  await page.getByRole("button", { name: "搜索" }).click();
  const palette = page.getByRole("dialog", { name: "命令面板" });
  await expect(palette).toBeVisible();
  await expect(
    palette.getByRole("option", { name: /租户/ }),
  ).toBeVisible();
  await expect(
    palette.getByRole("option", { name: /总览/ }),
  ).toHaveCount(0);
});

const IAM_ADMIN: MockMe = {
  id: 1,
  username: "admin",
  email: "admin@example.com",
  status: "active",
  tenant_id: 1,
  tenant_code: "acme",
  tenant_name: "Acme",
  is_platform_admin: false,
  permissions: [
    "iam.user.read",
    "iam.user.write",
    "iam.role.read",
    "iam.role.write",
    "overview.overview.read",
  ],
  scope: {
    site_ids: null,
    asset_ids: null,
    device_ids: null,
    group_ids: null,
  },
};

interface MockUserRow {
  id: number;
  username: string;
  email: string | null;
  status: string;
}

interface MockRoleRow {
  id: number;
  code: string;
  name: string;
  permissions: string[];
}

interface MockAssignmentRow {
  id: number;
  role_id: number;
  role_code: string;
  role_name: string;
  scope_type: string;
  scope_id: number | null;
}

interface CapturedRequest {
  method: string;
  path: string;
  body: unknown;
}

interface IamConsoleMock {
  users: MockUserRow[];
  roles: MockRoleRow[];
  assignments: MockAssignmentRow[];
  requests: CapturedRequest[];
}

/**
 * A stateful in-memory IAM console. Mutations change the arrays so the list
 * refresh after every action observes the server's saved values, and every
 * call is captured for URL/method assertions.
 */
async function mockIamConsole(page: Page): Promise<IamConsoleMock> {
  const users: MockUserRow[] = [
    {
      id: 1,
      username: "admin",
      email: "admin@example.com",
      status: "active",
    },
    {
      id: 2,
      username: "operator",
      email: "operator@example.com",
      status: "active",
    },
  ];
  const roles: MockRoleRow[] = [
    {
      id: 10,
      code: "operator",
      name: "操作员",
      permissions: ["device.device.read", "device.command.write"],
    },
    {
      id: 11,
      code: "viewer",
      name: "只读",
      permissions: ["device.device.read", "alarm.alarm.read"],
    },
    {
      id: 12,
      code: "e2e-role",
      name: "E2E 临时角色",
      permissions: ["product.product.read"],
    },
  ];
  const assignments: MockAssignmentRow[] = [
    {
      id: 100,
      role_id: 10,
      role_code: "operator",
      role_name: "操作员",
      scope_type: "site",
      scope_id: 5,
    },
  ];
  const requests: CapturedRequest[] = [];

  await page.addInitScript(() => {
    localStorage.setItem("induhub_token", "e2e-mock-token");
  });

  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const method = request.method();
    const path = new URL(request.url()).pathname;

    if (path.endsWith("/api/v1/me")) {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(IAM_ADMIN),
      });
      return;
    }

    let body: unknown = null;
    if (method === "PUT" || method === "POST") {
      try {
        body = request.postDataJSON();
      } catch {
        body = null;
      }
    }
    requests.push({ method, path, body });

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
    });

    if (path === "/api/v1/users" && method === "GET") {
      return json(200, pageOf(users));
    }
    if (path === "/api/v1/users/1" && method === "PUT") {
      const patch = body as { status?: string };
      if (patch.status === "disabled") {
        return json(400, {
          code: "CANNOT_DISABLE_SELF",
          message: "不能停用当前登录用户",
        });
      }
      return json(200, users[0]);
    }
    if (path === "/api/v1/users/2" && method === "PUT") {
      const patch = body as { email?: string | null; status?: string };
      const user = users[1];
      if (patch.email !== undefined) user.email = patch.email;
      if (patch.status !== undefined) user.status = patch.status;
      return json(200, user);
    }
    if (path === "/api/v1/users/2/password" && method === "POST") {
      return route.fulfill({ status: 204 });
    }
    if (path === "/api/v1/users/2/roles" && method === "GET") {
      return json(200, { items: assignments });
    }
    if (path === "/api/v1/users/2/roles/100" && method === "DELETE") {
      assignments.splice(0, assignments.length);
      return route.fulfill({ status: 204 });
    }
    if (path === "/api/v1/roles" && method === "GET") {
      return json(200, pageOf(roles));
    }
    if (path === "/api/v1/roles/11" && method === "PUT") {
      const patch = body as { name?: string; permissions?: string[] };
      const role = roles[1];
      if (patch.name !== undefined) role.name = patch.name;
      if (patch.permissions !== undefined) role.permissions = patch.permissions;
      return json(200, role);
    }
    if (path === "/api/v1/roles/10" && method === "DELETE") {
      return json(409, { code: "ROLE_IN_USE", message: "角色正在使用中" });
    }
    if (path === "/api/v1/roles/12" && method === "DELETE") {
      const index = roles.findIndex((role) => role.id === 12);
      if (index >= 0) roles.splice(index, 1);
      return route.fulfill({ status: 204 });
    }

    return json(200, pageOf([]));
  });

  return { users, roles, assignments, requests };
}

function findRequest(
  requests: CapturedRequest[],
  method: string,
  path: string,
): CapturedRequest | undefined {
  return requests.find(
    (item) => item.method === method && item.path === path,
  );
}

test("admin manages users and roles from the console with mocked lifecycle APIs", async ({
  page,
}) => {
  const mock = await mockIamConsole(page);
  const newEmail = "operator+edited@example.com";
  const newPassword = "NewPassw0rd-e2e";

  // --- Users: edit email and disable through a confirmation -----------------
  await page.goto("/system/users");
  await expect(
    page.getByRole("heading", { name: "用户管理", level: 1 }),
  ).toBeVisible();

  const operatorRow = page
    .getByTestId("user-row")
    .filter({ hasText: "operator" });
  await expect(operatorRow).toBeVisible();

  await operatorRow.getByRole("button", { name: "编辑 operator" }).click();
  let dialog = page.getByRole("dialog").filter({ hasText: "编辑用户" });
  await expect(dialog).toBeVisible();
  await expect(dialog.getByPlaceholder("邮箱（可选）")).toHaveValue(
    "operator@example.com",
  );
  await dialog.getByPlaceholder("邮箱（可选）").fill(newEmail);
  await dialog.locator(".status-select").click();
  await page
    .locator(".el-select-dropdown:visible")
    .getByRole("option", { name: "停用", exact: true })
    .click();
  await dialog.getByRole("button", { name: "保存", exact: true }).click();

  let confirm = page.locator(".el-message-box");
  await expect(confirm).toBeVisible();
  await confirm.getByRole("button", { name: "停用", exact: true }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByText("已更新用户 operator")).toBeVisible();
  await expect(operatorRow).toContainText(newEmail);
  await expect(operatorRow.locator(".status-pill")).toHaveText("停用");

  const updateRequest = findRequest(
    mock.requests,
    "PUT",
    "/api/v1/users/2",
  );
  expect(updateRequest).toBeTruthy();
  expect(updateRequest?.body).toMatchObject({
    email: newEmail,
    status: "disabled",
  });

  // Self-disable is rejected by the API and the message is shown in the dialog.
  const adminRow = page.getByTestId("user-row").filter({ hasText: "admin" });
  await adminRow.getByRole("button", { name: "编辑 admin" }).click();
  dialog = page.getByRole("dialog").filter({ hasText: "编辑用户" });
  await dialog.locator(".status-select").click();
  await page
    .locator(".el-select-dropdown:visible")
    .getByRole("option", { name: "停用", exact: true })
    .click();
  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  confirm = page.locator(".el-message-box");
  await expect(confirm).toBeVisible();
  await confirm.getByRole("button", { name: "停用", exact: true }).click();
  await expect(dialog.getByText("不能停用当前登录用户")).toBeVisible();
  await dialog.getByRole("button", { name: "取消" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);

  // --- Users: reset password with the min length enforced -------------------
  await operatorRow
    .getByRole("button", { name: "重置 operator 的密码" })
    .click();
  dialog = page.getByRole("dialog").filter({ hasText: "重置密码" });
  await expect(dialog).toBeVisible();
  await dialog.getByPlaceholder("新密码（至少 8 位）").fill("short");
  await dialog.getByPlaceholder("再次输入新密码").fill("short");
  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  await expect(dialog.getByText("密码至少 8 位")).toBeVisible();
  await dialog.getByPlaceholder("新密码（至少 8 位）").fill(newPassword);
  await dialog.getByPlaceholder("再次输入新密码").fill(newPassword);
  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByText("已重置用户 operator 的密码")).toBeVisible();

  const passwordRequest = findRequest(
    mock.requests,
    "POST",
    "/api/v1/users/2/password",
  );
  expect(passwordRequest).toBeTruthy();
  expect(passwordRequest?.body).toMatchObject({ password: newPassword });

  // --- Users: role assignments list and removal -----------------------------
  await operatorRow.getByRole("button", { name: "查看 operator 的角色" }).click();
  dialog = page.getByRole("dialog").filter({ hasText: "用户角色" });
  await expect(dialog).toBeVisible();
  const assignmentRow = dialog
    .getByTestId("user-role-row")
    .filter({ hasText: "操作员" });
  await expect(assignmentRow).toContainText("operator");
  await expect(assignmentRow).toContainText("站点 #5");

  await assignmentRow
    .getByRole("button", { name: "移除角色 操作员" })
    .click();
  confirm = page.locator(".el-message-box");
  await expect(confirm).toBeVisible();
  await confirm.getByRole("button", { name: "移除", exact: true }).click();
  await expect(assignmentRow).toHaveCount(0);
  await expect(dialog.getByText("该用户暂无角色分配")).toBeVisible();
  await expect(page.getByText("已移除用户 operator 的角色 操作员")).toBeVisible();
  expect(
    findRequest(mock.requests, "DELETE", "/api/v1/users/2/roles/100"),
  ).toBeTruthy();

  await dialog.getByRole("button", { name: "关闭", exact: true }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);

  // --- Roles: edit an existing role -----------------------------------------
  await page.goto("/system/roles");
  await expect(
    page.getByRole("heading", { name: "角色管理", level: 1 }),
  ).toBeVisible();

  const viewerRow = page.getByTestId("role-row").filter({ hasText: "viewer" });
  await expect(viewerRow).toBeVisible();
  await viewerRow.getByRole("button", { name: "编辑角色 只读" }).click();
  dialog = page.getByRole("dialog").filter({ hasText: "编辑角色" });
  await expect(dialog).toBeVisible();
  await expect(dialog.getByPlaceholder("编码")).toHaveValue("viewer");
  await expect(dialog.getByPlaceholder("编码")).toBeDisabled();
  await expect(dialog.getByPlaceholder("名称")).toHaveValue("只读");
  await dialog.getByPlaceholder("名称").fill("只读角色");
  await dialog
    .getByRole("checkbox", { name: "alarm.alarm.read" })
    .uncheck();
  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByText("已更新角色 只读角色")).toBeVisible();
  await expect(viewerRow).toContainText("只读角色");

  const roleUpdate = findRequest(mock.requests, "PUT", "/api/v1/roles/11");
  expect(roleUpdate).toBeTruthy();
  expect(roleUpdate?.body).toMatchObject({
    name: "只读角色",
    permissions: ["device.device.read"],
  });

  // --- Roles: an in-use role reports the server's 409 -----------------------
  const assignedRoleRow = page
    .getByTestId("role-row")
    .filter({ hasText: "operator" });
  await assignedRoleRow
    .getByRole("button", { name: "删除角色 操作员" })
    .click();
  confirm = page.locator(".el-message-box");
  await expect(confirm).toBeVisible();
  await confirm.getByRole("button", { name: "删除", exact: true }).click();
  await expect(page.getByText("角色正在使用中")).toBeVisible();
  await expect(assignedRoleRow).toBeVisible();

  // --- Roles: delete an unassigned role -------------------------------------
  const trashRow = page
    .getByTestId("role-row")
    .filter({ hasText: "e2e-role" });
  await expect(trashRow).toBeVisible();
  await trashRow.getByRole("button", { name: "删除角色 E2E 临时角色" }).click();
  confirm = page.locator(".el-message-box");
  await expect(confirm).toBeVisible();
  await confirm.getByRole("button", { name: "删除", exact: true }).click();
  await expect(trashRow).toHaveCount(0);
  await expect(page.getByText("已删除角色 E2E 临时角色")).toBeVisible();
  expect(
    findRequest(mock.requests, "DELETE", "/api/v1/roles/12"),
  ).toBeTruthy();
});

