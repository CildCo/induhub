import {
  expect,
  test,
  type APIRequestContext,
  type Locator,
  type Page,
} from "@playwright/test";

/**
 * Live dashboard acceptance against a real backend and web build.
 *
 * Skipped by default so the mocked `d4-dashboards.spec.ts` suite stays the
 * deterministic local gate. Run explicitly against a deployed or local stack:
 *
 *   INDUHUB_LIVE_E2E=1 \
 *   INDUHUB_WEB_URL=https://<induhub-host> \
 *   INDUHUB_ADMIN_USER=admin INDUHUB_ADMIN_PASSWORD=<secret> \
 *   npx playwright test e2e/d4-dashboards-live.spec.ts
 *
 * The flow creates one dashboard, exercises the editor, preview, share,
 * revoke and delete paths, and leaves no dashboard behind (best-effort API
 * cleanup on failure in addition to the UI delete).
 */

const LIVE = process.env.INDUHUB_LIVE_E2E === "1";
const ADMIN_USER = process.env.INDUHUB_ADMIN_USER ?? "admin";
const ADMIN_PASSWORD = process.env.INDUHUB_ADMIN_PASSWORD ?? "admin123";

test.describe("dashboard live acceptance", () => {
  test.skip(
    !LIVE,
    "Live dashboard acceptance is opt-in; set INDUHUB_LIVE_E2E=1 (and INDUHUB_WEB_URL / INDUHUB_ADMIN_USER / INDUHUB_ADMIN_PASSWORD).",
  );
  test.setTimeout(180_000);

  test("create, edit, preview, share and revoke a dashboard through the UI", async ({
    page,
    request,
    browser,
  }) => {
    let dashboardId: number | null = null;
    let deleted = false;

    const auth = { Authorization: `Bearer ${await adminToken(request)}` };

    // Preflight through the API so a tenant without seed data fails with a
    // clear message instead of an opaque dropdown timeout.
    const target = await firstDeviceWithPoint(request, auth);

    const suffix = Date.now();
    const name = `E2E 看板 ${suffix}`;
    const code = `e2e-live-${suffix}`;

    try {
      // 1. Login and create the dashboard through the list dialog.
      await login(page);
      await page.goto("/dashboards");
      await expect(
        page.getByRole("heading", { name: "看板", level: 1 }),
      ).toBeVisible();

      await page.getByTestId("dashboard-create-open").click();
      const createDialog = page.getByRole("dialog");
      await expect(
        createDialog.getByText("新建看板", { exact: true }),
      ).toBeVisible();
      await createDialog.getByTestId("dashboard-name").fill(name);
      await createDialog.getByTestId("dashboard-code").fill(code);
      await createDialog
        .getByTestId("dashboard-description")
        .fill("E2E 实时验收看板");

      const createResponse = page.waitForResponse(
        (response) =>
          response.request().method() === "POST" &&
          new URL(response.url()).pathname === "/api/v1/dashboards",
      );
      await createDialog.getByTestId("dashboard-save").click();
      const created = await createResponse;
      expect(created.ok(), "创建看板接口应返回成功").toBeTruthy();
      dashboardId = (await created.json()).id as number;
      await expect(page.getByRole("dialog")).toHaveCount(0);

      const card = page.getByTestId("dashboard-card").filter({ hasText: code });
      await expect(card).toBeVisible();

      // 2. Open the editor and add a trend widget bound to a real device/point.
      await card.getByTestId("dashboard-edit").click();
      await expect(page).toHaveURL(new RegExp(`/dashboards/${dashboardId}/edit$`));
      await expect(page.getByTestId("dashboard-editor")).toBeVisible();
      await expect(page.getByTestId("editor-name")).toHaveValue(name);

      await page.getByTestId("palette-timeseries").click();
      const canvasWidget = page.getByTestId("canvas-widget");
      await expect(canvasWidget).toHaveCount(1);
      await expect(canvasWidget).toHaveAttribute("data-widget-type", "timeseries");

      const pointsResponse = page.waitForResponse(
        (response) =>
          response.request().method() === "GET" &&
          new URL(response.url()).pathname.endsWith(
            `/api/v1/devices/${target.device.id}/points`,
          ),
      );
      await chooseOption(page, "prop-device", target.device.code);
      await pointsResponse;

      await chooseMultiOption(page, "prop-points", target.point.code);
      await chooseOption(page, "prop-range", "最近 1 小时");

      // 3. Save and assert success before leaving the editor.
      const saveResponse = page.waitForResponse(
        (response) =>
          response.request().method() === "PUT" &&
          new URL(response.url()).pathname === `/api/v1/dashboards/${dashboardId}`,
      );
      await page.getByTestId("dashboard-save").click();
      const saved = await saveResponse;
      expect(saved.ok(), "保存看板接口应返回成功").toBeTruthy();
      await expect(page.getByTestId("editor-saved")).toContainText("已保存");
      await expect(page.getByTestId("editor-dirty")).toHaveCount(0);

      await page.getByTestId("editor-preview").click();
      await expect(page).toHaveURL(new RegExp(`/dashboards/${dashboardId}$`));
      await expect(page.getByTestId("preview-name")).toHaveText(name);
      await expectNoWidgetError(page);

      // 4. Reload the preview and confirm the widget persisted.
      await page.reload();
      await expect(page.getByTestId("preview-name")).toHaveText(name);
      await expect(page.getByTestId("stage-widget")).toHaveCount(1);
      await expect(page.getByTestId("widget-frame").first()).toBeVisible();
      await expectNoWidgetError(page);

      // 5. Generate a share link from the preview dialog.
      const shareResponse = page.waitForResponse(
        (response) =>
          response.request().method() === "POST" &&
          new URL(response.url()).pathname ===
            `/api/v1/dashboards/${dashboardId}/share`,
      );
      await page.getByTestId("preview-share").click();
      await expect(page.getByTestId("dashboard-share-dialog")).toBeVisible();
      await page.getByTestId("dashboard-share-regenerate").click();
      const shared = await shareResponse;
      expect(shared.ok(), "生成分享链接接口应返回成功").toBeTruthy();
      const sharePayload = (await shared.json()) as {
        token: string;
        url_path: string;
      };
      expect(sharePayload.token).toBeTruthy();

      const linkInput = page.getByTestId("dashboard-share-link");
      await expect(linkInput).toBeVisible();
      // Exercise the copy action, then read the same link text from the input
      // so the public context navigates to exactly what an operator would copy.
      await page.getByTestId("dashboard-share-copy").click();
      const linkText = await readControlValue(linkInput);
      expect(linkText).toContain(`/share/dashboards/${sharePayload.token}`);
      const shareUrl = linkText.trim();

      // A fresh context has no storage, so this proves the public page does
      // not depend on the logged-in session.
      const publicContext = await browser.newContext();
      try {
        const publicPage = await publicContext.newPage();
        await publicPage.goto(shareUrl);
        await expect(publicPage.getByTestId("public-dashboard-name")).toHaveText(
          name,
        );
        await expect(publicPage.getByTestId("dashboard-stage")).toBeVisible();
        await expect(publicPage.getByTestId("stage-widget").first()).toBeVisible();
        await expect(publicPage.getByTestId("public-dashboard-unavailable")).toHaveCount(
          0,
        );
        await expect(publicPage.getByTestId("rail")).toHaveCount(0);

        // 6. Revoke, then reload the public URL in the same fresh context.
        const revokeResponse = page.waitForResponse(
          (response) =>
            response.request().method() === "POST" &&
            new URL(response.url()).pathname ===
              `/api/v1/dashboards/${dashboardId}/share/revoke`,
        );
        await page.getByTestId("dashboard-share-revoke").click();
        await confirmMessageBox(page, "撤销");
        const revoked = await revokeResponse;
        expect(revoked.ok(), "撤销分享接口应返回成功").toBeTruthy();

        await publicPage.reload();
        await expect(
          publicPage.getByTestId("public-dashboard-unavailable"),
        ).toBeVisible();
        await expect(publicPage.getByTestId("rail")).toHaveCount(0);
      } finally {
        await publicContext.close();
      }

      // 7. Delete the dashboard through the list action and confirmation.
      await page.goto("/dashboards");
      const liveCard = page
        .getByTestId("dashboard-card")
        .filter({ hasText: code });
      await expect(liveCard).toBeVisible();
      const deleteResponse = page.waitForResponse(
        (response) =>
          response.request().method() === "DELETE" &&
          new URL(response.url()).pathname ===
            `/api/v1/dashboards/${dashboardId}`,
      );
      await liveCard.getByTestId("dashboard-more").click();
      await page
        .locator(".el-dropdown-menu:visible")
        .getByTestId("dashboard-delete")
        .click();
      await confirmMessageBox(page, "删除");
      expect((await deleteResponse).status()).toBe(204);
      deleted = true;
      await expect(liveCard).toHaveCount(0);
    } finally {
      // Best-effort cleanup: never leave a live tenant with an E2E dashboard.
      if (dashboardId !== null && !deleted) {
        await request
          .delete(`/api/v1/dashboards/${dashboardId}`, { headers: auth })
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

interface TargetDevice {
  device: { id: number; code: string; name: string };
  point: { code: string; name: string };
}

/**
 * Return the first device that has at least one point. Failing here produces a
 * message an operator can act on (seed a device and point in the tenant).
 */
async function firstDeviceWithPoint(
  request: APIRequestContext,
  headers: Record<string, string>,
): Promise<TargetDevice> {
  const devicesResponse = await request.get("/api/v1/devices", { headers });
  if (!devicesResponse.ok()) {
    throw new Error(
      `读取设备列表失败（HTTP ${devicesResponse.status()}）：请确认账号具有设备读取权限。`,
    );
  }
  const devices = ((await devicesResponse.json()).items ?? []) as Array<{
    id: number;
    code: string;
    name: string;
  }>;
  if (devices.length === 0) {
    throw new Error(
      "当前租户没有设备，无法执行看板在线验收；请先接入或创建至少一台设备和点位。",
    );
  }

  for (const device of devices) {
    const pointsResponse = await request.get(
      `/api/v1/devices/${device.id}/points`,
      { headers },
    );
    if (!pointsResponse.ok()) continue;
    const points = ((await pointsResponse.json()).items ?? []) as Array<{
      code: string;
      name: string;
    }>;
    if (points.length > 0) {
      return { device, point: points[0] };
    }
  }

  throw new Error(
    "当前租户的所有设备都没有点位，无法绑定趋势组件；请先为至少一台设备同步或创建点位。",
  );
}

/** Open an Element Plus select and click the first option containing `label`. */
async function chooseOption(
  page: Page,
  testId: string,
  label: string,
): Promise<void> {
  await expect(page.locator(".el-select-dropdown:visible")).toHaveCount(0);
  await page.getByTestId(testId).click();
  await expect(page.locator(".el-select-dropdown:visible")).toHaveCount(1);
  const option = page
    .locator(".el-select-dropdown:visible .el-select-dropdown__item:visible")
    .filter({ hasText: label })
    .first();
  await expect(
    option,
    `下拉框 ${testId} 没有包含「${label}」的选项`,
  ).toBeVisible({ timeout: 15_000 });
  await option.click();
  await expect(page.locator(".el-select-dropdown:visible")).toHaveCount(0);
}

/** Select one option in a multiple select, then close the open dropdown. */
async function chooseMultiOption(
  page: Page,
  testId: string,
  label: string,
): Promise<void> {
  await expect(page.locator(".el-select-dropdown:visible")).toHaveCount(0);
  await page.getByTestId(testId).click();
  await expect(page.locator(".el-select-dropdown:visible")).toHaveCount(1);
  const option = page
    .locator(".el-select-dropdown:visible .el-select-dropdown__item:visible")
    .filter({ hasText: label })
    .first();
  await expect(
    option,
    `下拉框 ${testId} 没有包含「${label}」的选项`,
  ).toBeVisible({ timeout: 15_000 });
  await option.click();
  await page.keyboard.press("Escape");
  await expect(page.locator(".el-select-dropdown:visible")).toHaveCount(0);
}

/**
 * Element Plus forwards data-testid to either the wrapper or the inner input,
 * so read whichever actually holds the value.
 */
async function readControlValue(control: Locator): Promise<string> {
  const inner = control.locator("input");
  if ((await inner.count()) > 0) return inner.first().inputValue();
  return control.inputValue();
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

/**
 * Wait for the trend widget to settle into a chart or an explicit empty state,
 * and reject an error state. Seed data may legitimately be empty, so a chart
 * is not mandatory, but a backend error is a failure.
 */
async function expectNoWidgetError(page: Page): Promise<void> {
  const frame = page.getByTestId("widget-frame").first();
  await expect(frame).toBeVisible();
  await expect(frame.locator(".spinner")).toHaveCount(0, { timeout: 30_000 });
  await expect(frame.locator(".state-error")).toHaveCount(0);
  await expect(page.getByTestId("preview-error")).toHaveCount(0);

  const chart = page.getByTestId("trend-chart");
  const empty = frame.locator(".state-empty");
  const hasChart = await chart.first().isVisible().catch(() => false);
  const hasEmpty = await empty.first().isVisible().catch(() => false);
  expect(
    hasChart || hasEmpty,
    "趋势组件应显示图表或明确的空状态，不能停留在加载或错误状态",
  ).toBeTruthy();
}
