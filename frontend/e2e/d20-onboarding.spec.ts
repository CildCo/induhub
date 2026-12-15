import { expect, test, type Locator, type Page } from "@playwright/test";

/**
 * D20 device onboarding and commissioning console, with a mocked control plane.
 *
 * Covers: CSV header mapping with per-row results, the commissioning tab with
 * copyable endpoints and pass/fail checks, and the protocol gallery presetting
 * the existing driver-registration form (never a second driver system).
 */

const ADMIN_ME = {
  id: 1,
  username: "admin",
  email: "admin@example.com",
  status: "active",
  tenant_id: 1,
  tenant_code: "acme",
  tenant_name: "Acme",
  is_platform_admin: false,
  permissions: [
    "overview.overview.read",
    "device.device.read",
    "device.device.write",
    "device.point.write",
    "device.credential.write",
    "driver.driver.read",
    "driver.driver.write",
  ],
  scope: {
    site_ids: null,
    asset_ids: null,
    device_ids: null,
    group_ids: null,
  },
};

const DEVICE = {
  id: 1,
  code: "DEV-001",
  name: "一号设备",
  product_id: 1,
  site_id: 1,
  asset_id: null,
  lifecycle_status: "active",
  connectivity_status: "online",
  model_version_id: null,
};

const PRODUCT = {
  id: 1,
  code: "PROD-1",
  name: "演示产品",
  category: null,
  thing_model: {},
  profile: {},
  auto_activate: true,
  current_model_version_id: null,
};

const SITE = { id: 1, code: "SITE-1", name: "一号站点", timezone: "Asia/Shanghai" };

const COMMISSIONING = {
  device: {
    id: 1,
    code: "DEV-001",
    name: "一号设备",
    lifecycle_status: "active",
    connectivity_status: "online",
  },
  endpoints: {
    http_ingest: "/api/v1/ingest/http/DEV-001",
    mqtt_topic: "iot/v1/acme/DEV-001/telemetry",
    mqtt_unqualified_topic: "iot/v1/DEV-001/telemetry",
  },
  checks: {
    active: true,
    credential: true,
    telemetry: true,
    command: false,
    shadow: false,
  },
  latest_received_at: "2026-11-26T08:30:00Z",
  last_command_status: null,
  credential_count: 2,
};

interface CapturedRequest {
  method: string;
  path: string;
  body: unknown;
}

async function mockOnboarding(page: Page): Promise<{ requests: CapturedRequest[] }> {
  const requests: CapturedRequest[] = [];

  await page.addInitScript(() => {
    localStorage.setItem("induhub_token", "e2e-mock-token");
  });

  await page.route("**/api/v1/**", async (route) => {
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

    if (path.endsWith("/api/v1/me")) return json(200, ADMIN_ME);

    if (path === "/api/v1/devices/import" && method === "POST") {
      return json(200, {
        items: [
          { row: 1, code: "IMP-001", status: "created", device_id: 2 },
          {
            row: 2,
            code: "IMP-002",
            status: "failed",
            device_id: null,
            error: "设备编码已存在",
          },
        ],
        created: 1,
        skipped: 0,
        failed: 1,
      });
    }
    if (path === "/api/v1/devices/1/commissioning" && method === "GET") {
      return json(200, COMMISSIONING);
    }
    if (path === "/api/v1/devices/1/points/import" && method === "POST") {
      return json(200, { items: [], created: 0, skipped: 0, failed: 0 });
    }
    if (path === "/api/v1/devices/1/points" && method === "GET") {
      return json(200, pageOf([]));
    }
    if (path === "/api/v1/devices/1/latest" && method === "GET") {
      return json(200, pageOf([]));
    }
    if (path === "/api/v1/devices/1" && method === "GET") {
      return json(200, DEVICE);
    }
    if (path === "/api/v1/devices" && method === "GET") {
      return json(200, pageOf([DEVICE]));
    }
    if (path === "/api/v1/products" && method === "GET") {
      return json(200, pageOf([PRODUCT]));
    }
    if (path === "/api/v1/sites" && method === "GET") {
      return json(200, pageOf([SITE]));
    }
    if (path === "/api/v1/drivers" && method === "GET") {
      return json(200, pageOf([]));
    }
    if (path === "/api/v1/driver-instances" && method === "GET") {
      return json(200, pageOf([]));
    }

    return json(200, pageOf([]));
  });

  return { requests };
}

async function chooseMapping(
  page: Page,
  dialog: Locator,
  field: string,
  option: string,
): Promise<void> {
  await dialog.getByTestId(`device-import-map-${field}`).click();
  await page
    .locator(".el-select-dropdown__item:visible")
    .filter({ hasText: new RegExp(`^${option}$`) })
    .click();
  await expect(page.locator(".el-select-dropdown:visible")).toHaveCount(0);
}

