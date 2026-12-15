import { expect, test, type Page } from "@playwright/test";

/**
 * D33 device onboarding wizard, with a mocked control plane.
 *
 * Covers the three-step wizard (basics, optional credential, review/create),
 * the one-time handoff card, and the connectivity drawer it opens. The fast
 * create dialog keeps its own coverage in d2/d20 and is not touched here.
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
  ],
  scope: {
    site_ids: null,
    asset_ids: null,
    device_ids: null,
    group_ids: null,
  },
};

const PRODUCT = {
  id: 1,
  code: "PROD-1",
  name: "演示产品",
  category: null,
  thing_model: {},
  profile: {},
  auto_activate: false,
  current_model_version_id: null,
};

const SITE = { id: 1, code: "SITE-1", name: "一号站点", timezone: "Asia/Shanghai" };

const EXISTING_DEVICE = {
  id: 1,
  code: "DEV-OLD",
  name: "已有设备",
  product_id: 1,
  site_id: 1,
  asset_id: null,
  lifecycle_status: "pre_registered",
  connectivity_status: "offline",
  model_version_id: null,
};

const SECRET = "onboard-secret-123";

const COMMISSIONING = {
  device: {
    id: 2,
    code: "DEV-NEW",
    name: "新设备",
    lifecycle_status: "pre_registered",
    connectivity_status: "offline",
  },
  endpoints: {
    http_ingest: "/api/v1/ingest/http/DEV-NEW",
    mqtt_topic: "iot/v1/acme/DEV-NEW/telemetry",
    mqtt_unqualified_topic: "iot/v1/DEV-NEW/telemetry",
  },
  checks: {
    active: true,
    credential: true,
    telemetry: false,
    command: false,
    shadow: false,
  },
  latest_received_at: null,
  last_command_status: null,
  credential_count: 1,
};

interface CapturedRequest {
  method: string;
  path: string;
  body: unknown;
}

async function mockOnboarding(page: Page): Promise<{
  requests: CapturedRequest[];
  readonly commissioningRequests: number;
}> {
  const state = { requests: [] as CapturedRequest[], commissioningRequests: 0 };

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
      state.requests.push({ method, path, body });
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

    if (path === "/api/v1/devices" && method === "GET") {
      return json(200, pageOf([EXISTING_DEVICE]));
    }
    if (path === "/api/v1/products" && method === "GET") {
      return json(200, pageOf([PRODUCT]));
    }
    if (path === "/api/v1/sites" && method === "GET") {
      return json(200, pageOf([SITE]));
    }
    if (path === "/api/v1/devices" && method === "POST") {
      const payload = (body ?? {}) as {
        code?: string;
        name?: string;
        product_id?: number;
        site_id?: number | null;
        asset_id?: number | null;
      };
      return json(201, {
        ...EXISTING_DEVICE,
        id: 2,
        code: payload.code ?? "DEV-NEW",
        name: payload.name ?? "新设备",
        product_id: payload.product_id ?? PRODUCT.id,
        site_id: payload.site_id ?? null,
        asset_id: payload.asset_id ?? null,
      });
    }
    if (path === "/api/v1/devices/2/credentials" && method === "POST") {
      return json(201, { credential_id: 9, secret: SECRET });
    }
    if (path === "/api/v1/devices/2/commissioning" && method === "GET") {
      state.commissioningRequests += 1;
      return json(200, COMMISSIONING);
    }

    return json(200, pageOf([]));
  });

  return {
    requests: state.requests,
    get commissioningRequests(): number {
      return state.commissioningRequests;
    },
  };
}

async function openWizard(page: Page) {
  await page.goto("/devices");
  await expect(page.getByTestId("device-row")).toHaveCount(1);
  await page.getByTestId("device-onboarding-open").click();
  await expect(page.getByTestId("device-onboarding-dialog")).toBeVisible();
  return page.getByRole("dialog").filter({ hasText: "设备接入向导" });
}

async function fillBasics(page: Page, code: string, name: string) {
  await page.getByTestId("device-onboard-code").fill(code);
  await page.getByTestId("device-onboard-name").fill(name);
  await page.getByTestId("device-onboard-product").click();
  await page
    .getByRole("option", { name: PRODUCT.name, exact: true })
    .click();
  await page.getByTestId("device-onboard-site").click();
  await page.getByRole("option", { name: SITE.name, exact: true }).click();
  const assetInput = page
    .getByTestId("device-onboard-asset")
    .locator("input");
  await assetInput.fill("7");
  await assetInput.blur();
}

test("wizard creates a device, issues a credential and opens connectivity", async ({
  page,
}) => {
  const mock = await mockOnboarding(page);
  await page.context().grantPermissions(["clipboard-read", "clipboard-write"]);
  const wizard = await openWizard(page);

  await fillBasics(page, "DEV-NEW", "新设备");
  await wizard.getByRole("button", { name: "下一步" }).click();
  await expect(page.getByTestId("device-onboard-step-credentials")).toBeVisible();

  // Nothing reaches the server while the user is still filling the form.
  expect(
    mock.requests.filter((request) => request.method === "POST"),
  ).toHaveLength(0);

  await page.getByTestId("device-onboard-credential-enabled").click();
  const expiryInput = page
    .getByTestId("device-onboard-credential-expiry")
    .locator("input");
  await expiryInput.fill("30");
  await expiryInput.blur();
  await wizard.getByRole("button", { name: "下一步" }).click();
  await expect(
    page.getByTestId("device-onboard-step-connectivity"),
  ).toBeVisible();
  await expect(page.getByText("30 天后过期")).toBeVisible();

  await page.getByTestId("device-onboard-submit").click();

  const handoff = page.getByTestId("device-credential-handoff");
  await expect(handoff).toBeVisible();
  await expect(page.getByTestId("device-handoff-secret")).toHaveText(SECRET);
  await expect(handoff).toContainText("/api/v1/ingest/http/DEV-NEW");
  await expect(handoff).toContainText("iot/v1/acme/DEV-NEW/telemetry");

  // Copy-all reports success without echoing the secret elsewhere.
  await page.getByTestId("device-handoff-copy").click();
  await expect(page.getByTestId("device-handoff-copy")).toHaveText("已复制");

  await page.getByTestId("device-handoff-ack").click();
  await expect(handoff).toBeHidden();

  const drawer = page.getByTestId("device-connectivity-drawer");
  await expect(drawer).toBeVisible();
  await expect(
    drawer.getByTestId("commissioning-endpoint-http_ingest"),
  ).toContainText("/api/v1/ingest/http/DEV-NEW");
  await expect(drawer.getByTestId("commissioning-check-active")).toContainText(
    "通过",
  );
  await expect(
    drawer.getByTestId("commissioning-check-telemetry"),
  ).toContainText("未通过");

  const beforeRefresh = mock.commissioningRequests;
  await page.getByTestId("device-connectivity-refresh").click();
  await expect
    .poll(() => mock.commissioningRequests)
    .toBeGreaterThan(beforeRefresh);

  const createRequest = mock.requests.find(
    (request) =>
      request.method === "POST" && request.path === "/api/v1/devices",
  );
  expect(createRequest?.body).toMatchObject({
    code: "DEV-NEW",
    name: "新设备",
    product_id: PRODUCT.id,
    site_id: SITE.id,
    asset_id: 7,
  });

  const credentialRequest = mock.requests.find(
    (request) =>
      request.method === "POST" &&
      request.path === "/api/v1/devices/2/credentials",
  );
  expect(credentialRequest?.body).toMatchObject({ name: "default" });
  expect(
    (credentialRequest?.body as { expires_at?: string } | undefined)?.expires_at,
  ).toMatch(/^\d{4}-\d{2}-\d{2}T/);
});

test("closing the wizard before submit creates nothing", async ({ page }) => {
  const mock = await mockOnboarding(page);
  const wizard = await openWizard(page);

  await fillBasics(page, "DEV-CANCEL", "取消设备");
  await wizard.getByRole("button", { name: "取消" }).click();
  await expect(page.getByTestId("device-onboarding-dialog")).toBeHidden();

  expect(
    mock.requests.filter((request) => request.method === "POST"),
  ).toHaveLength(0);
  await expect(page.getByTestId("device-row")).toHaveCount(1);
});
