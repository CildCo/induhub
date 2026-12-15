import { expect, test, type Page } from "@playwright/test";

/**
 * D22 device package console, with a mocked control plane.
 *
 * Covers: the package list summary, the create dialog's valid sample manifest
 * being POSTed as-is, and the install dialog sending the chosen site and
 * rendering the created/skipped/errors sections.
 */

const ME = {
  id: 1,
  username: "package-admin",
  email: null,
  status: "active",
  tenant_id: 1,
  tenant_code: "acme",
  tenant_name: "Acme",
  is_platform_admin: false,
  permissions: [
    "overview.overview.read",
    "device.device.read",
    "device.device.write",
    "dashboard.dashboard.read",
    "rule.rule.read",
  ],
  scope: {
    site_ids: null,
    asset_ids: null,
    device_ids: null,
    group_ids: null,
  },
};

const PACKAGE = {
  id: 1,
  code: "PKG-1",
  name: "演示设备包",
  description: "温度传感器接入包",
  device_count: 2,
  point_count: 1,
  has_dashboard: true,
  rule_count: 1,
  created_at: "2026-11-26T08:30:00Z",
};

const SITE = {
  id: 1,
  code: "SITE-1",
  name: "一号站点",
  timezone: "Asia/Shanghai",
};

const INSTALL_RESULT = {
  created: {
    product_id: 10,
    device_ids: [11, 12],
    point_count: 2,
    dashboard_id: 13,
    rule_ids: [14],
  },
  skipped: [
    { type: "product", code: "P1", reason: "exists" },
    { type: "device", code: "D1", reason: "exists" },
    { type: "dashboard", code: "dash-1", reason: "exists" },
  ],
  errors: [
    {
      type: "rule",
      name: "高温",
      error: "规则名称冲突",
      error_code: "CONFLICT_RULE_NAME",
    },
  ],
};

interface CapturedRequest {
  method: string;
  path: string;
  body: unknown;
}

async function mockPackages(
  page: Page,
): Promise<{ requests: CapturedRequest[] }> {
  const requests: CapturedRequest[] = [];

  await page.addInitScript(() => {
    localStorage.setItem("induhub_token", "e2e-mock-token");
  });

  await page.route("**/api/v1/**", (route) => {
    const request = route.request();
    const method = request.method();
    const path = new URL(request.url()).pathname;
    let body: unknown = null;
    if (method === "POST" || method === "PUT" || method === "PATCH") {
      try {
        body = request.postDataJSON();
      } catch {
        body = null;
      }
    }
    if (!path.endsWith("/api/v1/me")) {
      requests.push({ method, path, body });
    }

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
      limit: 20,
    });

    if (path.endsWith("/api/v1/me")) return json(200, ME);

    if (path === "/api/v1/device-packages" && method === "GET") {
      return json(200, {
        items: [PACKAGE],
        total: 1,
        page: 1,
        limit: 50,
      });
    }
    if (path === "/api/v1/device-packages" && method === "POST") {
      const payload = (body ?? {}) as { code?: string; name?: string };
      return json(201, {
        ...PACKAGE,
        id: 2,
        code: payload.code ?? "PKG-NEW",
        name: payload.name ?? "新设备包",
        device_count: 1,
        point_count: 1,
        rule_count: 1,
        manifest: {},
        created_by: 1,
      });
    }
    if (
      path === "/api/v1/device-packages/1/install" &&
      method === "POST"
    ) {
      return json(200, INSTALL_RESULT);
    }
    if (path === "/api/v1/sites" && method === "GET") {
      return json(200, pageOf([SITE]));
    }

    return json(200, pageOf([]));
  });

  return { requests };
}

test("package list renders counts, dashboard badge and created time", async ({
  page,
}) => {
  await mockPackages(page);
  await page.goto("/system/packages");

  await expect(page.getByTestId("package-row")).toHaveCount(1);
  const row = page.getByTestId("package-row");
  await expect(row.getByTestId("package-name")).toHaveText("演示设备包");
  await expect(row.getByTestId("package-code")).toHaveText("PKG-1");
  await expect(row.getByTestId("package-device-count")).toHaveText("2");
  await expect(row.getByTestId("package-point-count")).toHaveText("1");
  await expect(row.getByTestId("package-rule-count")).toHaveText("1");
  await expect(row.getByTestId("package-dashboard-badge")).toHaveText(
    "包含看板",
  );
  await expect(row.getByTestId("package-created")).toContainText("2026");
  await expect(row.getByTestId("package-install")).toBeVisible();
  await expect(row.getByTestId("package-delete")).toBeVisible();
});

