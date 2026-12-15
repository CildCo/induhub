import {
  expect,
  test,
  type APIRequestContext,
  type Page,
} from "@playwright/test";

/**
 * Live edge acceptance against a real backend and web build.
 *
 * Skipped by default so the mocked `d5-edge.spec.ts` suite stays the
 * deterministic local gate. Run explicitly against a deployed or local stack:
 *
 *   INDUHUB_LIVE_E2E=1 \
 *   INDUHUB_WEB_URL=https://<induhub-host> \
 *   INDUHUB_ADMIN_USER=admin INDUHUB_ADMIN_PASSWORD=<secret> \
 *   npx playwright test e2e/d5-edge-live.spec.ts
 *
 * The flow registers a throwaway node through the console, verifies the
 * one-time token, inspects the empty detail view, assigns an existing
 * unassigned driver instance when the tenant has one, rotates the token and
 * deletes the node through the admin API so reruns start clean.
 */

const LIVE = process.env.INDUHUB_LIVE_E2E === "1";
const ADMIN_USER = process.env.INDUHUB_ADMIN_USER ?? "admin";
const ADMIN_PASSWORD = process.env.INDUHUB_ADMIN_PASSWORD ?? "admin123";

test.describe("edge live acceptance", () => {
  test.skip(
    !LIVE,
    "Live edge acceptance is opt-in; set INDUHUB_LIVE_E2E=1 (and INDUHUB_WEB_URL / INDUHUB_ADMIN_USER / INDUHUB_ADMIN_PASSWORD).",
  );
  test.setTimeout(180_000);

  test("register, inspect, assign, rotate and clean up an edge node", async ({
    page,
    request,
  }) => {
    let nodeId: number | null = null;
    let assignedInstanceId: number | null = null;
    let deleted = false;

    // Preflight the admin login so a bad credential pair fails with an
    // actionable message instead of an opaque navigation timeout.
    const auth = { Authorization: `Bearer ${await adminToken(request)}` };

    const suffix = Date.now();
    const code = `E2E-EDGE-${suffix}`;
    const name = `E2E 边缘节点 ${suffix}`;

    try {
      // 1. Register a node through the console and read the one-time token.
      await login(page);
      await page.goto("/edge");
      await expect(page).toHaveURL(/\/edge$/);
      await expect(
        page.getByRole("heading", { name: "边缘", level: 1 }),
      ).toBeVisible();

      await page.getByTestId("edge-create-open").click();
      const createDialog = page
        .getByRole("dialog")
        .filter({ hasText: "新建边缘节点" });
      await expect(createDialog).toBeVisible();
      await createDialog.getByTestId("edge-code").fill(code);
      await createDialog.getByTestId("edge-name").fill(name);

      const createResponse = page.waitForResponse(
        (response) =>
          response.request().method() === "POST" &&
          new URL(response.url()).pathname === "/api/v1/edge/nodes",
      );
      await createDialog.getByTestId("edge-save").click();
      const created = await createResponse;
      expect(created.ok(), "创建边缘节点接口应返回成功").toBeTruthy();
      const createdPayload = (await created.json()) as {
        node: { id: number; code: string };
        token: string;
      };
      nodeId = createdPayload.node.id;
      expect(createdPayload.node.code).toBe(code);

      const tokenDialog = page
        .getByRole("dialog")
        .filter({ hasText: "边缘节点已创建" });
      await expect(
        tokenDialog,
        "创建节点后应出现一次性令牌对话框",
      ).toHaveCount(1);
      await expect(tokenDialog).toBeVisible();
      const createdToken = (
        await tokenDialog.getByTestId("one-time-secret").inputValue()
      ).trim();
      expect(
        createdToken.length,
        "创建节点后令牌对话框应显示非空令牌",
      ).toBeGreaterThan(0);
      expect(createdPayload.token).toBe(createdToken);

      await tokenDialog
        .getByRole("button", { name: "关闭", exact: true })
        .click();
      await expect(page.getByTestId("one-time-secret")).toHaveCount(0);

      // 2. Open the detail view: overview fields plus the empty instance tab.
      await page.goto(`/edge/${nodeId}`);
      const detail = page.getByTestId("edge-detail");
      await expect(detail).toContainText(code);
      await expect(detail.locator(".status-text").first()).toHaveText("离线");
      await expect(
        detail.locator(".meta-item").filter({ hasText: "期望修订" }),
      ).toContainText("#1");
      await expect(
        detail.locator(".meta-item").filter({ hasText: "已分配实例" }),
      ).toContainText("0");
      await expect(
        detail.locator(".meta-item").filter({ hasText: "最后在线" }),
      ).toContainText("从未上线");

      await page.getByRole("tab", { name: "实例" }).click();
      await expect(
        page.getByText("该节点还没有分配驱动实例", { exact: true }),
      ).toBeVisible();

      // 3. Assign the first unassigned driver instance when the tenant has one.
      const instancesResponse = await request.get(
        "/api/v1/driver-instances",
        { headers: auth },
      );
      if (!instancesResponse.ok()) {
        throw new Error(
          `读取驱动实例失败（HTTP ${instancesResponse.status()}）：请确认账号具有 driver.driver.read 权限。`,
        );
      }
      const instances = ((await instancesResponse.json()).items ?? []) as Array<{
        id: number;
        name: string;
        edge_node_id: number | null;
      }>;
      const candidate = instances.find(
        (instance) => instance.edge_node_id === null,
      );

      if (candidate) {
        assignedInstanceId = candidate.id;

        await page.getByTestId("edge-assign-open").click();
        const assignDialog = page.getByTestId("assign-instance-dialog");
        await expect(assignDialog).toBeVisible();
        await assignDialog
          .getByTestId(`assign-instance-option-${candidate.id}`)
          .click();

        const assignResponse = page.waitForResponse(
          (response) =>
            response.request().method() === "PUT" &&
            new URL(response.url()).pathname ===
              `/api/v1/edge/nodes/${nodeId}/instances/${candidate.id}`,
        );
        await assignDialog.getByTestId("assign-instance-save").click();
        expect(
          (await assignResponse).ok(),
          "分配实例接口应返回成功",
        ).toBeTruthy();
        await expect(assignDialog).toBeHidden();
        await expect(
          page
            .getByTestId("edge-instance-row")
            .filter({ hasText: candidate.name }),
        ).toBeVisible();

        // Assignment creates an install task; the tasks tab loads on demand.
        await page.getByRole("tab", { name: "任务" }).click();
        const taskRow = page
          .getByTestId("edge-task-row")
          .filter({ hasText: candidate.name });
        await expect(taskRow).toBeVisible();
        await expect(taskRow).toContainText("安装");

        // Unassign through the row action and its confirmation box.
        await page.getByRole("tab", { name: "实例" }).click();
        const instanceRow = page
          .getByTestId("edge-instance-row")
          .filter({ hasText: candidate.name });
        const unassignResponse = page.waitForResponse(
          (response) =>
            response.request().method() === "DELETE" &&
            new URL(response.url()).pathname ===
              `/api/v1/edge/nodes/${nodeId}/instances/${candidate.id}`,
        );
        await instanceRow.getByRole("button", { name: "解绑" }).click();
        await confirmMessageBox(page, "解绑");
        expect(
          (await unassignResponse).ok(),
          "解绑实例接口应返回成功",
        ).toBeTruthy();
        assignedInstanceId = null;
        await expect(
          page
            .getByTestId("edge-instance-row")
            .filter({ hasText: candidate.name }),
        ).toHaveCount(0);
      } else {
        test.info().annotations.push({
          type: "note",
          description:
            "当前租户没有未分配的驱动实例，跳过分配/任务/解绑验收。",
        });
      }

      // 4. Rotate the token once and confirm a fresh one-time secret.
      await page.getByRole("tab", { name: "概览" }).click();
      const rotateResponse = page.waitForResponse(
        (response) =>
          response.request().method() === "POST" &&
          new URL(response.url()).pathname ===
            `/api/v1/edge/nodes/${nodeId}/token/rotate`,
      );
      await page.getByTestId("edge-rotate-token").click();
      await confirmMessageBox(page, "轮换");
      const rotated = await rotateResponse;
      expect(rotated.ok(), "轮换令牌接口应返回成功").toBeTruthy();

      const rotateDialog = page
        .getByRole("dialog")
        .filter({ hasText: "节点令牌已轮换" });
      await expect(rotateDialog).toBeVisible();
      const rotatedToken = (
        await rotateDialog.getByTestId("one-time-secret").inputValue()
      ).trim();
      expect(
        rotatedToken.length,
        "轮换后令牌对话框应显示非空新令牌",
      ).toBeGreaterThan(0);
      expect(
        rotatedToken,
        "轮换后令牌应不同于创建时的令牌",
      ).not.toBe(createdToken);
      await rotateDialog
        .getByRole("button", { name: "关闭", exact: true })
        .click();
      await expect(page.getByTestId("one-time-secret")).toHaveCount(0);

      // 5. Delete the node through the admin API so the tenant stays clean.
      const cleanup = await request.delete(`/api/v1/edge/nodes/${nodeId}`, {
        headers: auth,
      });
      expect(cleanup.status(), "删除边缘节点应返回 204").toBe(204);
      deleted = true;
    } finally {
      if (!deleted && nodeId !== null) {
        if (assignedInstanceId !== null) {
          await request
            .delete(
              `/api/v1/edge/nodes/${nodeId}/instances/${assignedInstanceId}`,
              { headers: auth },
            )
            .catch(() => undefined);
        }
        await request
          .delete(`/api/v1/edge/nodes/${nodeId}`, { headers: auth })
          .catch(() => undefined);
      }
    }
  });
});

async function login(page: Page): Promise<void> {
  await page.goto("/login");
  await page.getByPlaceholder("用户名").fill(ADMIN_USER);
  await page.getByPlaceholder("密码").fill(ADMIN_PASSWORD);
  await page.getByRole("button", { name: "登录" }).click();
  await expect(page).toHaveURL(/\/overview/);
}

async function adminToken(request: APIRequestContext): Promise<string> {
  const response = await request.post("/api/v1/auth/login", {
    data: { username: ADMIN_USER, password: ADMIN_PASSWORD },
  });
  if (!response.ok()) {
    throw new Error(
      `管理员登录失败（HTTP ${response.status()}）：请检查 INDUHUB_ADMIN_USER / INDUHUB_ADMIN_PASSWORD。`,
    );
  }
  return (await response.json()).access_token as string;
}

/** Confirm an Element Plus message box by visible button text. */
async function confirmMessageBox(
  page: Page,
  buttonText: string,
): Promise<void> {
  const box = page.locator(".el-message-box");
  await expect(box).toBeVisible();
  await box
    .locator(".el-message-box__btns button")
    .filter({ hasText: buttonText })
    .first()
    .click();
}
