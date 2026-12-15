import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

/** Live P6 acceptance: asset attribute templates, values and dashboard view. */

const LIVE = process.env.INDUHUB_LIVE_E2E === "1";
const ADMIN_USER = process.env.INDUHUB_ADMIN_USER ?? "admin";
const ADMIN_PASSWORD = process.env.INDUHUB_ADMIN_PASSWORD ?? "admin123";

async function login(page: Page): Promise<void> {
  await page.goto("/login");
  await page.evaluate(() => sessionStorage.clear());
  await page.reload();
  await page.getByPlaceholder("用户名").fill(ADMIN_USER);
  await page.getByPlaceholder("密码").fill(ADMIN_PASSWORD);
  await page.getByRole("button", { name: "登录" }).click();
  await expect(page.getByTestId("rail")).toBeVisible();
}

async function token(page: Page): Promise<string> {
  const response = await page.request.post("/api/v1/auth/login", {
    data: { username: ADMIN_USER, password: ADMIN_PASSWORD },
  });
  expect(response.ok()).toBeTruthy();
  const body = (await response.json()) as { access_token: string };
  return body.access_token;
}

async function postJson<T>(
  request: APIRequestContext,
  headers: Record<string, string>,
  path: string,
  data: unknown,
): Promise<T> {
  const response = await request.post(path, { headers, data });
  expect(response.ok(), `${path} ${response.status()}`).toBeTruthy();
  return (await response.json()) as T;
}

async function putJson<T>(
  request: APIRequestContext,
  headers: Record<string, string>,
  path: string,
  data: unknown,
): Promise<T> {
  const response = await request.put(path, { headers, data });
  expect(response.ok(), `${path} ${response.status()}`).toBeTruthy();
  return (await response.json()) as T;
}

test.describe("P6 asset attributes live", () => {
  test.skip(!LIVE, "P6 acceptance is opt-in; set INDUHUB_LIVE_E2E=1.");

  test("asset attributes render, edit and reach the dashboard", async ({
    page,
  }) => {
    test.setTimeout(180_000);
    await login(page);
    const accessToken = await token(page);
    const headers = { Authorization: `Bearer ${accessToken}` };
    const suffix = String(Date.now()).slice(-6);
    const siteCode = `P6-SITE-${suffix}`;
    const typeCode = `p6-pump-${suffix}`;
    const assetCode = `P6-A-${suffix}`;
    const assetName = `P6 泵 ${suffix}`;

    const site = await postJson<{ id: number }>(
      page.request,
      headers,
      "/api/v1/sites",
      { code: siteCode, name: siteCode, timezone: "Asia/Shanghai" },
    );
    const assetType = await postJson<{ id: number }>(
      page.request,
      headers,
      "/api/v1/asset-types",
      { code: typeCode, name: `P6 泵类型 ${suffix}` },
    );
    const model = await postJson<{ id: number }>(
      page.request,
      headers,
      `/api/v1/asset-types/${assetType.id}/attributes`,
      {
        code: "model",
        name: "型号",
        data_type: "string",
        source: "static",
        required: true,
        sort_order: 0,
      },
    );
    await postJson(
      page.request,
      headers,
      `/api/v1/asset-types/${assetType.id}/attributes`,
      {
        code: "flow",
        name: "流量",
        data_type: "number",
        unit: "m3/h",
        source: "telemetry",
        sort_order: 1,
      },
    );
    const asset = await postJson<{ id: number }>(
      page.request,
      headers,
      "/api/v1/assets",
      {
        site_id: site.id,
        code: assetCode,
        name: assetName,
        type_id: assetType.id,
      },
    );
    await putJson(
      page.request,
      headers,
      `/api/v1/assets/${asset.id}/attributes`,
      {
        items: [{ definition_id: model.id, value_text: "XG-200" }],
      },
    );
    const dashboard = await postJson<{ id: number }>(
      page.request,
      headers,
      "/api/v1/dashboards",
      {
        code: `p6-dash-${suffix}`,
        name: `P6 资产看板 ${suffix}`,
        layout: { columns: 12 },
        widgets: [
          {
            id: "w1",
            type: "asset-attributes",
            title: "资产属性",
            x: 0,
            y: 0,
            w: 6,
            h: 4,
            config: { asset_id: asset.id },
          },
        ],
        variables: [],
      },
    );

    await page.goto(`/assets?site_id=${site.id}`);
    const treeItem = page
      .getByRole("treeitem")
      .filter({ hasText: assetName })
      .first();
    await expect(treeItem).toBeVisible();
    await treeItem.click();

    const table = page.getByTestId("asset-attributes-table");
    await expect(table).toBeVisible();
    await expect(table).toContainText("XG-200");
    await expect(table).toContainText("型号");
    await expect(table).toContainText("流量");

    const modelRow = page
      .getByTestId("asset-attribute-row")
      .filter({ hasText: "型号" });
    await modelRow.locator(".inline-value").click();
    await page.locator(".inline-input input").fill("XG-210");
    await page.keyboard.press("Enter");
    await expect(table).toContainText("XG-210");

    await page.getByTestId("asset-edit-attributes").click();
    const valueInput = page.getByTestId("attr-value-model");
    await expect(valueInput).toBeVisible();
    await valueInput.fill("XG-300");
    await page.getByTestId("asset-attributes-save").click();
    await expect(valueInput).toBeHidden();
    await expect(table).toContainText("XG-300");

    // Add a template attribute from the asset-type dialog.
    await page.getByRole("button", { name: "资产类型" }).click();
    const typeRow = page
      .locator(".type-row")
      .filter({ hasText: `P6 泵类型 ${suffix}` });
    await typeRow.getByTestId("type-attributes").click();
    await page.getByPlaceholder("如 rated_power").fill("serial_no");
    await page.getByPlaceholder("如 额定功率").fill("出厂编号");
    await page.getByRole("button", { name: "添加属性" }).click();
    await expect(
      page.locator(".attr-row").filter({ hasText: "serial_no" }),
    ).toBeVisible();
    await page.keyboard.press("Escape");
    await page.keyboard.press("Escape");
    await expect(page.locator(".el-dialog:visible")).toHaveCount(0);
    await expect(table).toContainText("出厂编号");

    await page.goto(`/dashboards/${dashboard.id}`);
    await expect(
      page.getByRole("heading", { name: `P6 资产看板 ${suffix}` }),
    ).toBeVisible({ timeout: 15_000 });
    const widget = page.locator('[data-widget-type="asset-attributes"]').first();
    await expect(widget).toBeVisible({ timeout: 15_000 });
    await expect(widget).toContainText("型号");
    await expect(widget).toContainText("XG-300");
  });
});