test("create dialog sample parses and POSTs the manifest", async ({ page }) => {
  const mock = await mockPackages(page);
  await page.goto("/system/packages");
  await expect(page.getByTestId("package-row")).toHaveCount(1);

  await page.getByTestId("package-open-create").click();
  await expect(page).toHaveURL(/\/admin\/packages\/new$/);
  const dialog = page.getByTestId("package-create-dialog");
  await expect(dialog).toBeVisible();
  await dialog.getByTestId("package-advanced").click();

  const manifestEditor = dialog.locator(
    '[data-testid="package-manifest"] textarea',
  );
  await expect(manifestEditor).toHaveValue(/"code": "TEMP-SENSOR"/);
  await expect(manifestEditor).toHaveValue(/"type": "timeseries"/);

  await dialog.getByTestId("package-code-input").fill("PKG-NEW");
  await dialog.getByTestId("package-name-input").fill("新设备包");
  await dialog
    .getByTestId("package-description-input")
    .fill("由示例模板创建");

  const createRequest = page.waitForRequest(
    (request) =>
      request.method() === "POST" &&
      new URL(request.url()).pathname === "/api/v1/device-packages",
  );
  await dialog.getByTestId("package-create-submit").click();
  const request = await createRequest;

  expect(request.postDataJSON()).toMatchObject({
    code: "PKG-NEW",
    name: "新设备包",
    description: "由示例模板创建",
    manifest: {
      product: { code: "TEMP-SENSOR", name: "温度传感器产品" },
      devices: [{ code: "TEMP-001", name: "温度传感器 01" }],
      points: [
        {
          code: "temperature",
          name: "温度",
          data_type: "number",
          unit: "°C",
        },
      ],
      dashboard: { code: "temp-dashboard" },
      rules: [{ name: "温度过高" }],
    },
  });

  await expect
    .poll(() =>
      mock.requests.some(
        (item) =>
          item.method === "POST" && item.path === "/api/v1/device-packages",
      ),
    )
    .toBe(true);
  await expect(page.getByTestId("packages-action-message")).toContainText(
    "已创建设备包",
  );
});

test("manifest formatter pretty-prints valid JSON", async ({ page }) => {
  await mockPackages(page);
  await page.goto("/system/packages");
  await page.getByTestId("package-open-create").click();
  const dialog = page.getByTestId("package-create-dialog");
  await dialog.getByTestId("package-advanced").click();
  const editor = dialog
    .getByTestId("package-manifest")
    .locator("textarea");
  await editor.fill('{"product":{"code":"TEMP-SENSOR","name":"温度传感器产品"}}');
  await dialog.getByRole("button", { name: "格式化" }).click();
  await expect(editor).toHaveValue(/"product": \{\r?\n/);
});

test("install posts the chosen site and renders created, skipped and errors", async ({
  page,
}) => {
  const mock = await mockPackages(page);
  await page.goto("/system/packages");
  await expect(page.getByTestId("package-row")).toHaveCount(1);

  const sitesRequest = page.waitForRequest(
    (request) =>
      request.method() === "GET" &&
      new URL(request.url()).pathname === "/api/v1/sites",
  );
  await page.getByTestId("package-install").click();
  const dialog = page.getByTestId("package-install-dialog");
  await expect(dialog).toBeVisible();
  await expect(dialog).toContainText("已存在的产品、设备、点位、看板或规则编码会自动跳过");
  await sitesRequest;

  await dialog.getByTestId("package-install-site").click();
  await page
    .locator(".el-select-dropdown__item:visible")
    .filter({ hasText: /一号站点/ })
    .click();

  const installRequest = page.waitForRequest(
    (request) =>
      request.method() === "POST" &&
      new URL(request.url()).pathname ===
        "/api/v1/device-packages/1/install",
  );
  await dialog.getByTestId("package-install-submit").click();
  const request = await installRequest;

  expect(request.postDataJSON()).toEqual({ site_id: 1 });

  await expect(dialog.getByTestId("package-install-result")).toBeVisible();
  await expect(dialog.getByTestId("package-install-created")).toContainText(
    "2 台",
  );
  await expect(dialog.getByTestId("package-install-created")).toContainText(
    "#11",
  );
  await expect(dialog.getByTestId("package-install-skipped-row")).toHaveCount(
    3,
  );
  await expect(
    dialog.getByTestId("package-install-skipped-row").filter({
      hasText: /产品 P1/,
    }),
  ).toBeVisible();
  await expect(dialog.getByTestId("package-install-error-row")).toHaveCount(1);
  await expect(
    dialog.getByTestId("package-install-error-row"),
  ).toContainText("规则 高温");
  await expect(
    dialog.getByTestId("package-install-error-row"),
  ).toContainText("规则名称冲突");

  await expect(dialog.getByRole("link", { name: "设备" })).toBeVisible();
  await expect(dialog.getByRole("link", { name: "看板" })).toBeVisible();
  await expect(dialog.getByRole("link", { name: "规则" })).toBeVisible();

  await expect(page.getByTestId("packages-action-error")).toContainText(
    "1 项失败",
  );
  expect(mock.requests.some((item) => item.path === "/api/v1/sites")).toBe(
    true,
  );
});