test("device import maps CSV headers and shows created and failed rows", async ({
  page,
}) => {
  const mock = await mockOnboarding(page);
  await page.goto("/devices");
  await expect(page.getByTestId("device-row")).toHaveCount(1);

  await page.getByTestId("device-import-open").click();
  const dialog = page.getByTestId("device-import-dialog");
  await expect(dialog).toBeVisible();

  const csv = [
    "c1,c2,c3,c4",
    "IMP-001,导入设备一,PROD-1,SITE-1",
    "IMP-002,导入设备二,PROD-1,SITE-1",
  ].join("\n");
  await dialog.getByTestId("device-import-file").setInputFiles({
    name: "devices.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(csv, "utf-8"),
  });

  await expect(dialog.getByTestId("device-import-preview")).toContainText(
    "IMP-001",
  );
  await expect(dialog.getByTestId("device-import-map-code")).toContainText(
    "未映射",
  );
  await chooseMapping(page, dialog, "code", "c1");
  await chooseMapping(page, dialog, "name", "c2");
  await chooseMapping(page, dialog, "product_code", "c3");
  await chooseMapping(page, dialog, "site_code", "c4");
  await dialog.getByTestId("device-import-skip-existing").click();
  await dialog.getByTestId("device-import-submit").click();

  await expect(dialog.getByTestId("device-import-summary")).toContainText(
    "已创建 1",
  );
  await expect(dialog.getByTestId("device-import-summary")).toContainText(
    "失败 1",
  );
  await expect(dialog.getByTestId("device-import-result-row")).toHaveCount(2);
  await expect(
    dialog
      .getByTestId("device-import-result-row")
      .filter({ hasText: "IMP-002" }),
  ).toContainText("设备编码已存在");
  await expect(
    dialog
      .getByTestId("device-import-result-row")
      .filter({ hasText: "IMP-001" }),
  ).toContainText("已创建");

  const importRequest = mock.requests.find(
    (item) =>
      item.method === "POST" && item.path === "/api/v1/devices/import",
  );
  expect(importRequest).toBeTruthy();
  expect(importRequest?.body).toMatchObject({
    csv,
    skip_existing: true,
    mapping: {
      code: "c1",
      name: "c2",
      product_code: "c3",
      site_code: "c4",
    },
  });
});

test("commissioning tab shows checks and copies an endpoint", async ({
  page,
}) => {
  await mockOnboarding(page);
  await page.context().grantPermissions(["clipboard-read", "clipboard-write"]);

  await page.goto("/devices/1?tab=commissioning");
  await expect(page.getByTestId("device-commissioning")).toBeVisible();

  await expect(page.getByTestId("commissioning-check-active")).toContainText(
    "通过",
  );
  await expect(page.getByTestId("commissioning-check-credential")).toContainText(
    "通过",
  );
  await expect(page.getByTestId("commissioning-check-command")).toContainText(
    "未通过",
  );
  await expect(page.getByTestId("commissioning-check-shadow")).toContainText(
    "未通过",
  );
  await expect(
    page.getByTestId("commissioning-credential-count"),
  ).toContainText("2");
  await expect(
    page.getByTestId("commissioning-endpoint-http_ingest"),
  ).toContainText("/api/v1/ingest/http/DEV-001");

  await page.getByTestId("commissioning-copy-http_ingest").click();
  await expect(page.getByTestId("commissioning-copy-http_ingest")).toHaveText(
    "已复制",
  );
  // The tab links back into the existing credential and telemetry panels.
  await page.getByTestId("commissioning-link-credentials").click();
  await expect(page).toHaveURL(/tab=credentials/);
});

test("protocol gallery presets the existing driver form", async ({ page }) => {
  await mockOnboarding(page);
  await page.goto("/connections");
  await page.getByRole("tab", { name: "驱动包" }).click();
  await expect(page.getByTestId("drivers-card")).toBeVisible();

  await page.getByTestId("driver-gallery-open").click();
  const gallery = page.getByTestId("driver-gallery");
  await expect(gallery).toBeVisible();
  await expect(gallery.getByTestId("driver-gallery-card")).toHaveCount(4);

  await page.getByTestId("driver-gallery-use-modbus-tcp").click();
  const form = page.getByTestId("driver-form-dialog");
  await expect(form).toBeVisible();

  const summary = form.getByTestId("driver-summary");
  await expect(summary).toContainText("modbus-tcp");
  await expect(summary).toContainText("Modbus");
  await expect(form.getByTestId("driver-checksum")).toHaveValue("");

  // Manual registration stays available and opens the blank template again.
  await form.getByRole("button", { name: "取消" }).click();
  await expect(form).toBeHidden();
  await page.getByRole("button", { name: "注册驱动" }).click();
  const manual = page.getByTestId("driver-form-dialog");
  await expect(manual).toBeVisible();
  await expect(manual.getByTestId("driver-summary")).toContainText("my-driver");
  await expect(manual.getByTestId("driver-checksum")).toHaveValue("");
});
