import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

/**
 * Thing-model authoring for non-technical users: device templates, parameter
 * forms and acquisition-point import. The point is that no JSON textarea is
 * ever required on the default path.
 */

async function login(page: Page): Promise<void> {
  await page.goto("/login");
  await page.getByPlaceholder("用户名").fill("admin");
  await page.getByPlaceholder("密码").fill("admin123");
  await page.getByRole("button", { name: "登录" }).click();
  await expect(page.getByTestId("rail")).toBeVisible();
}

async function apiToken(request: APIRequestContext): Promise<string> {
  const response = await request.post("/api/v1/auth/login", {
    data: { username: "admin", password: "admin123" },
  });
  const body = (await response.json()) as { access_token: string };
  return body.access_token;
}

async function createProduct(
  request: APIRequestContext,
  headers: Record<string, string>,
  code: string,
): Promise<{ id: number; name: string }> {
  const response = await request.post("/api/v1/products", {
    headers,
    data: { code, name: code, thing_model: { properties: [] } },
  });
  expect(response.ok()).toBeTruthy();
  return (await response.json()) as { id: number; name: string };
}

test("a new product can start from a device template", async ({ page }) => {
  await login(page);
  await page.goto("/products");
  const suffix = Date.now();
  const code = `E2E-TPL-${suffix}`;
  const name = `模板产品 ${suffix}`;

  await page.getByRole("button", { name: "新建产品" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByPlaceholder("编码").fill(code);
  await dialog.getByPlaceholder("名称").fill(name);
  await dialog.getByTestId("product-template").click();
  await page
    .locator(".el-select-dropdown__item:visible")
    .filter({ hasText: "温湿度传感器" })
    .first()
    .click();
  await dialog.getByRole("button", { name: "保存" }).click();
  await expect(dialog).toBeHidden();

  await page.getByRole("link", { name, exact: true }).click();
  await page.getByRole("tab", { name: "物模型" }).click();
  const editor = page.getByTestId("thing-model-editor");
  await expect(editor).toBeVisible();
  await expect(editor.getByTestId("property-row")).toHaveCount(2);
  await expect(editor.getByTestId("event-row")).toHaveCount(2);
  await expect(editor.getByTestId("property-name").nth(0)).toHaveValue("温度");
  await expect(editor.getByTestId("property-name").nth(1)).toHaveValue("湿度");
  // The template fills fields; nothing asks the user to type JSON.
  await expect(editor.locator("textarea")).toHaveCount(0);

  const rowHeights = await editor
    .getByTestId("property-row")
    .evaluateAll((rows) =>
      rows.map((row) => Math.round(row.getBoundingClientRect().height)),
    );
  expect(Math.max(...rowHeights)).toBeLessThanOrEqual(80);
  const propertyOverflow = await editor
    .getByTestId("model-properties")
    .locator(".model-table-wrap")
    .evaluate((wrap) => ({
      scroll: wrap.scrollWidth,
      client: wrap.clientWidth,
    }));
  expect(propertyOverflow.scroll).toBeLessThanOrEqual(
    propertyOverflow.client + 1,
  );

  await page.getByTestId("create-draft").click();
  await expect(page.getByTestId("version-row")).toHaveCount(2);
});

test("event and service parameters are edited as rows with automatic keys", async ({
  page,
  request,
}) => {
  const token = await apiToken(request);
  const headers = { Authorization: `Bearer ${token}` };
  const suffix = Date.now();
  const product = await createProduct(request, headers, `E2E-FORM-${suffix}`);

  await login(page);
  await page.goto(`/products/${product.id}?tab=model`);
  const editor = page.getByTestId("thing-model-editor");
  await expect(editor).toBeVisible();
  // Empty sections show a hint, not a header-only table.
  await expect(editor.getByTestId("model-events").locator("table")).toHaveCount(0);
  await expect(editor.getByTestId("model-services").locator("table")).toHaveCount(0);

  const events = page.getByTestId("model-events");
  await events.getByRole("button", { name: "添加事件" }).click();
  const overheat = events.getByTestId("event-row").first();
  await overheat.getByTestId("event-name").fill("过热");
  await expect(overheat.getByTestId("event-key")).toHaveValue("overheat");

  await overheat.getByTestId("event-params").click();
  const eventDialog = page.getByTestId("param-dialog");
  await expect(eventDialog).toBeVisible();
  await eventDialog.getByTestId("param-add").click();
  const threshold = eventDialog.getByTestId("param-row").first();
  await threshold.getByTestId("param-name").fill("阈值");
  await expect(threshold.getByTestId("param-key")).toHaveValue("high_limit");
  await threshold.getByTestId("param-unit").fill("°C");
  const paramHeights = await eventDialog
    .getByTestId("param-row")
    .evaluateAll((rows) =>
      rows.map((row) => Math.round(row.getBoundingClientRect().height)),
    );
  expect(Math.max(...paramHeights)).toBeLessThanOrEqual(80);
  const paramOverflow = await eventDialog
    .locator(".param-table-wrap")
    .evaluate((wrap) => ({
      scroll: wrap.scrollWidth,
      client: wrap.clientWidth,
    }));
  expect(paramOverflow.scroll).toBeLessThanOrEqual(paramOverflow.client + 1);
  await eventDialog.getByTestId("param-save").click();
  await expect(eventDialog).toBeHidden();
  await expect(overheat.getByTestId("event-params")).toContainText("1 个参数");

  const services = page.getByTestId("model-services");
  await services.getByRole("button", { name: "添加服务" }).click();
  const setMode = services.getByTestId("service-row").first();
  await setMode.getByTestId("service-name").fill("设置模式");
  await expect(setMode.getByTestId("service-key")).toHaveValue("mode");
  await setMode.getByTestId("service-input").click();
  const serviceDialog = page.getByTestId("param-dialog");
  await expect(serviceDialog).toBeVisible();
  await serviceDialog.getByTestId("param-add").click();
  const mode = serviceDialog.getByTestId("param-row").first();
  await mode.getByTestId("param-name").fill("目标模式");
  await mode.getByTestId("param-required").click();
  await serviceDialog.getByTestId("param-save").click();
  await expect(serviceDialog).toBeHidden();

  await expect(editor.locator("textarea")).toHaveCount(0);
  await page.getByTestId("create-draft").click();
  await expect(page.getByTestId("version-row")).toHaveCount(2);
});

test("properties can be generated from the product's acquisition points", async ({
  page,
  request,
}) => {
  const token = await apiToken(request);
  const headers = { Authorization: `Bearer ${token}` };
  const suffix = Date.now();
  const product = await createProduct(request, headers, `E2E-PTS-${suffix}`);
  const deviceResponse = await request.post("/api/v1/devices", {
    headers,
    data: {
      code: `E2E-PTS-D-${suffix}`,
      name: `采集设备 ${suffix}`,
      product_id: product.id,
    },
  });
  expect(deviceResponse.ok()).toBeTruthy();
  const device = (await deviceResponse.json()) as { id: number };
  for (const point of [
    { code: "T01", name: "温度", unit: "°C" },
    { code: "H01", name: "湿度", unit: "%" },
  ]) {
    const created = await request.post(
      `/api/v1/devices/${device.id}/points`,
      { headers, data: point },
    );
    expect(created.ok()).toBeTruthy();
  }

  await login(page);
  await page.goto(`/products/${product.id}?tab=model`);
  await expect(page.getByTestId("thing-model-editor")).toBeVisible();
  await page.getByTestId("point-import-open").click();
  const dialog = page.getByTestId("point-import-dialog");
  await expect(dialog).toBeVisible();
  await expect(dialog.getByTestId("point-import-row")).toHaveCount(2);
  await dialog.getByTestId("point-import-apply").click();
  await expect(dialog).toBeHidden();

  await expect(page.getByTestId("model-properties").getByTestId("property-row")).toHaveCount(2);
  const generatedNames = page
    .getByTestId("model-properties")
    .getByTestId("property-name");
  const names = await generatedNames.evaluateAll((inputs) =>
    inputs.map((input) => (input as HTMLInputElement).value),
  );
  expect(new Set(names)).toEqual(new Set(["温度", "湿度"]));
  await expect(page.getByTestId("thing-model-editor").locator("textarea")).toHaveCount(0);
});
