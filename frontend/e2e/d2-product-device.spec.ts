import { openDeviceTab } from "./deviceTabs";
import { createHash } from "node:crypto";
import { readFile } from "node:fs/promises";
import {
  expect,
  test,
  type APIRequestContext,
  type Locator,
  type Page,
} from "@playwright/test";

async function shadowJsonEditor(page: Page): Promise<Locator> {
  const textarea = page.getByTestId("shadow-editor").locator("textarea");
  for (let attempt = 0; attempt < 40; attempt += 1) {
    if (await textarea.isVisible().catch(() => false)) return textarea;
    const toggle = page.getByTestId("shadow-advanced");
    if (await toggle.isVisible().catch(() => false)) {
      await toggle.click();
      break;
    }
    await page.waitForTimeout(100);
  }
  await expect(textarea).toBeVisible();
  return textarea;
}

async function commandJsonEditor(page: Page): Promise<Locator> {
  const textarea = page.getByTestId("command-params").locator("textarea");
  for (let attempt = 0; attempt < 40; attempt += 1) {
    if (await textarea.isVisible().catch(() => false)) return textarea;
    const toggle = page.getByTestId("command-params-advanced");
    if (await toggle.isVisible().catch(() => false)) {
      await toggle.click();
      break;
    }
    await page.waitForTimeout(100);
  }
  await expect(textarea).toBeVisible();
  return textarea;
}

async function chooseSelect(
  page: Page,
  scope: Locator,
  testId: string,
  label: string,
): Promise<void> {
  await scope.getByTestId(testId).click();
  await page
    .locator(".el-select-dropdown__item:visible")
    .filter({ hasText: new RegExp(`^${label}$`) })
    .first()
    .click();
}

interface VersionPayload {
  status: string;
  model: {
    vendorExtension?: unknown;
    properties?: Record<string, unknown>[];
    events?: Record<string, unknown>[];
    services?: Record<string, unknown>[];
  };
}

async function login(page: Page) {
  await page.goto("/login");
  await page.getByPlaceholder("用户名").fill("admin");
  await page.getByPlaceholder("密码").fill("admin123");
  await page.getByRole("button", { name: "登录" }).click();
  await expect(page).toHaveURL(/\/overview/);
}

async function createProductThroughUi(
  page: Page,
  code: string,
  name: string,
  category?: string,
) {
  await page
    .getByTestId("rail")
    .getByRole("link", { name: "产品", exact: true })
    .click();
  await expect(page).toHaveURL(/\/products$/);

  await page.getByRole("button", { name: "新建产品" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await dialog.getByPlaceholder("编码").fill(code);
  await dialog.getByPlaceholder("名称").fill(name);
  if (category) await dialog.getByPlaceholder("分类（可选）").fill(category);
  await dialog.getByRole("button", { name: "保存" }).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByText(name)).toBeVisible();
}

async function deleteProductThroughUi(page: Page, code: string) {
  await page
    .getByTestId("rail")
    .getByRole("link", { name: "产品", exact: true })
    .click();
  const row = page.getByTestId("product-row").filter({ hasText: code });
  await expect(row).toBeVisible();
  await row.getByRole("button", { name: "删除" }).click();
  const confirm = page.locator(".el-message-box");
  await expect(confirm).toBeVisible();
  // A destructive confirmation defaults to its safe action.
  await expect(
    confirm.getByRole("button", { name: "取消", exact: true }),
  ).toBeFocused();
  await confirm.getByRole("button", { name: "删除" }).click();
  await expect(
    page.getByTestId("product-row").filter({ hasText: code }),
  ).toHaveCount(0);
}

test("create a product, open its detail, see versions state and edit the name", async ({
  page,
}) => {
  const suffix = Date.now();
  const code = `E2E-D2-PRODUCT-${suffix}`;
  const name = `D2 产品 ${suffix}`;
  const updatedName = `D2 产品改名 ${suffix}`;

  await login(page);
  await createProductThroughUi(page, code, name, "sensor");

  // Client-side search filters on code and name.
  await page.getByTestId("product-search").fill(code);
  await expect(page.getByTestId("product-row")).toHaveCount(1);
  await page.getByTestId("product-search").fill("");

  // The name link opens the detail route.
  await page.getByRole("link", { name, exact: true }).click();
  await expect(page).toHaveURL(/\/products\/\d+/);
  await expect(
    page.getByRole("heading", { name: "产品详情", level: 1 }),
  ).toBeVisible();
  await expect(
    page.getByTestId("product-overview").getByText(code, { exact: true }),
  ).toBeVisible();

  // Versions live in their own deep-linked tab.
  await page.getByRole("tab", { name: "版本" }).click();
  await expect(page).toHaveURL(/[?&]tab=versions/);
  await expect(page.getByTestId("version-row")).toHaveCount(1);
  await expect(page.getByTestId("version-row")).toContainText("已发布");
  await expect(page.getByTestId("version-row")).toContainText("当前");

  // The empty versions state is honest when the API reports no versions.
  const versionsPattern = /\/api\/v1\/products\/\d+\/model-versions$/;
  await page.route(versionsPattern, (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ items: [] }),
    }),
  );
  await page.reload();
  await expect(page.getByText("尚未创建物模型版本")).toBeVisible();
  await page.unroute(versionsPattern);
  await page.reload();
  await expect(page.getByTestId("version-row")).toHaveCount(1);

  // Edit the product name through the overview dialog.
  await page.getByRole("tab", { name: "概览" }).click();
  await expect(page).toHaveURL(/[?&]tab=overview/);
  await page.getByRole("button", { name: "编辑" }).click();
  const editDialog = page.getByRole("dialog");
  await expect(editDialog).toBeVisible();
  await editDialog.getByPlaceholder("名称").fill(updatedName);
  await editDialog.getByRole("button", { name: "保存" }).click();
  await expect(
    page
      .getByTestId("product-overview")
      .getByText(updatedName, { exact: true }),
  ).toBeVisible();
  await expect(page.getByText(name, { exact: true })).toHaveCount(0);

  // Delete the product through the list so the shared seed stays tidy.
  await deleteProductThroughUi(page, code);
});

test("edit a thing model, publish drafts and roll back", async ({ page }) => {
  const suffix = Date.now();
  const code = `E2E-D2-MODEL-${suffix}`;
  const name = `D2 物模型 ${suffix}`;

  await login(page);
  await createProductThroughUi(page, code, name);

  await page.getByRole("link", { name, exact: true }).click();
  await expect(page).toHaveURL(/\/products\/\d+/);

  // Deep link through the tab, then add a property, event and service.
  await page.getByRole("tab", { name: "物模型" }).click();
  await expect(page).toHaveURL(/[?&]tab=model/);
  await expect(page.getByTestId("thing-model-editor")).toBeVisible();

  const properties = page.getByTestId("model-properties");
  await properties.getByRole("button", { name: "添加属性" }).click();
  const temperature = properties.getByTestId("property-row").first();
  await temperature.getByTestId("property-key").fill("temperature");
  await temperature.getByTestId("property-name").fill("温度");
  await chooseSelect(page, temperature, "property-type", "数值");
  await chooseSelect(page, temperature, "property-access", "可读写");
  await temperature.getByTestId("property-unit").fill("°C");

  const events = page.getByTestId("model-events");
  await events.getByRole("button", { name: "添加事件" }).click();
  const overheat = events.getByTestId("event-row").first();
  await overheat.getByTestId("event-key").fill("overheat");
  await overheat.getByTestId("event-name").fill("过热");
  await chooseSelect(page, overheat, "event-level", "警告");

  const services = page.getByTestId("model-services");
  await services.getByRole("button", { name: "添加服务" }).click();
  const setMode = services.getByTestId("service-row").first();
  await setMode.getByTestId("service-key").fill("set_mode");
  await setMode.getByTestId("service-name").fill("设置模式");
  await setMode.getByTestId("service-input").click();
  const paramDialog = page.getByTestId("param-dialog");
  await expect(paramDialog).toBeVisible();
  await paramDialog.getByTestId("param-add").click();
  const modeParam = paramDialog.getByTestId("param-row").first();
  await modeParam.getByTestId("param-name").fill("模式");
  await modeParam.getByTestId("param-key").fill("mode");
  await chooseSelect(page, modeParam, "param-type", "文本");
  await paramDialog.getByTestId("param-save").click();
  await expect(paramDialog).toBeHidden();

  // Duplicate keys are rejected inline and no request is sent.
  await properties.getByRole("button", { name: "添加属性" }).click();
  const duplicate = properties.getByTestId("property-row").nth(1);
  await duplicate.getByTestId("property-key").fill("temperature");
  await duplicate.getByTestId("property-name").fill("重复的温度");
  await page.getByTestId("create-draft").click();
  await expect(page.getByText("标识重复：temperature")).toBeVisible();

  await page.getByRole("tab", { name: "版本" }).click();
  await expect(page.getByTestId("version-row")).toHaveCount(1);

  // The editor keeps its rows across the tab switch; remove the duplicate.
  await page.getByRole("tab", { name: "物模型" }).click();
  await page
    .getByTestId("model-properties")
    .getByTestId("property-row")
    .nth(1)
    .getByRole("button", { name: "删除" })
    .click();

  // Create the first draft.
  await page.getByTestId("create-draft").click();
  await expect(page).toHaveURL(/[?&]tab=versions/);
  await expect(page.getByTestId("version-row")).toHaveCount(2);
  const v2 = page.getByTestId("version-row").filter({ hasText: "v2" });
  await expect(v2).toContainText("草稿");
  await expect(v2).not.toContainText("当前");

  // Publish it.
  await v2.getByRole("button", { name: "发布" }).click();
  const confirm = page.locator(".el-message-box");
  await expect(confirm).toBeVisible();
  await confirm.getByRole("button", { name: "发布" }).click();
  await expect(
    page.getByTestId("version-row").filter({ hasText: "v2" }),
  ).toContainText("已发布");
  await expect(
    page.getByTestId("version-row").filter({ hasText: "v2" }),
  ).toContainText("当前");
  await expect(
    page.getByTestId("version-row").filter({ hasText: "v1" }),
  ).toContainText("已归档");

  // Second draft starts from the published model.
  await page.getByRole("tab", { name: "物模型" }).click();
  await page
    .getByTestId("model-properties")
    .getByRole("button", { name: "添加属性" })
    .click();
  const humidity = page
    .getByTestId("model-properties")
    .getByTestId("property-row")
    .nth(1);
  await humidity.getByTestId("property-key").fill("humidity");
  await humidity.getByTestId("property-name").fill("湿度");
  await chooseSelect(page, humidity, "property-type", "数值");
  await chooseSelect(page, humidity, "property-access", "只读");
  await humidity.getByTestId("property-unit").fill("%RH");

  await page.getByTestId("create-draft").click();
  await expect(page.getByTestId("version-row")).toHaveCount(3);
  const v3 = page.getByTestId("version-row").filter({ hasText: "v3" });
  await expect(v3).toContainText("草稿");

  await v3.getByRole("button", { name: "发布" }).click();
  await expect(confirm).toBeVisible();
  await confirm.getByRole("button", { name: "发布" }).click();
  await expect(
    page.getByTestId("version-row").filter({ hasText: "v3" }),
  ).toContainText("当前");
  await expect(
    page.getByTestId("version-row").filter({ hasText: "v3" }),
  ).toContainText("已发布");

  // Roll back to the first version; it becomes current again.
  await page
    .getByTestId("version-row")
    .filter({ hasText: "v1" })
    .getByRole("button", { name: "回滚" })
    .click();
  await expect(confirm).toBeVisible();
  await confirm.getByRole("button", { name: "回滚" }).click();
  await expect(
    page.getByTestId("version-row").filter({ hasText: "v1" }),
  ).toContainText("当前");
  await expect(
    page.getByTestId("version-row").filter({ hasText: "v1" }),
  ).toContainText("已发布");
  await expect(
    page.getByTestId("version-row").filter({ hasText: "v3" }),
  ).toContainText("已归档");

  await deleteProductThroughUi(page, code);
});

test("preserves model extensions when creating a draft without edits", async ({
  page,
  request,
}) => {
  const suffix = Date.now();
  const code = `E2E-D2-EXTRA-${suffix}`;
  const name = `D2 扩展 ${suffix}`;

  const loginResponse = await request.post("/api/v1/auth/login", {
    data: { username: "admin", password: "admin123" },
  });
  const token = (await loginResponse.json()).access_token as string;
  const headers = { Authorization: `Bearer ${token}` };

  const created = await request.post("/api/v1/products", {
    headers,
    data: {
      code,
      name,
      thing_model: {
        schemaVersion: 2,
        vendorExtension: { source: "seed" },
        properties: [
          {
            key: "pressure",
            name: "压力",
            type: "number",
            access: "r",
            unit: "kPa",
            min: 0,
            max: 100,
            required: true,
            default: 1.5,
            description: "管道压力",
          },
        ],
        events: [
          {
            key: "alarm",
            name: "报警",
            level: "warning",
            params: [],
            note: "event-extra",
          },
        ],
        services: [
          {
            key: "calibrate",
            name: "校准",
            input: [],
            output: [],
            note: "service-extra",
          },
        ],
      },
    },
  });
  expect(created.ok()).toBeTruthy();
  const product = (await created.json()) as { id: number };

  await login(page);
  await page.goto(`/products/${product.id}?tab=model`);
  await expect(page.getByTestId("thing-model-editor")).toBeVisible();
  await page.getByTestId("create-draft").click();
  await expect(page).toHaveURL(/[?&]tab=versions/);

  // Read the stored draft through the API: untouched extension fields must
  // survive the round trip through the editor and `toPayload()`.
  const versionsResponse = await request.get(
    `/api/v1/products/${product.id}/model-versions`,
    { headers },
  );
  const versions = (await versionsResponse.json()) as {
    items: VersionPayload[];
  };
  const draft = versions.items.find((version) => version.status === "draft");
  expect(draft).toBeTruthy();
  expect(draft?.model.vendorExtension).toEqual({ source: "seed" });

  const pressure = draft?.model.properties?.find(
    (property) => property.key === "pressure",
  );
  expect(pressure?.required).toBe(true);
  expect(pressure?.default).toBe(1.5);
  expect(pressure?.description).toBe("管道压力");
  expect(pressure?.unit).toBe("kPa");

  const alarm = draft?.model.events?.find((event) => event.key === "alarm");
  expect(alarm?.note).toBe("event-extra");
  const calibrate = draft?.model.services?.find(
    (service) => service.key === "calibrate",
  );
  expect(calibrate?.note).toBe("service-extra");

  await request.delete(`/api/v1/products/${product.id}`, { headers });
});

test("rejects invalid object children before creating a draft", async ({
  page,
}) => {
  const suffix = Date.now();
  const code = `E2E-D2-OBJECT-${suffix}`;
  const name = `D2 对象 ${suffix}`;

  await login(page);
  await createProductThroughUi(page, code, name);
  await page.getByRole("link", { name, exact: true }).click();
  await page.getByRole("tab", { name: "物模型" }).click();

  const properties = page.getByTestId("model-properties");
  await properties.getByRole("button", { name: "添加属性" }).click();
  const row = properties.getByTestId("property-row").first();
  await row.getByTestId("property-key").fill("config");
  await row.getByTestId("property-name").fill("配置");
  await chooseSelect(page, row, "property-type", "组合");

  await row.getByTestId("property-children-open").click();
  const childDialog = page.getByTestId("param-dialog");
  await expect(childDialog).toBeVisible();
  await childDialog.getByTestId("param-add").click();
  const child = childDialog.getByTestId("param-row").first();
  await child.getByTestId("param-key").fill("BAD");
  await child.getByTestId("param-name").fill("错误");
  await childDialog.getByTestId("param-save").click();
  await expect(childDialog).toContainText("标识必须以小写字母开头");

  await child.getByTestId("param-key").fill("bad_child");
  await child.getByTestId("param-range-open").click();
  const rangePanel = page.getByTestId("param-range-panel");
  await expect(rangePanel).toBeVisible();
  await rangePanel.getByTestId("param-min").fill("10");
  await rangePanel.getByTestId("param-max").fill("5");
  await childDialog.getByTestId("param-save").click();
  await expect(childDialog).toContainText("最小值必须小于最大值");

  await child.getByTestId("param-range-open").click();
  await page.getByTestId("param-range-panel").getByTestId("param-min").fill("0");
  await page.getByTestId("param-range-panel").getByTestId("param-max").fill("10");
  await childDialog.getByTestId("param-save").click();
  await expect(childDialog).toBeHidden();
  await page.getByTestId("create-draft").click();
  await expect(page).toHaveURL(/[?&]tab=versions/);
  await expect(page.getByTestId("version-row")).toHaveCount(2);
  await expect(
    page.getByTestId("version-row").filter({ hasText: "v2" }),
  ).toContainText("草稿");

  await deleteProductThroughUi(page, code);
});

test("register a device, filter it, preview it and delete it", async ({
  page,
  request,
}) => {
  const suffix = Date.now();
  const productCode = `E2E-D2-DEVPRODUCT-${suffix}`;
  const productName = `D2 设备产品 ${suffix}`;
  const deviceCode = `E2E-D2-DEVICE-${suffix}`;
  const deviceName = `D2 设备 ${suffix}`;

  // A product that does not auto-activate keeps the new device in
  // `pre_registered`, the only lifecycle the backend allows deleting.
  const loginResponse = await request.post("/api/v1/auth/login", {
    data: { username: "admin", password: "admin123" },
  });
  const token = (await loginResponse.json()).access_token as string;
  const headers = { Authorization: `Bearer ${token}` };
  const createdProduct = await request.post("/api/v1/products", {
    headers,
    data: {
      code: productCode,
      name: productName,
      auto_activate: false,
    },
  });
  expect(createdProduct.ok()).toBeTruthy();
  const product = (await createdProduct.json()) as { id: number };

  await login(page);

  // Register the device through the new dialog; the product comes from the
  // real product list loaded by the page.
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page
    .getByTestId("rail")
    .getByRole("link", { name: "设备", exact: true })
    .click();
  await expect(page).toHaveURL(/\/devices$/);

  // Every filter control is associated with its visible label.
  await expect(page.getByRole("combobox", { name: "产品" })).toBeVisible();
  await expect(page.getByRole("combobox", { name: "站点" })).toBeVisible();
  await expect(page.getByRole("combobox", { name: "生命周期" })).toBeVisible();
  await expect(page.getByRole("combobox", { name: "连接状态" })).toBeVisible();
  await page.getByRole("button", { name: "高级筛选" }).click();
  await expect(page.getByLabel("标签键")).toBeVisible();
  await expect(page.getByLabel("标签值")).toBeVisible();

  await page.getByRole("button", { name: "注册设备" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await dialog.getByPlaceholder("编码").fill(deviceCode);
  await dialog.getByPlaceholder("名称").fill(deviceName);
  await expect(dialog.getByRole("button", { name: "保存" })).toBeEnabled();
  await dialog.getByText("选择产品").click();
  await page.getByRole("option", { name: productName, exact: true }).click();
  await expect(
    dialog.getByText("保存后设备为待激活，可删除"),
  ).toBeVisible();
  await dialog.getByRole("button", { name: "保存" }).click();
  await expect(dialog).toBeHidden();

  const row = page.getByTestId("device-row").filter({ hasText: deviceCode });
  await expect(row).toBeVisible();
  await expect(row).toContainText(deviceName);
  await expect(row).toContainText(productName);
  await expect(row).toContainText("待激活");

  // Tag the device so the server-side tag query has something to match.
  const devicesResponse = await request.get("/api/v1/devices", { headers });
  const deviceItems = (await devicesResponse.json()).items as Array<{
    id: number;
    code: string;
  }>;
  const createdDevice = deviceItems.find((item) => item.code === deviceCode);
  if (!createdDevice) throw new Error("created device not found");
  await request.post(`/api/v1/devices/${createdDevice.id}/tags`, {
    headers,
    data: { key: "line", value: "A" },
  });

  // Product filter is client-side and narrows the table to this device.
  await page.getByTestId("filter-product").click();
  await page.getByRole("option", { name: productName, exact: true }).click();
  await expect(page.getByTestId("device-row")).toHaveCount(1);
  await expect(
    page.getByTestId("device-row").filter({ hasText: deviceCode }),
  ).toBeVisible();
  await expect(page.getByText("已选 1 项筛选")).toBeVisible();

  // The lifecycle filter maps 待激活 to pre_registered and 在用 to active.
  await page.getByTestId("filter-lifecycle").click();
  await page.getByRole("option", { name: "在用", exact: true }).click();
  await expect(page.getByText("没有符合条件的设备")).toBeVisible();
  await expect(page.getByTestId("device-row")).toHaveCount(0);

  await page.getByTestId("filter-lifecycle").click();
  await page.getByRole("option", { name: "待激活", exact: true }).click();
  await expect(
    page.getByTestId("device-row").filter({ hasText: deviceCode }),
  ).toBeVisible();
  await expect(page.getByText("已选 2 项筛选")).toBeVisible();

  // A freshly registered device is offline; the connectivity filter says so.
  await page.getByTestId("filter-connectivity").click();
  await page.getByRole("option", { name: "在线", exact: true }).click();
  await expect(page.getByText("没有符合条件的设备")).toBeVisible();
  await expect(page.getByTestId("device-row")).toHaveCount(0);

  await page.getByTestId("filter-connectivity").click();
  await page.getByRole("option", { name: "离线", exact: true }).click();
  await expect(
    page.getByTestId("device-row").filter({ hasText: deviceCode }),
  ).toBeVisible();
  await expect(page.getByText("已选 3 项筛选")).toBeVisible();

  // Typed tags stay client-side until 查询 submits them to the server.
  await page.getByRole("button", { name: "清除筛选" }).click();
  await expect(page.getByText(/已选 \d 项筛选/)).toHaveCount(0);
  await page.getByTestId("filter-tag-key").fill("line");
  await page.getByTestId("filter-tag-value").fill("A");
  await expect(page.getByText(/已选 \d 项筛选/)).toHaveCount(0);

  await page.getByTestId("tag-query").click();
  await expect(page.getByText("已选 1 项筛选")).toBeVisible();
  await expect(
    page.getByTestId("device-row").filter({ hasText: deviceCode }),
  ).toBeVisible();

  // Clearing drops the applied tag pair and everything else.
  await page.getByRole("button", { name: "清除筛选" }).click();
  await expect(page.getByText(/已选 \d 项筛选/)).toHaveCount(0);
  await expect(page.getByTestId("filter-tag-key")).toHaveValue("");
  await expect(page.getByTestId("filter-tag-value")).toHaveValue("");
  await expect(
    page.getByTestId("device-row").filter({ hasText: deviceCode }),
  ).toBeVisible();

  // Row click opens the preview drawer; 关闭 dismisses it.
  await page
    .getByTestId("device-row")
    .filter({ hasText: deviceCode })
    .locator(".device-code")
    .click();
  const preview = page.getByTestId("device-preview");
  await expect(preview).toBeVisible();
  await expect(preview).toContainText(deviceCode);
  await expect(preview).toContainText(deviceName);
  await expect(preview).toContainText(productName);
  await page.getByRole("button", { name: "关闭", exact: true }).click();
  await expect(preview).toBeHidden();

  // 完整详情 keeps the P0 route and heading.
  await page
    .getByTestId("device-row")
    .filter({ hasText: deviceCode })
    .locator(".device-code")
    .click();
  await expect(preview).toBeVisible();
  await page.getByRole("button", { name: "完整详情" }).click();
  await expect(page).toHaveURL(/\/devices\/\d+$/);
  await expect(
    page.getByRole("heading", { name: "设备详情" }),
  ).toBeVisible();

  // Delete the fresh device with confirmation; a fresh device is unreferenced.
  await page
    .getByTestId("rail")
    .getByRole("link", { name: "设备", exact: true })
    .click();
  const deleteRow = page
    .getByTestId("device-row")
    .filter({ hasText: deviceCode });
  await expect(deleteRow).toBeVisible();
  const deleteResponse = page.waitForResponse(
    (response) =>
      response.url().endsWith(`/api/v1/devices/${createdDevice.id}`) &&
      response.request().method() === "DELETE",
  );
  await deleteRow.getByRole("button", { name: "删除" }).click();
  await page
    .locator(".el-message-box")
    .getByRole("button", { name: "删除" })
    .click();
  await deleteResponse;
  await expect(
    page.getByTestId("device-row").filter({ hasText: deviceCode }),
  ).toHaveCount(0, { timeout: 15_000 });

  await request.delete(`/api/v1/products/${product.id}`, { headers });
});

test("only pre-registered devices offer an enabled delete", async ({
  page,
  request,
}) => {
  const suffix = Date.now();
  const activeProductCode = `E2E-D2-ACTIVE-P-${suffix}`;
  const activeProductName = `D2 自动激活产品 ${suffix}`;
  const activeDeviceCode = `E2E-D2-ACTIVE-D-${suffix}`;
  const pendingProductCode = `E2E-D2-PENDING-P-${suffix}`;
  const pendingProductName = `D2 待激活产品 ${suffix}`;
  const pendingDeviceCode = `E2E-D2-PENDING-D-${suffix}`;

  const loginResponse = await request.post("/api/v1/auth/login", {
    data: { username: "admin", password: "admin123" },
  });
  const token = (await loginResponse.json()).access_token as string;
  const headers = { Authorization: `Bearer ${token}` };

  const activeProductResponse = await request.post("/api/v1/products", {
    headers,
    data: {
      code: activeProductCode,
      name: activeProductName,
      auto_activate: true,
    },
  });
  expect(activeProductResponse.ok()).toBeTruthy();
  const activeProduct = (await activeProductResponse.json()) as { id: number };

  const activeDeviceResponse = await request.post("/api/v1/devices", {
    headers,
    data: {
      code: activeDeviceCode,
      name: `D2 在用设备 ${suffix}`,
      product_id: activeProduct.id,
    },
  });
  expect(activeDeviceResponse.ok()).toBeTruthy();

  const pendingProductResponse = await request.post("/api/v1/products", {
    headers,
    data: {
      code: pendingProductCode,
      name: pendingProductName,
      auto_activate: false,
    },
  });
  expect(pendingProductResponse.ok()).toBeTruthy();
  const pendingProduct = (await pendingProductResponse.json()) as {
    id: number;
  };

  const pendingDeviceResponse = await request.post("/api/v1/devices", {
    headers,
    data: {
      code: pendingDeviceCode,
      name: `D2 待激活设备 ${suffix}`,
      product_id: pendingProduct.id,
    },
  });
  expect(pendingDeviceResponse.ok()).toBeTruthy();

  await login(page);
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page
    .getByTestId("rail")
    .getByRole("link", { name: "设备", exact: true })
    .click();
  await expect(page).toHaveURL(/\/devices$/);

  // An active device has no enabled delete; the disabled action explains why.
  await page.getByTestId("filter-product").click();
  await page
    .getByRole("option", { name: activeProductName, exact: true })
    .click();
  const activeRow = page
    .getByTestId("device-row")
    .filter({ hasText: activeDeviceCode });
  await expect(activeRow).toBeVisible();
  await expect(activeRow).toContainText("在用");
  await expect(
    activeRow.getByRole("button", { name: "删除", exact: true }),
  ).toHaveCount(0);
  const disabledDelete = activeRow.getByRole("button", {
    name: "仅待激活设备可删除",
  });
  await expect(disabledDelete).toBeDisabled();
  await expect(disabledDelete).toHaveAttribute(
    "title",
    "仅待激活设备可删除",
  );

  // A pre-registered device is deletable.
  await page.getByTestId("filter-product").click();
  await page
    .getByRole("option", { name: pendingProductName, exact: true })
    .click();
  const pendingRow = page
    .getByTestId("device-row")
    .filter({ hasText: pendingDeviceCode });
  await expect(pendingRow).toBeVisible();
  const pendingDelete = pendingRow.getByRole("button", {
    name: "删除",
    exact: true,
  });
  await expect(pendingDelete).toBeEnabled();
  await pendingDelete.click();
  await page
    .locator(".el-message-box")
    .getByRole("button", { name: "删除" })
    .click();
  await expect(
    page.getByTestId("device-row").filter({ hasText: pendingDeviceCode }),
  ).toHaveCount(0);

  await request.delete(`/api/v1/products/${pendingProduct.id}`, { headers });
  // The active device cannot be deleted by the backend, so its product stays.
});

test("maps an ambiguous nested 422 to the collection, never a top-level row", async ({
  page,
  request,
}) => {
  const suffix = Date.now();
  const code = `E2E-D2-MAP-${suffix}`;
  const name = `D2 映射 ${suffix}`;

  const loginResponse = await request.post("/api/v1/auth/login", {
    data: { username: "admin", password: "admin123" },
  });
  const token = (await loginResponse.json()).access_token as string;
  const headers = { Authorization: `Bearer ${token}` };

  const created = await request.post("/api/v1/products", {
    headers,
    data: {
      code,
      name,
      thing_model: {
        schemaVersion: 2,
        properties: [
          {
            key: "plain",
            name: "普通",
            type: "number",
            access: "r",
            min: 0,
            max: 10,
          },
          {
            key: "config",
            name: "配置",
            type: "object",
            access: "r",
            properties: [],
          },
        ],
        events: [],
        services: [],
      },
    },
  });
  expect(created.ok()).toBeTruthy();
  const product = (await created.json()) as { id: number };

  await login(page);
  await page.goto(`/products/${product.id}?tab=model`);
  await expect(page.getByTestId("thing-model-editor")).toBeVisible();

  const createPattern = /\/api\/v1\/products\/\d+\/model-versions$/;
  await page.route(createPattern, (route) => {
    if (route.request().method() !== "POST") {
      return route.continue();
    }
    return route.fulfill({
      status: 422,
      contentType: "application/json",
      body: JSON.stringify({
        code: "VALID_THING_MODEL",
        message: "min 必须小于 max",
        details: { collection: "properties", index: 0, field: "min" },
        trace_id: "e2e",
      }),
    });
  });

  await page.getByTestId("create-draft").click();

  // An object property exists, so index 0 could be a nested child index. The
  // error must stay at collection level and must not land on property row 1.
  const properties = page.getByTestId("model-properties");
  await expect(
    properties
      .locator(".section-error")
      .filter({ hasText: "min 必须小于 max" }),
  ).toContainText("属性校验失败，字段 min：min 必须小于 max");
  await expect(page.getByTestId("model-error")).toContainText(
    "服务端校验失败，请检查物模型",
  );
  await expect(
    properties.getByTestId("property-row").first(),
  ).not.toContainText("min 必须小于 max");

  await page.unroute(createPattern);
  await request.delete(`/api/v1/products/${product.id}`, { headers });
});

test("device detail shows the latest snapshot and real telemetry ranges", async ({
  page,
  request,
}) => {
  const consoleErrors: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error") consoleErrors.push(message.text());
  });

  const suffix = Date.now();
  const loginResponse = await request.post("/api/v1/auth/login", {
    data: { username: "admin", password: "admin123" },
  });
  const token = (await loginResponse.json()).access_token as string;
  const headers = { Authorization: `Bearer ${token}` };

  const productResponse = await request.post("/api/v1/products", {
    headers,
    data: { code: `E2E-D2-DETAIL-P-${suffix}`, name: `详情产品 ${suffix}` },
  });
  expect(productResponse.ok()).toBeTruthy();
  const product = (await productResponse.json()) as { id: number };

  const deviceResponse = await request.post("/api/v1/devices", {
    headers,
    data: {
      code: `E2E-D2-DETAIL-D-${suffix}`,
      name: `详情设备 ${suffix}`,
      product_id: product.id,
    },
  });
  expect(deviceResponse.ok()).toBeTruthy();
  const device = (await deviceResponse.json()) as {
    id: number;
    code: string;
    lifecycle_status: string;
  };

  const pointResponse = await request.post(
    `/api/v1/devices/${device.id}/points`,
    { headers, data: { code: "T01", name: "温度", unit: "°C" } },
  );
  expect(pointResponse.ok()).toBeTruthy();

  const credentialResponse = await request.post(
    `/api/v1/devices/${device.id}/credentials`,
    { headers },
  );
  const credential = (await credentialResponse.json()) as { secret: string };
  const ingest = await request.post(`/api/v1/ingest/http/${device.code}`, {
    headers: { "X-Device-Secret": credential.secret },
    data: { ts: new Date().toISOString(), points: { T01: 42.5 } },
  });
  expect(ingest.ok()).toBeTruthy();

  await login(page);
  await page.goto(`/devices/${device.id}`);

  await expect(
    page.getByRole("heading", { name: "设备详情", level: 1 }),
  ).toBeVisible();
  const statusPills = page.getByTestId("device-status-pills");
  await expect(statusPills).toContainText("在用");
  await expect(statusPills).toContainText("在线");

  // The P0 assertion must keep passing on the default overview tab.
  await expect(page.getByTestId("device-overview")).toContainText("42.5");
  await expect(page.getByTestId("device-overview")).toContainText("优（GOOD）");

  await openDeviceTab(page, "遥测");
  await expect(page).toHaveURL(/[?&]tab=telemetry/);

  await expect(page.getByTestId("telemetry-point-select")).toBeVisible();
  await expect(page.getByTestId("telemetry-point-select")).toContainText("T01");
  await expect(page.getByTestId("telemetry-range-1h")).toHaveAttribute(
    "aria-pressed",
    "true",
  );

  const chart = page.getByTestId("telemetry-chart");
  await expect(chart).toContainText("42.5");
  await expect(page.getByTestId("telemetry-stats")).toContainText(
    "共 1 个数据点",
  );

  // Every range switch replaces the series; the latest value never goes stale.
  await page.getByTestId("telemetry-range-24h").click();
  await expect(page.getByTestId("telemetry-range-24h")).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await expect(page.getByTestId("telemetry-chart")).toContainText("42.5");

  await page.getByTestId("telemetry-range-7d").click();
  await expect(page.getByTestId("telemetry-range-7d")).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await expect(page.getByTestId("telemetry-chart")).toContainText("42.5");
  await expect(page.getByText(/遥测数据加载失败/)).toHaveCount(0);

  expect(consoleErrors).toEqual([]);

  await request.delete(`/api/v1/products/${product.id}`, { headers });
});

test("device detail lifecycle actions follow the backend state machine", async ({
  page,
  request,
}) => {
  const suffix = Date.now();
  const loginResponse = await request.post("/api/v1/auth/login", {
    data: { username: "admin", password: "admin123" },
  });
  const token = (await loginResponse.json()).access_token as string;
  const headers = { Authorization: `Bearer ${token}` };

  const productResponse = await request.post("/api/v1/products", {
    headers,
    data: { code: `E2E-D2-LIFE-P-${suffix}`, name: `生命周期产品 ${suffix}` },
  });
  expect(productResponse.ok()).toBeTruthy();
  const product = (await productResponse.json()) as { id: number };

  const deviceResponse = await request.post("/api/v1/devices", {
    headers,
    data: {
      code: `E2E-D2-LIFE-D-${suffix}`,
      name: `生命周期设备 ${suffix}`,
      product_id: product.id,
    },
  });
  expect(deviceResponse.ok()).toBeTruthy();
  const device = (await deviceResponse.json()) as { id: number };

  await login(page);
  await page.goto(`/devices/${device.id}`);

  const statusPills = page.getByTestId("device-status-pills");
  const confirm = page.locator(".el-message-box");
  await expect(statusPills).toContainText("在用");

  // active -> disabled
  await page.getByTestId("lifecycle-disable").click();
  await expect(confirm).toBeVisible();
  await confirm.getByRole("button", { name: "停用" }).click();
  await expect(statusPills).toContainText("停用");
  await expect(statusPills).toContainText("离线");
  await expect(page.getByTestId("lifecycle-activate")).toBeVisible();
  await expect(page.getByTestId("lifecycle-disable")).toHaveCount(0);

  // disabled -> active
  await page.getByTestId("lifecycle-activate").click();
  await expect(confirm).toBeVisible();
  await confirm.getByRole("button", { name: "激活" }).click();
  await expect(statusPills).toContainText("在用");
  await expect(page.getByTestId("lifecycle-disable")).toBeVisible();
  await expect(page.getByTestId("lifecycle-activate")).toHaveCount(0);

  // active -> retired, the terminal state offers no further actions.
  await page.getByTestId("lifecycle-retire").click();
  await expect(confirm).toBeVisible();
  await confirm.getByRole("button", { name: "退役" }).click();
  await expect(statusPills).toContainText("退役");
  await expect(page.getByTestId("lifecycle-terminal")).toContainText(
    "生命周期操作已结束",
  );
  await expect(page.getByTestId("lifecycle-activate")).toHaveCount(0);
  await expect(page.getByTestId("lifecycle-disable")).toHaveCount(0);
  await expect(page.getByTestId("lifecycle-retire")).toHaveCount(0);

  // An active product with a retired device cannot be deleted by the backend,
  // so only the product reference is removed when allowed; leave it otherwise.
  const deleteResponse = await request.delete(`/api/v1/products/${product.id}`, {
    headers,
  });
  expect([200, 409]).toContain(deleteResponse.status());
});

test("add a telemetry point when a device has none", async ({
  page,
  request,
}) => {
  const suffix = Date.now();
  const loginResponse = await request.post("/api/v1/auth/login", {
    data: { username: "admin", password: "admin123" },
  });
  const token = (await loginResponse.json()).access_token as string;
  const headers = { Authorization: `Bearer ${token}` };

  const productResponse = await request.post("/api/v1/products", {
    headers,
    data: { code: `E2E-D2-POINT-P-${suffix}`, name: `测点产品 ${suffix}` },
  });
  expect(productResponse.ok()).toBeTruthy();
  const product = (await productResponse.json()) as { id: number };

  const deviceResponse = await request.post("/api/v1/devices", {
    headers,
    data: {
      code: `E2E-D2-POINT-D-${suffix}`,
      name: `测点设备 ${suffix}`,
      product_id: product.id,
    },
  });
  expect(deviceResponse.ok()).toBeTruthy();
  const device = (await deviceResponse.json()) as { id: number };

  await login(page);
  await page.goto(`/devices/${device.id}?tab=telemetry`);

  await expect(page.getByTestId("telemetry-no-points")).toContainText(
    "暂无测点",
  );
  await page.getByTestId("open-add-point").click();

  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  await dialog.getByTestId("point-code").fill("P01");
  await dialog.getByTestId("point-name").fill("压力");
  await dialog.getByTestId("point-unit").fill("kPa");
  await dialog.getByTestId("save-point").click();
  await expect(dialog).toBeHidden();

  await expect(page.getByTestId("telemetry-point-select")).toContainText("P01");
  // The freshly registered point has no readings: the chart says so honestly.
  await expect(page.getByText("暂无遥测数据")).toBeVisible();

  const pointsResponse = await request.get(
    `/api/v1/devices/${device.id}/points`,
    { headers },
  );
  const pointItems = (await pointsResponse.json()).items as Array<{
    code: string;
  }>;
  expect(pointItems.map((point) => point.code)).toContain("P01");

  await request.delete(`/api/v1/products/${product.id}`, { headers });
});

test("device shadow desired merges, clears and rejects invalid JSON", async ({
  page,
  request,
}) => {
  const suffix = Date.now();
  const loginResponse = await request.post("/api/v1/auth/login", {
    data: { username: "admin", password: "admin123" },
  });
  const token = (await loginResponse.json()).access_token as string;
  const headers = { Authorization: `Bearer ${token}` };

  // A non-auto-activating product keeps the device deletable after the test.
  const productResponse = await request.post("/api/v1/products", {
    headers,
    data: {
      code: `E2E-D2-SHADOW-P-${suffix}`,
      name: `影子产品 ${suffix}`,
      auto_activate: false,
    },
  });
  expect(productResponse.ok()).toBeTruthy();
  const product = (await productResponse.json()) as { id: number };

  const deviceResponse = await request.post("/api/v1/devices", {
    headers,
    data: {
      code: `E2E-D2-SHADOW-D-${suffix}`,
      name: `影子设备 ${suffix}`,
      product_id: product.id,
    },
  });
  expect(deviceResponse.ok()).toBeTruthy();
  const device = (await deviceResponse.json()) as { id: number };

  let patchCount = 0;
  page.on("request", (req) => {
    if (
      req.method() === "PATCH" &&
      req.url().includes(`/api/v1/devices/${device.id}/shadow`)
    ) {
      patchCount += 1;
    }
  });

  await login(page);
  await page.goto(`/devices/${device.id}?tab=shadow`);

  await expect(page.getByTestId("device-shadow")).toBeVisible();
  await expect(page.getByTestId("shadow-version")).toContainText("版本 0");
  await expect(page.getByTestId("shadow-reported-json")).toContainText("{}");
  await expect(page.getByTestId("shadow-desired-json")).toContainText("{}");
  await expect(page.getByTestId("shadow-delta-equal")).toContainText(
    "期望值与上报值一致",
  );

  const editor = await shadowJsonEditor(page);
  await editor.fill('{"mode":"auto"}');
  await page.getByTestId("save-desired").click();
  const confirm = page.locator(".el-message-box");
  await expect(confirm).toBeVisible();
  await confirm.getByRole("button", { name: "保存", exact: true }).click();
  await expect(confirm).toBeHidden();

  await expect(page.getByTestId("shadow-desired-json")).toContainText(
    '"mode": "auto"',
  );
  // No device has reported anything, so the real backend delta carries the
  // pending desired key.
  await expect(page.getByTestId("shadow-delta-json")).toContainText(
    '"mode": "auto"',
  );
  await expect(page.getByTestId("shadow-version")).toContainText("版本 1");

  // Invalid JSON blocks the confirmation and the PATCH entirely.
  await editor.fill('{"mode":');
  await page.getByTestId("save-desired").click();
  await expect(page.getByTestId("shadow-editor-error")).toContainText(
    "JSON 语法错误",
  );
  await expect(page.locator(".el-message-box")).toHaveCount(0);
  await page.waitForTimeout(600);
  expect(patchCount).toBe(1);

  // RFC 7396 makes `{}` the identity patch, so clearing sends a null for each
  // current desired key; the real backend then removes them.
  await page.getByTestId("clear-desired").click();
  await expect(confirm).toBeVisible();
  await confirm.getByRole("button", { name: "清空", exact: true }).click();
  await expect(confirm).toBeHidden();

  await expect(page.getByTestId("shadow-desired-json")).toContainText("{}");
  await expect(page.getByTestId("shadow-delta-equal")).toContainText(
    "期望值与上报值一致",
  );
  await expect(page.getByTestId("shadow-version")).toContainText("版本 2");
  expect(patchCount).toBe(2);

  await request.delete(`/api/v1/devices/${device.id}`, { headers });
  await request.delete(`/api/v1/products/${product.id}`, { headers });
});

test("device events list, filter and never leak another device's rows", async ({
  page,
  request,
}) => {
  const suffix = Date.now();
  const loginResponse = await request.post("/api/v1/auth/login", {
    data: { username: "admin", password: "admin123" },
  });
  const token = (await loginResponse.json()).access_token as string;
  const headers = { Authorization: `Bearer ${token}` };

  // Product creation publishes version 1, so the device can ingest events.
  const productResponse = await request.post("/api/v1/products", {
    headers,
    data: {
      code: `E2E-D2-EVENT-P-${suffix}`,
      name: `事件产品 ${suffix}`,
      thing_model: {
        schemaVersion: 2,
        properties: [],
        events: [
          {
            key: "overheat",
            name: "过热",
            level: "warning",
            params: [
              { key: "temperature", name: "温度", type: "number" },
            ],
          },
          { key: "boot", name: "启动", level: "info", params: [] },
        ],
        services: [],
      },
    },
  });
  expect(productResponse.ok()).toBeTruthy();
  const product = (await productResponse.json()) as { id: number };

  const deviceResponse = await request.post("/api/v1/devices", {
    headers,
    data: {
      code: `E2E-D2-EVENT-D-${suffix}`,
      name: `事件设备 ${suffix}`,
      product_id: product.id,
    },
  });
  expect(deviceResponse.ok()).toBeTruthy();
  const deviceA = (await deviceResponse.json()) as {
    id: number;
    code: string;
  };

  const credentialResponse = await request.post(
    `/api/v1/devices/${deviceA.id}/credentials`,
    { headers },
  );
  const credential = (await credentialResponse.json()) as { secret: string };
  const eventTime = new Date().toISOString();
  const ingest = await request.post(
    `/api/v1/ingest/http/${deviceA.code}/events`,
    {
      headers: { "X-Device-Secret": credential.secret },
      data: {
        ts: eventTime,
        event_key: "overheat",
        params: { temperature: 92.5 },
      },
    },
  );
  expect(ingest.ok()).toBeTruthy();

  // A second, pre-registered device gives the stale-row guard something real
  // to switch to; it has no events and stays deletable.
  const emptyProductResponse = await request.post("/api/v1/products", {
    headers,
    data: {
      code: `E2E-D2-NOEVENT-P-${suffix}`,
      name: `无事件产品 ${suffix}`,
      auto_activate: false,
    },
  });
  expect(emptyProductResponse.ok()).toBeTruthy();
  const emptyProduct = (await emptyProductResponse.json()) as { id: number };
  const emptyDeviceCode = `E2E-D2-NOEVENT-D-${suffix}`;
  const emptyDeviceResponse = await request.post("/api/v1/devices", {
    headers,
    data: {
      code: emptyDeviceCode,
      name: `无事件设备 ${suffix}`,
      product_id: emptyProduct.id,
    },
  });
  expect(emptyDeviceResponse.ok()).toBeTruthy();
  const deviceB = (await emptyDeviceResponse.json()) as { id: number };

  await login(page);
  await page.goto(`/devices/${deviceA.id}?tab=events`);

  await expect(page.getByTestId("device-events")).toBeVisible();
  await expect(page.getByTestId("event-row")).toHaveCount(1);
  const row = page.getByTestId("event-row").first();
  await expect(row).toContainText("overheat");
  await expect(row).toContainText("警告");

  await row.getByTestId("event-params-toggle").click();
  await expect(row.getByTestId("event-params-json")).toContainText(
    '"temperature": 92.5',
  );

  // The event_key filter and range apply immediately and keep the row.
  const keyFilter = page.getByTestId("event-key-filter");
  await keyFilter.fill("overheat");
  await keyFilter.press("Enter");
  await expect(page.getByTestId("event-row")).toHaveCount(1);
  await expect(page.getByText(/设备事件加载失败/)).toHaveCount(0);

  await page.getByTestId("event-range-24h").click();
  await expect(page.getByTestId("event-range-24h")).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await expect(page.getByTestId("event-row")).toHaveCount(1);

  await page.getByTestId("event-range-7d").click();
  await expect(page.getByTestId("event-range-7d")).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await expect(page.getByTestId("event-row")).toHaveCount(1);

  // A filter that matches nothing shows the honest empty state.
  await keyFilter.fill("missing");
  await keyFilter.press("Enter");
  await expect(page.getByTestId("events-empty")).toContainText("暂无设备事件");

  await keyFilter.fill("");
  await keyFilter.press("Enter");
  await expect(page.getByTestId("event-row")).toHaveCount(1);

  // Param-only navigation reuses the detail component; device A's rows must
  // not survive onto device B.
  await page.keyboard.press("Control+k");
  const palette = page.getByRole("dialog", { name: "命令面板" });
  await expect(palette).toBeVisible();
  await palette.getByRole("combobox").fill(emptyDeviceCode);
  const option = palette
    .getByRole("option")
    .filter({ hasText: emptyDeviceCode });
  await expect(option).toBeVisible();
  await option.click();
  await expect(page).toHaveURL(new RegExp(`/devices/${deviceB.id}$`));

  await openDeviceTab(page, "事件");
  await expect(page).toHaveURL(/[?&]tab=events/);
  await expect(page.getByTestId("events-empty")).toContainText("暂无设备事件");
  await expect(page.getByTestId("event-row")).toHaveCount(0);

  await request.delete(`/api/v1/devices/${deviceB.id}`, { headers });
  await request.delete(`/api/v1/products/${emptyProduct.id}`, { headers });
  // Device A is active, so the backend keeps it and its product; retire it so
  // it stops appearing as an online seed device.
  const retire = await request.post(
    `/api/v1/devices/${deviceA.id}/retire`,
    { headers },
  );
  expect([200, 409]).toContain(retire.status());
});

test("an aborted filtered event refetch is re-run, never showing old rows", async ({
  page,
  request,
}) => {
  const suffix = Date.now();
  const loginResponse = await request.post("/api/v1/auth/login", {
    data: { username: "admin", password: "admin123" },
  });
  const token = (await loginResponse.json()).access_token as string;
  const headers = { Authorization: `Bearer ${token}` };

  const productResponse = await request.post("/api/v1/products", {
    headers,
    data: {
      code: `E2E-D2-EVRACE-P-${suffix}`,
      name: `事件竞态产品 ${suffix}`,
      thing_model: {
        schemaVersion: 2,
        properties: [],
        events: [
          {
            key: "overheat",
            name: "过热",
            level: "warning",
            params: [{ key: "temperature", name: "温度", type: "number" }],
          },
        ],
        services: [],
      },
    },
  });
  expect(productResponse.ok()).toBeTruthy();
  const product = (await productResponse.json()) as { id: number };

  const deviceResponse = await request.post("/api/v1/devices", {
    headers,
    data: {
      code: `E2E-D2-EVRACE-D-${suffix}`,
      name: `事件竞态设备 ${suffix}`,
      product_id: product.id,
    },
  });
  expect(deviceResponse.ok()).toBeTruthy();
  const device = (await deviceResponse.json()) as {
    id: number;
    code: string;
  };

  const credentialResponse = await request.post(
    `/api/v1/devices/${device.id}/credentials`,
    { headers },
  );
  const credential = (await credentialResponse.json()) as { secret: string };
  const ingest = await request.post(
    `/api/v1/ingest/http/${device.code}/events`,
    {
      headers: { "X-Device-Secret": credential.secret },
      data: {
        ts: new Date().toISOString(),
        event_key: "overheat",
        params: { temperature: 92.5 },
      },
    },
  );
  expect(ingest.ok()).toBeTruthy();

  await login(page);
  await page.goto(`/devices/${device.id}?tab=events`);
  await expect(page.getByTestId("event-row")).toHaveCount(1);
  await expect(page.getByTestId("event-row")).toContainText("overheat");

  // Delay the filtered refetch, then leave the tab while it is in flight.
  const eventsPattern = new RegExp(`/api/v1/devices/${device.id}/events`);
  await page.route(eventsPattern, async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 2000));
    try {
      await route.continue();
    } catch {
      // The app aborted the request when the tab changed.
    }
  });

  const keyFilter = page.getByTestId("event-key-filter");
  await keyFilter.fill("missing");
  await keyFilter.press("Enter");
  await openDeviceTab(page, "概览");
  await expect(page).toHaveURL(/[?&]tab=overview/);

  // Returning must refetch the current filter instead of restoring the old
  // `overheat` rows.
  await openDeviceTab(page, "事件");
  await expect(page.getByTestId("events-loading")).toBeVisible();
  await expect(page.getByTestId("event-row")).toHaveCount(0);
  await expect(page.getByTestId("events-empty")).toContainText("暂无设备事件", {
    timeout: 10000,
  });
  await expect(page.getByTestId("event-row")).toHaveCount(0);

  // Let any still-delayed aborted response resolve; it must not repopulate
  // the table.
  await page.waitForTimeout(2500);
  await expect(page.getByTestId("events-empty")).toBeVisible();
  await expect(page.getByTestId("event-row")).toHaveCount(0);

  await page.unroute(eventsPattern);

  const retire = await request.post(`/api/v1/devices/${device.id}/retire`, {
    headers,
  });
  expect([200, 409]).toContain(retire.status());
});

test("a pending shadow save never writes onto another device", async ({
  page,
  request,
}) => {
  const suffix = Date.now();
  const loginResponse = await request.post("/api/v1/auth/login", {
    data: { username: "admin", password: "admin123" },
  });
  const token = (await loginResponse.json()).access_token as string;
  const headers = { Authorization: `Bearer ${token}` };

  const productResponse = await request.post("/api/v1/products", {
    headers,
    data: {
      code: `E2E-D2-SHRACE-P-${suffix}`,
      name: `影子竞态产品 ${suffix}`,
      auto_activate: false,
    },
  });
  expect(productResponse.ok()).toBeTruthy();
  const product = (await productResponse.json()) as { id: number };

  const deviceAResponse = await request.post("/api/v1/devices", {
    headers,
    data: {
      code: `E2E-D2-SHRACE-A-${suffix}`,
      name: `影子竞态设备 A ${suffix}`,
      product_id: product.id,
    },
  });
  expect(deviceAResponse.ok()).toBeTruthy();
  const deviceA = (await deviceAResponse.json()) as {
    id: number;
    code: string;
  };

  const deviceBName = `影子竞态设备 B ${suffix}`;
  const deviceBCode = `E2E-D2-SHRACE-B-${suffix}`;
  const deviceBResponse = await request.post("/api/v1/devices", {
    headers,
    data: { code: deviceBCode, name: deviceBName, product_id: product.id },
  });
  expect(deviceBResponse.ok()).toBeTruthy();
  const deviceB = (await deviceBResponse.json()) as { id: number };

  await login(page);
  await page.goto(`/devices/${deviceA.id}?tab=shadow`);
  await expect(page.getByTestId("shadow-version")).toContainText("版本 0");

  // Hold A's PATCH long enough to navigate away first.
  const shadowPattern = new RegExp(
    `/api/v1/devices/${deviceA.id}/shadow$`,
  );
  await page.route(shadowPattern, async (route) => {
    if (route.request().method() !== "PATCH") {
      return route.continue();
    }
    await new Promise((resolve) => setTimeout(resolve, 2500));
    try {
      await route.continue();
    } catch {
      // The app aborted the request when the device changed.
    }
  });

  const editor = await shadowJsonEditor(page);
  await editor.fill('{"mode":"auto"}');
  await page.getByTestId("save-desired").click();
  const confirm = page.locator(".el-message-box");
  await expect(confirm).toBeVisible();
  await confirm.getByRole("button", { name: "保存", exact: true }).click();
  await expect(confirm).toBeHidden();

  // A param-only navigation reuses the detail component; A's save must not
  // land on B's shadow state or show its error on B.
  await page.keyboard.press("Control+k");
  const palette = page.getByRole("dialog", { name: "命令面板" });
  await expect(palette).toBeVisible();
  await palette.getByRole("combobox").fill(deviceBCode);
  const option = palette.getByRole("option").filter({ hasText: deviceBCode });
  await expect(option).toBeVisible();
  await option.click();
  await expect(page).toHaveURL(new RegExp(`/devices/${deviceB.id}$`));

  await openDeviceTab(page, "影子");
  await expect(page).toHaveURL(/[?&]tab=shadow/);
  await expect(page.getByTestId("shadow-version")).toContainText("版本 0");
  await expect(page.getByTestId("shadow-desired-json")).toContainText("{}");
  await expect(page.getByTestId("shadow-delta-equal")).toBeVisible();
  await expect(page.getByText(/保存期望值失败/)).toHaveCount(0);

  // Let A's delayed PATCH resolve; B's shadow stays untouched.
  await page.waitForTimeout(3000);
  await expect(page.getByTestId("shadow-version")).toContainText("版本 0");
  await expect(page.getByTestId("shadow-desired-json")).toContainText("{}");
  await expect(page.getByTestId("shadow-desired-json")).not.toContainText(
    '"mode": "auto"',
  );
  await expect(page.getByText(/保存期望值失败/)).toHaveCount(0);

  await page.unroute(shadowPattern);
  await request.delete(`/api/v1/devices/${deviceA.id}`, { headers });
  await request.delete(`/api/v1/devices/${deviceB.id}`, { headers });
  await request.delete(`/api/v1/products/${product.id}`, { headers });
});

test("a pending lifecycle action never writes onto another device", async ({
  page,
  request,
}) => {
  const suffix = Date.now();
  const loginResponse = await request.post("/api/v1/auth/login", {
    data: { username: "admin", password: "admin123" },
  });
  const token = (await loginResponse.json()).access_token as string;
  const headers = { Authorization: `Bearer ${token}` };

  const productResponse = await request.post("/api/v1/products", {
    headers,
    data: { code: `E2E-D2-RACE-P-${suffix}`, name: `竞态产品 ${suffix}` },
  });
  expect(productResponse.ok()).toBeTruthy();
  const product = (await productResponse.json()) as { id: number };

  const deviceAName = `竞态设备 A ${suffix}`;
  const deviceBName = `竞态设备 B ${suffix}`;
  const deviceACode = `E2E-D2-RACE-A-${suffix}`;
  const deviceBCode = `E2E-D2-RACE-B-${suffix}`;
  const deviceAResponse = await request.post("/api/v1/devices", {
    headers,
    data: { code: deviceACode, name: deviceAName, product_id: product.id },
  });
  expect(deviceAResponse.ok()).toBeTruthy();
  const deviceA = (await deviceAResponse.json()) as {
    id: number;
    code: string;
  };
  const deviceBResponse = await request.post("/api/v1/devices", {
    headers,
    data: { code: deviceBCode, name: deviceBName, product_id: product.id },
  });
  expect(deviceBResponse.ok()).toBeTruthy();
  const deviceB = (await deviceBResponse.json()) as {
    id: number;
    code: string;
  };

  async function seedLatest(
    device: { id: number; code: string },
    value: number,
  ): Promise<void> {
    const point = await request.post(`/api/v1/devices/${device.id}/points`, {
      headers,
      data: { code: "T01", name: "温度", unit: "°C" },
    });
    expect(point.ok()).toBeTruthy();
    const credentialResponse = await request.post(
      `/api/v1/devices/${device.id}/credentials`,
      { headers },
    );
    const credential = (await credentialResponse.json()) as { secret: string };
    const ingest = await request.post(`/api/v1/ingest/http/${device.code}`, {
      headers: { "X-Device-Secret": credential.secret },
      data: { ts: new Date().toISOString(), points: { T01: value } },
    });
    expect(ingest.ok()).toBeTruthy();
  }

  await seedLatest(deviceA, 11.1);
  await seedLatest(deviceB, 22.2);

  await login(page);
  await page.goto(`/devices/${deviceA.id}`);
  await expect(page.getByTestId("device-overview")).toContainText("11.1");

  // Hold A's disable response long enough to navigate away first.
  const disablePattern = new RegExp(
    `/api/v1/devices/${deviceA.id}/disable$`,
  );
  await page.route(disablePattern, async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 3000));
    try {
      await route.continue();
    } catch {
      // The app aborted the request when the route changed.
    }
  });

  await page.getByTestId("lifecycle-disable").click();
  const confirm = page.locator(".el-message-box");
  await expect(confirm).toBeVisible();
  await confirm.getByRole("button", { name: "停用" }).click();
  await expect(confirm).toBeHidden();

  // The palette navigates to another device id on the same route, so the
  // detail component is reused and the pending action must be discarded.
  await page.keyboard.press("Control+k");
  const palette = page.getByRole("dialog", { name: "命令面板" });
  await expect(palette).toBeVisible();
  await palette.getByRole("combobox").fill(deviceBCode);
  const option = palette.getByRole("option").filter({ hasText: deviceBCode });
  await expect(option).toBeVisible();
  await option.click();
  await expect(page).toHaveURL(new RegExp(`/devices/${deviceB.id}$`));

  const pills = page.getByTestId("device-status-pills");
  await expect(page.getByText(deviceBName, { exact: false }).first()).toBeVisible();
  await expect(pills).toContainText("在用");
  await expect(page.getByTestId("device-overview")).toContainText("22.2");

  // Let the slowed response resolve; nothing from A may land on B.
  await page.waitForTimeout(3500);
  await expect(page.getByText(deviceBName, { exact: false }).first()).toBeVisible();
  await expect(pills).toContainText("在用");
  await expect(page.getByTestId("device-overview")).toContainText("22.2");
  await expect(page.getByTestId("device-overview")).not.toContainText("11.1");
  await expect(page.getByText(/停用失败/)).toHaveCount(0);
  await expect(page.getByTestId("lifecycle-disable")).toBeEnabled();

  await page.unroute(disablePattern);
  const deleteResponse = await request.delete(
    `/api/v1/products/${product.id}`,
    { headers },
  );
  expect([200, 409]).toContain(deleteResponse.status());
});

test("device commands issue and cancel, credentials show a once-only secret", async ({
  page,
  request,
}) => {
  const suffix = Date.now();
  const productCode = `E2E-D2-CMD-P-${suffix}`;
  const productName = `命令产品 ${suffix}`;
  const deviceCode = `E2E-D2-CMD-D-${suffix}`;
  const deviceName = `命令设备 ${suffix}`;

  const loginResponse = await request.post("/api/v1/auth/login", {
    data: { username: "admin", password: "admin123" },
  });
  const token = (await loginResponse.json()).access_token as string;
  const headers = { Authorization: `Bearer ${token}` };

  // The model declares `set_mode`, so the command form renders a select and
  // the backend accepts the `mode` argument. Product creation publishes v1.
  const productResponse = await request.post("/api/v1/products", {
    headers,
    data: {
      code: productCode,
      name: productName,
      thing_model: {
        schemaVersion: 2,
        properties: [],
        events: [],
        services: [
          {
            key: "set_mode",
            name: "设置模式",
            input: [{ key: "mode", name: "模式", type: "string" }],
            output: [],
          },
        ],
      },
    },
  });
  expect(productResponse.ok()).toBeTruthy();
  const product = (await productResponse.json()) as { id: number };

  const deviceResponse = await request.post("/api/v1/devices", {
    headers,
    data: { code: deviceCode, name: deviceName, product_id: product.id },
  });
  expect(deviceResponse.ok()).toBeTruthy();
  const device = (await deviceResponse.json()) as { id: number };

  // Issuing a command requires an active credential; seed one with a name the
  // UI-created default cannot collide with.
  const bootstrap = await request.post(
    `/api/v1/devices/${device.id}/credentials`,
    { headers, data: { name: "bootstrap" } },
  );
  expect(bootstrap.ok()).toBeTruthy();

  const idempotencyKeys: string[] = [];
  const commandBodies: Record<string, unknown>[] = [];
  page.on("request", (req) => {
    const url = new URL(req.url());
    if (
      req.method() === "POST" &&
      new RegExp(`^/api/v1/devices/${device.id}/commands$`).test(url.pathname)
    ) {
      idempotencyKeys.push(req.headers()["idempotency-key"] ?? "");
      try {
        commandBodies.push(req.postDataJSON() as Record<string, unknown>);
      } catch {
        commandBodies.push({});
      }
    }
  });

  await login(page);
  await page.goto(`/devices/${device.id}?tab=commands`);

  await expect(page.getByTestId("device-commands")).toBeVisible();
  await expect(page.getByTestId("commands-empty")).toContainText("暂无命令");

  // The service select is populated from the product thing model.
  await page.getByTestId("command-service-select").click();
  await page.getByRole("option", { name: "设置模式", exact: true }).click();

  const paramsEditor = await commandJsonEditor(page);
  await paramsEditor.fill('{"mode":"eco"}');
  // Typing must never dispatch or rotate an idempotency key.
  await page.waitForTimeout(300);
  expect(idempotencyKeys).toHaveLength(0);
  await page.getByTestId("submit-command").click();

  const row = page.getByTestId("command-row").filter({ hasText: "set_mode" });
  await expect(row).toHaveCount(1);
  // Without a device reply the command stays pending (or briefly sent); both
  // are active states the UI can cancel.
  await expect(row.getByTestId("command-status")).toContainText(
    /等待|已发送/,
  );

  // The create carried exactly one non-empty idempotency key.
  expect(idempotencyKeys).toHaveLength(1);
  expect((idempotencyKeys[0] ?? "").length).toBeGreaterThan(10);
  expect(commandBodies[0]).toMatchObject({
    service: "set_mode",
    params: { mode: "eco" },
    expires_at: null,
  });

  await row.getByTestId("command-details-toggle").click();
  await expect(row.getByTestId("command-params-json")).toContainText(
    '"mode": "eco"',
  );
  await expect(row.getByTestId("command-idempotency-key")).not.toHaveText("—");

  // Invalid JSON blocks submit entirely: a readable error, no new request.
  await paramsEditor.fill('{"mode":');
  await page.getByTestId("submit-command").click();
  await expect(page.getByTestId("command-form-error")).toContainText(
    "JSON 语法错误",
  );
  await expect(page.locator(".el-message-box")).toHaveCount(0);
  await page.waitForTimeout(600);
  expect(idempotencyKeys).toHaveLength(1);

  // Cancel requires confirmation and flips the row to 已取消.
  await row.getByTestId("cancel-command").click();
  const confirm = page.locator(".el-message-box");
  await expect(confirm).toBeVisible();
  await confirm.getByRole("button", { name: "取消命令" }).click();
  await expect(row.getByTestId("command-status")).toContainText("已取消");
  await expect(row.getByTestId("cancel-command")).toHaveCount(0);

  // A settled attempt rotates the key: the next submit must carry a new one.
  // The optional expiry is submitted as an offset ISO datetime.
  const expiresInput = page.locator("#command-expires-at");
  await expiresInput.fill("2030-01-01 12:00:00");
  await expiresInput.press("Enter");
  await paramsEditor.fill('{"mode":"eco"}');
  await page.getByTestId("submit-command").click();
  await expect(
    page.getByTestId("command-row").filter({ hasText: "set_mode" }),
  ).toHaveCount(2);
  expect(idempotencyKeys).toHaveLength(2);
  expect(idempotencyKeys[1]).not.toBe(idempotencyKeys[0]);
  expect(commandBodies[1]).toMatchObject({
    service: "set_mode",
    params: { mode: "eco" },
  });
  expect(commandBodies[1]?.expires_at).toMatch(
    /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2}$/,
  );

  // Credentials: the bootstrap row is listed, never with a secret.
  await openDeviceTab(page, "凭证");
  await expect(page).toHaveURL(/[?&]tab=credentials/);
  await expect(page.getByTestId("device-credentials")).toBeVisible();
  await expect(page.getByTestId("credential-row")).toHaveCount(1);
  await expect(
    page.getByTestId("credential-row").filter({ hasText: "bootstrap" }),
  ).toContainText("有效");

  await page.getByTestId("open-create-credential").click();
  const createDialog = page.getByRole("dialog");
  await expect(createDialog).toBeVisible();
  await expect(createDialog.getByTestId("credential-name")).toHaveValue(
    "default",
  );

  // Delay the list reload triggered by issuance. The once-only secret must be
  // delivered before that reload resolves, so the modal appears promptly.
  const credentialListPattern = new RegExp(
    `/api/v1/devices/${device.id}/credentials$`,
  );
  await page.route(credentialListPattern, async (route) => {
    if (route.request().method() !== "GET") return route.continue();
    await new Promise((resolve) => setTimeout(resolve, 2000));
    try {
      await route.continue();
    } catch {
      // The page may have left the tab while the reload was in flight.
    }
  });
  await createDialog.getByTestId("save-credential").click();

  // The plaintext secret is shown once, with an explicit warning and copy.
  const secretDialog = page
    .getByRole("dialog")
    .filter({ hasText: "凭据已签发" });
  await expect(secretDialog).toBeVisible({ timeout: 1200 });
  await expect(
    secretDialog.getByTestId("credential-secret-warning"),
  ).toContainText("仅显示一次");
  const secretText = (
    await secretDialog.getByTestId("credential-secret").innerText()
  ).trim();
  expect(secretText.length).toBeGreaterThan(0);
  await expect(secretDialog.getByTestId("copy-secret")).toBeVisible();

  // The list is already loaded behind the modal and must not contain it.
  const listContainsSecret = await page
    .getByTestId("credential-row")
    .evaluateAll(
      (rows, secret) => rows.some((row) => (row.textContent ?? "").includes(secret)),
      secretText,
    );
  expect(listContainsSecret).toBe(false);

  await page.getByTestId("secret-saved").click();
  await expect(secretDialog).toBeHidden();
  // Closing drops the secret from the component and the DOM.
  const domContainsSecret = await page.evaluate(
    (secret) => document.body.innerText.includes(secret),
    secretText,
  );
  expect(domContainsSecret).toBe(false);

  await expect(page.getByTestId("credential-row")).toHaveCount(2);
  await page.unroute(credentialListPattern);
  const defaultRow = page
    .getByTestId("credential-row")
    .filter({ hasText: "default" });
  await expect(defaultRow).toBeVisible();
  const defaultRowContainsSecret = await defaultRow.evaluate(
    (element, value) => (element.textContent ?? "").includes(value),
    secretText,
  );
  expect(defaultRowContainsSecret).toBe(false);

  // Revoking asks for confirmation and refreshes the row to 已撤销.
  await defaultRow.getByTestId("revoke-credential").click();
  await expect(confirm).toBeVisible();
  await confirm.getByRole("button", { name: "撤销" }).click();
  await expect(defaultRow.getByTestId("credential-status")).toContainText(
    "已撤销",
  );
  await expect(defaultRow.getByTestId("revoke-credential")).toHaveCount(0);

  // The device is active (commands require it) so retire it for cleanup.
  const retire = await request.post(`/api/v1/devices/${device.id}/retire`, {
    headers,
  });
  expect([200, 409]).toContain(retire.status());
  const deleteResponse = await request.delete(
    `/api/v1/products/${product.id}`,
    { headers },
  );
  expect([200, 409]).toContain(deleteResponse.status());
});

test("a pending credential issuance never leaks its secret to another device", async ({
  page,
  request,
}) => {
  const suffix = Date.now();
  const productCode = `E2E-D2-CREDRACE-P-${suffix}`;
  const productName = `凭据竞态产品 ${suffix}`;
  const deviceACode = `E2E-D2-CREDRACE-A-${suffix}`;
  const deviceAName = `凭据竞态设备 A ${suffix}`;
  const deviceBCode = `E2E-D2-CREDRACE-B-${suffix}`;
  const deviceBName = `凭据竞态设备 B ${suffix}`;

  const loginResponse = await request.post("/api/v1/auth/login", {
    data: { username: "admin", password: "admin123" },
  });
  const token = (await loginResponse.json()).access_token as string;
  const headers = { Authorization: `Bearer ${token}` };

  // No declared services, so the command form must fall back to free text.
  const productResponse = await request.post("/api/v1/products", {
    headers,
    data: {
      code: productCode,
      name: productName,
      auto_activate: false,
    },
  });
  expect(productResponse.ok()).toBeTruthy();
  const product = (await productResponse.json()) as { id: number };

  const deviceAResponse = await request.post("/api/v1/devices", {
    headers,
    data: { code: deviceACode, name: deviceAName, product_id: product.id },
  });
  expect(deviceAResponse.ok()).toBeTruthy();
  const deviceA = (await deviceAResponse.json()) as { id: number };

  const deviceBResponse = await request.post("/api/v1/devices", {
    headers,
    data: { code: deviceBCode, name: deviceBName, product_id: product.id },
  });
  expect(deviceBResponse.ok()).toBeTruthy();
  const deviceB = (await deviceBResponse.json()) as { id: number };

  // B carries an already-expired credential to prove the status rule.
  const expired = await request.post(
    `/api/v1/devices/${deviceB.id}/credentials`,
    {
      headers,
      data: { name: "expired", expires_at: "2020-01-01T00:00:00Z" },
    },
  );
  expect(expired.ok()).toBeTruthy();

  await login(page);
  await page.goto(`/devices/${deviceA.id}?tab=credentials`);
  await expect(page.getByTestId("credentials-empty")).toContainText("暂无凭据");

  // Delay A's post-create list reload so the navigation happens first.
  const listPattern = new RegExp(
    `/api/v1/devices/${deviceA.id}/credentials$`,
  );
  await page.route(listPattern, async (route) => {
    if (route.request().method() !== "GET") return route.continue();
    await new Promise((resolve) => setTimeout(resolve, 2500));
    try {
      await route.continue();
    } catch {
      // The app aborted the reload when the device changed.
    }
  });

  await page.getByTestId("open-create-credential").click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  const reloadRequest = page.waitForRequest(
    (req) =>
      req.method() === "GET" &&
      listPattern.test(new URL(req.url()).pathname),
  );
  await dialog.getByTestId("save-credential").click();

  // The secret reaches the submitting device immediately, while the list
  // reload it triggered is still pending.
  const secretDialog = page
    .getByRole("dialog")
    .filter({ hasText: "凭据已签发" });
  await expect(secretDialog).toBeVisible({ timeout: 1200 });
  await reloadRequest;

  // Switch devices through the palette so the detail component is reused.
  await page.keyboard.press("Control+k");
  const palette = page.getByRole("dialog", { name: "命令面板" });
  await expect(palette).toBeVisible();
  await palette.getByRole("combobox").fill(deviceBCode);
  const option = palette.getByRole("option").filter({ hasText: deviceBCode });
  await expect(option).toBeVisible();
  await option.click();
  await expect(page).toHaveURL(new RegExp(`/devices/${deviceB.id}$`));

  await openDeviceTab(page, "凭证");
  await expect(page).toHaveURL(/[?&]tab=credentials/);
  await expect(page.getByTestId("device-credentials")).toBeVisible();
  await expect(page.getByText("凭据已签发")).toHaveCount(0);
  await expect(page.getByTestId("credential-secret")).toHaveCount(0);
  // B's own list shows the expired credential, never A's new one.
  await expect(page.getByTestId("credential-row")).toHaveCount(1);
  await expect(page.getByTestId("credential-status")).toContainText("已过期");

  // Let A's delayed reload settle; nothing may appear on B, and an abort must
  // never be reported as a network failure.
  await page.waitForTimeout(3000);
  await expect(page.getByText("凭据已签发")).toHaveCount(0);
  await expect(page.getByTestId("credential-row")).toHaveCount(1);
  await expect(page.getByText(/签发失败/)).toHaveCount(0);

  // No model services: the command form uses the free-text fallback.
  await openDeviceTab(page, "命令");
  await expect(page.getByTestId("command-service-input")).toBeVisible();
  await expect(page.getByTestId("command-service-select")).toHaveCount(0);

  await page.unroute(listPattern);
  await request.delete(`/api/v1/devices/${deviceA.id}`, { headers });
  await request.delete(`/api/v1/devices/${deviceB.id}`, { headers });
  await request.delete(`/api/v1/products/${product.id}`, { headers });
});

test("closed loop: model, device, ingest, shadow, command, tags and lifecycle", async ({
  page,
  request,
}) => {
  const suffix = Date.now();
  const productCode = `E2E-D2-LOOP-P-${suffix}`;
  const productName = `闭环产品 ${suffix}`;
  const deviceCode = `E2E-D2-LOOP-D-${suffix}`;
  const deviceName = `闭环设备 ${suffix}`;
  const pendingProductCode = `E2E-D2-LOOP-PENDING-P-${suffix}`;
  const pendingProductName = `闭环待激活产品 ${suffix}`;
  const pendingDeviceCode = `E2E-D2-LOOP-PENDING-D-${suffix}`;
  const pendingDeviceName = `闭环待激活设备 ${suffix}`;

  const consoleText: string[] = [];
  page.on("console", (message) => consoleText.push(message.text()));

  const loginResponse = await request.post("/api/v1/auth/login", {
    data: { username: "admin", password: "admin123" },
  });
  const token = (await loginResponse.json()).access_token as string;
  const headers = { Authorization: `Bearer ${token}` };

  await login(page);

  // 1. Create the product through the UI.
  await createProductThroughUi(page, productCode, productName);

  // 2. Build and publish the thing model through the UI.
  await page.getByRole("link", { name: productName, exact: true }).click();
  await expect(page).toHaveURL(/\/products\/\d+/);
  await page.getByRole("tab", { name: "物模型" }).click();
  await expect(page.getByTestId("thing-model-editor")).toBeVisible();

  const properties = page.getByTestId("model-properties");
  await properties.getByRole("button", { name: "添加属性" }).click();
  const temperature = properties.getByTestId("property-row").first();
  await temperature.getByTestId("property-key").fill("temperature");
  await temperature.getByTestId("property-name").fill("温度");
  await chooseSelect(page, temperature, "property-type", "数值");
  await chooseSelect(page, temperature, "property-access", "可读写");
  await temperature.getByTestId("property-unit").fill("°C");

  const services = page.getByTestId("model-services");
  await services.getByRole("button", { name: "添加服务" }).click();
  const setMode = services.getByTestId("service-row").first();
  await setMode.getByTestId("service-key").fill("set_mode");
  await setMode.getByTestId("service-name").fill("设置模式");
  await setMode.getByTestId("service-input").click();
  const paramDialog = page.getByTestId("param-dialog");
  await expect(paramDialog).toBeVisible();
  await paramDialog.getByTestId("param-add").click();
  const modeParam = paramDialog.getByTestId("param-row").first();
  await modeParam.getByTestId("param-name").fill("模式");
  await modeParam.getByTestId("param-key").fill("mode");
  await chooseSelect(page, modeParam, "param-type", "文本");
  await paramDialog.getByTestId("param-save").click();
  await expect(paramDialog).toBeHidden();

  await page.getByTestId("create-draft").click();
  await expect(page).toHaveURL(/[?&]tab=versions/);
  await expect(page.getByTestId("version-row")).toHaveCount(2);
  const draft = page.getByTestId("version-row").filter({ hasText: "v2" });
  await draft.getByRole("button", { name: "发布" }).click();
  const confirm = page.locator(".el-message-box");
  await expect(confirm).toBeVisible();
  await confirm.getByRole("button", { name: "发布" }).click();
  await expect(draft).toContainText("已发布");
  await expect(draft).toContainText("当前");

  // 3. Register the device through the UI with the published product.
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page
    .getByTestId("rail")
    .getByRole("link", { name: "设备", exact: true })
    .click();
  await expect(page).toHaveURL(/\/devices$/);
  await page.getByRole("button", { name: "注册设备" }).click();
  const deviceDialog = page.getByRole("dialog");
  await expect(deviceDialog).toBeVisible();
  await deviceDialog.getByPlaceholder("编码").fill(deviceCode);
  await deviceDialog.getByPlaceholder("名称").fill(deviceName);
  await expect(deviceDialog.getByRole("button", { name: "保存" })).toBeEnabled();
  await deviceDialog.getByText("选择产品").click();
  await page
    .getByRole("option", { name: productName, exact: true })
    .click();
  await expect(
    deviceDialog.getByText("保存后设备将自动激活为在用（不可删除）"),
  ).toBeVisible();
  await deviceDialog.getByRole("button", { name: "保存" }).click();
  await expect(deviceDialog).toBeHidden();
  const deviceRow = page
    .getByTestId("device-row")
    .filter({ hasText: deviceCode });
  await expect(deviceRow).toBeVisible();

  const devicesResponse = await request.get("/api/v1/devices", { headers });
  const deviceItems = (await devicesResponse.json()).items as Array<{
    id: number;
    code: string;
  }>;
  const device = deviceItems.find((item) => item.code === deviceCode);
  if (!device) throw new Error("created device not found");

  // 4. Open the detail, add the telemetry point the model declares, then issue
  //    a credential through the UI and capture its once-only secret.
  await deviceRow.getByRole("link", { name: deviceName }).click();
  await expect(page).toHaveURL(new RegExp(`/devices/${device.id}$`));
  await expect(page.getByTestId("device-status-pills")).toContainText("在用");

  await openDeviceTab(page, "遥测");
  await page.getByTestId("open-add-point").click();
  const pointDialog = page.getByRole("dialog");
  await expect(pointDialog).toBeVisible();
  await pointDialog.getByTestId("point-code").fill("temperature");
  await pointDialog.getByTestId("point-name").fill("温度");
  await pointDialog.getByTestId("point-unit").fill("°C");
  await pointDialog.getByTestId("save-point").click();
  await expect(pointDialog).toBeHidden();

  await openDeviceTab(page, "凭证");
  await expect(page.getByTestId("credentials-empty")).toContainText("暂无凭据");
  await page.getByTestId("open-create-credential").click();
  const credentialDialog = page.getByRole("dialog");
  await expect(credentialDialog).toBeVisible();
  await credentialDialog.getByTestId("save-credential").click();
  const secretDialog = page
    .getByRole("dialog")
    .filter({ hasText: "凭据已签发" });
  await expect(secretDialog).toBeVisible();
  const secret = (
    await secretDialog.getByTestId("credential-secret").innerText()
  ).trim();
  expect(secret.length).toBeGreaterThan(0);
  await page.getByTestId("secret-saved").click();
  await expect(secretDialog).toBeHidden();

  // 5. Real HTTP ingest with the captured secret, then reload the overview and
  //    see the latest reading.
  const ingest = await request.post(
    `/api/v1/ingest/http/${encodeURIComponent(deviceCode)}`,
    {
      headers: { "X-Device-Secret": secret },
      data: { ts: new Date().toISOString(), points: { temperature: 36.6 } },
    },
  );
  expect(ingest.ok()).toBeTruthy();
  await page.goto(`/devices/${device.id}?tab=overview`);
  await expect(page.getByTestId("device-overview")).toContainText("36.6");

  // 6. Merge the desired shadow through the UI; the delta reflects the real
  //    backend response (nothing has reported `mode` yet).
  await openDeviceTab(page, "影子");
  await expect(page.getByTestId("device-shadow")).toBeVisible();
  const shadowEditor = await shadowJsonEditor(page);
  await shadowEditor.fill('{"mode":"auto"}');
  await page.getByTestId("save-desired").click();
  await expect(confirm).toBeVisible();
  await confirm.getByRole("button", { name: "保存", exact: true }).click();
  await expect(confirm).toBeHidden();
  await expect(page.getByTestId("shadow-desired-json")).toContainText(
    '"mode": "auto"',
  );
  await expect(page.getByTestId("shadow-delta-json")).toContainText(
    '"mode": "auto"',
  );

  // 7. Issue and cancel a command through the UI.
  await openDeviceTab(page, "命令");
  await expect(page.getByTestId("device-commands")).toBeVisible();
  await page.getByTestId("command-service-select").click();
  await page
    .getByRole("option", { name: "设置模式", exact: true })
    .click();
  await (await commandJsonEditor(page)).fill('{"mode":"eco"}');
  await page.getByTestId("submit-command").click();
  const commandRow = page
    .getByTestId("command-row")
    .filter({ hasText: "set_mode" });
  await expect(commandRow).toHaveCount(1);
  await expect(commandRow.getByTestId("command-status")).toContainText(
    /等待|已发送/,
  );
  await commandRow.getByTestId("cancel-command").click();
  await expect(confirm).toBeVisible();
  await confirm.getByRole("button", { name: "取消命令" }).click();
  await expect(commandRow.getByTestId("command-status")).toContainText(
    "已取消",
  );

  // 8. Add, edit and delete a tag through the UI.
  await openDeviceTab(page, "标签");
  await expect(page).toHaveURL(/[?&]tab=tags/);
  await expect(page.getByTestId("tags-empty")).toContainText("暂无标签");
  await expect(page.getByTestId("tags-count")).toHaveAccessibleName(
    "标签数量 0",
  );
  // Client-side hint before the server can validate.
  await page.getByTestId("add-tag").click();
  await expect(page.getByTestId("tag-form-error")).toContainText(
    "请输入标签键",
  );
  await expect(page.getByTestId("tag-key")).toHaveAttribute(
    "aria-invalid",
    "true",
  );
  await expect(page.getByTestId("tag-key")).toHaveAttribute(
    "aria-describedby",
    "tag-form-hint tag-form-error",
  );
  await expect(page.getByTestId("tag-value")).toHaveAttribute(
    "aria-invalid",
    "true",
  );
  await page.getByTestId("tag-key").fill("line");
  await page.getByTestId("tag-value").fill("A");
  await page.getByTestId("add-tag").click();
  const tagRow = page.getByTestId("tag-row").filter({ hasText: "line" });
  await expect(tagRow).toHaveCount(1);
  await expect(tagRow.getByTestId("tag-row-value")).toHaveText("A");
  await expect(page.getByTestId("tags-count")).toHaveAccessibleName(
    "标签数量 1",
  );

  // A duplicate key is rejected by the server; its message is surfaced and no
  // second row is fabricated.
  await page.getByTestId("tag-key").fill("line");
  await page.getByTestId("tag-value").fill("duplicate");
  await page.getByTestId("add-tag").click();
  await expect(page.getByTestId("tag-form-error")).toContainText(
    "设备标签键已存在",
  );
  await expect(page.getByTestId("tag-row")).toHaveCount(1);

  await tagRow.getByTestId("edit-tag").click();
  const tagEditDialog = page
    .getByRole("dialog")
    .filter({ hasText: "编辑标签" });
  await expect(tagEditDialog).toBeVisible();
  await tagEditDialog.getByTestId("edit-tag-value").fill("B");
  await tagEditDialog.getByTestId("save-tag-edit").click();
  await expect(tagEditDialog).toBeHidden();
  await expect(tagRow.getByTestId("tag-row-value")).toHaveText("B");

  await tagRow.getByTestId("delete-tag").click();
  const tagConfirm = page.locator(".el-message-box");
  await expect(tagConfirm).toBeVisible();
  // A destructive confirmation defaults to the safe (cancel) action.
  await expect(
    tagConfirm.getByRole("button", { name: "取消", exact: true }),
  ).toBeFocused();
  await tagConfirm.getByRole("button", { name: "删除" }).click();
  await expect(page.getByTestId("tags-empty")).toContainText("暂无标签");

  // 9. Retire the device; the terminal state offers no further lifecycle action.
  //    The confirmation defaults to 取消, and escaping it changes nothing.
  await openDeviceTab(page, "概览");
  await page.getByTestId("lifecycle-retire").click();
  await expect(confirm).toBeVisible();
  await expect(
    confirm.getByRole("button", { name: "取消", exact: true }),
  ).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(confirm).toBeHidden();
  await expect(page.getByTestId("device-status-pills")).toContainText("在用");
  await expect(page.getByTestId("lifecycle-retire")).toBeFocused();
  await expect(page.getByTestId("lifecycle-terminal")).toHaveCount(0);

  await page.getByTestId("lifecycle-retire").click();
  await expect(confirm).toBeVisible();
  await confirm.getByRole("button", { name: "退役" }).click();
  const statusPills = page.getByTestId("device-status-pills");
  await expect(statusPills).toContainText("退役");
  await expect(page.getByTestId("lifecycle-terminal")).toContainText(
    "生命周期操作已结束",
  );
  await expect(page.getByTestId("lifecycle-activate")).toHaveCount(0);
  await expect(page.getByTestId("lifecycle-disable")).toHaveCount(0);
  await expect(page.getByTestId("lifecycle-retire")).toHaveCount(0);

  // 10. A product created with auto_activate:false keeps its device
  //     pre-registered, so that device is the one the UI can delete.
  const pendingProductResponse = await request.post("/api/v1/products", {
    headers,
    data: {
      code: pendingProductCode,
      name: pendingProductName,
      auto_activate: false,
    },
  });
  expect(pendingProductResponse.ok()).toBeTruthy();
  const pendingProduct = (await pendingProductResponse.json()) as {
    id: number;
  };
  const pendingDeviceResponse = await request.post("/api/v1/devices", {
    headers,
    data: {
      code: pendingDeviceCode,
      name: pendingDeviceName,
      product_id: pendingProduct.id,
    },
  });
  expect(pendingDeviceResponse.ok()).toBeTruthy();

  await page.setViewportSize({ width: 1440, height: 1000 });
  await page
    .getByTestId("rail")
    .getByRole("link", { name: "设备", exact: true })
    .click();
  await expect(page).toHaveURL(/\/devices$/);

  // The retired device can never be deleted by the backend, so the UI offers
  // only the disabled explanation, never an enabled delete.
  const retiredRow = page
    .getByTestId("device-row")
    .filter({ hasText: deviceCode });
  await expect(retiredRow).toContainText("退役");
  await expect(
    retiredRow.getByRole("button", { name: "删除", exact: true }),
  ).toHaveCount(0);
  const disabledDelete = retiredRow.getByRole("button", {
    name: "仅待激活设备可删除",
  });
  await expect(disabledDelete).toBeDisabled();
  await expect(disabledDelete).toHaveAttribute(
    "title",
    "仅待激活设备可删除",
  );

  const pendingRow = page
    .getByTestId("device-row")
    .filter({ hasText: pendingDeviceCode });
  await expect(pendingRow).toBeVisible();
  await expect(pendingRow).toContainText("待激活");
  await pendingRow.getByRole("button", { name: "删除", exact: true }).click();
  const pendingConfirm = page.locator(".el-message-box");
  await expect(pendingConfirm).toBeVisible();
  await pendingConfirm.getByRole("button", { name: "删除" }).click();
  await expect(
    page.getByTestId("device-row").filter({ hasText: pendingDeviceCode }),
  ).toHaveCount(0);

  // The captured secret must never reach the console.
  expect(consoleText.join("\n").includes(secret)).toBe(false);

  // The pending product is unreferenced now; the retired device's product
  // stays because the backend refuses while it references the device.
  await request.delete(`/api/v1/products/${pendingProduct.id}`, { headers });
  const productsResponse = await request.get("/api/v1/products", { headers });
  const productItems = (await productsResponse.json()).items as Array<{
    id: number;
    code: string;
  }>;
  const loopProduct = productItems.find((item) => item.code === productCode);
  if (loopProduct) {
    const productDelete = await request.delete(
      `/api/v1/products/${loopProduct.id}`,
      { headers },
    );
    expect([200, 409]).toContain(productDelete.status());
  }
});

test("product and device surfaces stay responsive, keyboard reachable and safe", async ({
  page,
  request,
}) => {
  const suffix = Date.now();
  const productCode = `E2E-D2-RESP-P-${suffix}`;
  const productName = `响应式产品 ${suffix}`;
  const deviceCode = `E2E-D2-RESP-D-${suffix}`;
  const deviceName = `响应式设备 ${suffix}`;

  const loginResponse = await request.post("/api/v1/auth/login", {
    data: { username: "admin", password: "admin123" },
  });
  const token = (await loginResponse.json()).access_token as string;
  const headers = { Authorization: `Bearer ${token}` };

  const productResponse = await request.post("/api/v1/products", {
    headers,
    data: {
      code: productCode,
      name: productName,
      auto_activate: false,
      thing_model: {
        schemaVersion: 2,
        properties: [
          {
            key: "temperature",
            name: "温度",
            type: "number",
            access: "r",
            unit: "°C",
          },
        ],
        events: [],
        services: [],
      },
    },
  });
  expect(productResponse.ok()).toBeTruthy();
  const product = (await productResponse.json()) as { id: number };

  const deviceResponse = await request.post("/api/v1/devices", {
    headers,
    data: {
      code: deviceCode,
      name: deviceName,
      product_id: product.id,
    },
  });
  expect(deviceResponse.ok()).toBeTruthy();
  const device = (await deviceResponse.json()) as { id: number };

  // A real tag gives the tags panel a row and a destructive action to inspect.
  const tagResponse = await request.post(
    `/api/v1/devices/${device.id}/tags`,
    { headers, data: { key: "line", value: "A" } },
  );
  expect(tagResponse.ok()).toBeTruthy();

  const widths = [1440, 1280, 760] as const;

  async function expectNoOverflow(label: string): Promise<void> {
    for (const width of widths) {
      await page.setViewportSize({ width, height: 1000 });
      const metrics = await page.evaluate(() => ({
        scrollWidth: document.documentElement.scrollWidth,
        innerWidth: window.innerWidth,
      }));
      expect(
        metrics.scrollWidth,
        `${label} at ${width}px`,
      ).toBeLessThanOrEqual(metrics.innerWidth + 1);
    }
  }

  await login(page);
  await page.setViewportSize({ width: 1440, height: 1000 });

  await page
    .getByTestId("rail")
    .getByRole("link", { name: "产品", exact: true })
    .click();
  await expect(page).toHaveURL(/\/products$/);
  await expectNoOverflow("product list");

  const productTabs = [
    { key: "overview", label: "概览", testId: "product-overview" },
    { key: "model", label: "物模型", testId: "thing-model-editor" },
    { key: "versions", label: "版本", testId: "version-row" },
  ] as const;

  await page.goto(`/products/${product.id}?tab=overview`);
  for (const tab of productTabs) {
    await page.getByRole("tab", { name: tab.label, exact: true }).click();
    await expect(page).toHaveURL(new RegExp(`[?&]tab=${tab.key}`));
    await expect(page.getByTestId(tab.testId).first()).toBeVisible();
    await expectNoOverflow(`product detail ${tab.key}`);
  }

  // Product tabs use roving tabindex with arrow/Home/End navigation.
  await page.goto(`/products/${product.id}?tab=overview`);
  await expect(page.getByTestId("product-overview")).toBeVisible();
  await page.getByTestId("tab-overview").focus();
  await expect(page.getByTestId("tab-overview")).toBeFocused();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByTestId("tab-model")).toBeFocused();
  await expect(page.getByTestId("tab-model")).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await page.keyboard.press("End");
  await expect(page.getByTestId("tab-versions")).toBeFocused();
  await page.keyboard.press("Home");
  await expect(page.getByTestId("tab-overview")).toBeFocused();

  // An unknown deep-linked tab is cleaned back to overview.
  await page.goto(`/products/${product.id}?tab=bogus`);
  await expect(page).toHaveURL(/[?&]tab=overview/);

  await page.setViewportSize({ width: 1440, height: 1000 });
  await page
    .getByTestId("rail")
    .getByRole("link", { name: "设备", exact: true })
    .click();
  await expect(page).toHaveURL(/\/devices$/);
  await expectNoOverflow("device list");

  const deviceTabs = [
    { key: "overview", label: "概览", testId: "device-overview" },
    { key: "commissioning", label: "接入", testId: "device-commissioning" },
    { key: "telemetry", label: "遥测", testId: "device-telemetry" },
    { key: "events", label: "事件", testId: "device-events" },
    { key: "shadow", label: "影子", testId: "device-shadow" },
    { key: "commands", label: "命令", testId: "device-commands" },
    { key: "credentials", label: "凭证", testId: "device-credentials" },
    { key: "tags", label: "标签", testId: "device-tags" },
  ] as const;

  await page.goto(`/devices/${device.id}?tab=overview`);
  for (const tab of deviceTabs) {
    await openDeviceTab(page, tab.label);
    await expect(page).toHaveURL(new RegExp(`[?&]tab=${tab.key}`));
    await expect(page.getByTestId(tab.testId)).toBeVisible();
    await expectNoOverflow(`device detail ${tab.key}`);
  }

  // Sub-tabs inside a group use roving arrows, Home and End.
  await page.getByTestId("tab-group-data").click();
  await expect(page.getByTestId("tab-telemetry")).toBeVisible();
  await page.getByTestId("tab-telemetry").focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByTestId("tab-events")).toBeFocused();
  await expect(page.getByTestId("tab-events")).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await page.keyboard.press("End");
  await expect(page.getByTestId("tab-timeline")).toBeFocused();
  await expect(page.getByTestId("tab-timeline")).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await page.keyboard.press("Home");
  await expect(page.getByTestId("tab-telemetry")).toBeFocused();

  // The tags delete confirmation defaults focus to its cancel action.
  await openDeviceTab(page, "标签");
  await expect(page.getByTestId("tag-row")).toHaveCount(1);
  await page.getByTestId("delete-tag").click();
  const tagConfirm = page.locator(".el-message-box");
  await expect(tagConfirm).toBeVisible();
  await expect(
    tagConfirm.getByRole("button", { name: "取消", exact: true }),
  ).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(tagConfirm).toBeHidden();
  // Focus returns to the trigger and nothing was deleted.
  await expect(page.getByTestId("delete-tag")).toBeFocused();
  await expect(page.getByTestId("tag-row")).toHaveCount(1);

  await page.setViewportSize({ width: 1440, height: 1000 });
  await request.delete(`/api/v1/devices/${device.id}`, { headers });
  await request.delete(`/api/v1/products/${product.id}`, { headers });
});

test("tags tab shows loading, surfaces a server error and retries", async ({
  page,
  request,
}) => {
  const suffix = Date.now();
  const productCode = `E2E-D2-TAGERR-P-${suffix}`;
  const deviceCode = `E2E-D2-TAGERR-D-${suffix}`;

  const loginResponse = await request.post("/api/v1/auth/login", {
    data: { username: "admin", password: "admin123" },
  });
  const token = (await loginResponse.json()).access_token as string;
  const headers = { Authorization: `Bearer ${token}` };

  const productResponse = await request.post("/api/v1/products", {
    headers,
    data: {
      code: productCode,
      name: `标签错误产品 ${suffix}`,
      auto_activate: false,
    },
  });
  expect(productResponse.ok()).toBeTruthy();
  const product = (await productResponse.json()) as { id: number };

  const deviceResponse = await request.post("/api/v1/devices", {
    headers,
    data: {
      code: deviceCode,
      name: `标签错误设备 ${suffix}`,
      product_id: product.id,
    },
  });
  expect(deviceResponse.ok()).toBeTruthy();
  const device = (await deviceResponse.json()) as { id: number };

  let tagCalls = 0;
  const tagsPattern = new RegExp(`/api/v1/devices/${device.id}/tags$`);
  await page.route(tagsPattern, async (route) => {
    if (route.request().method() !== "GET") return route.continue();
    tagCalls += 1;
    if (tagCalls === 1) {
      await new Promise((resolve) => setTimeout(resolve, 700));
      await route.fulfill({
        status: 500,
        contentType: "application/json",
        body: JSON.stringify({ message: "标签服务不可用" }),
      });
      return;
    }
    await route.continue();
  });

  await login(page);
  await page.goto(`/devices/${device.id}?tab=tags`);

  // The delayed request keeps the honest skeleton on screen.
  await expect(page.getByTestId("tags-loading")).toBeVisible();
  await expect(page.getByTestId("tags-error")).toContainText(
    "标签加载失败：标签服务不可用",
  );
  await expect(page.getByTestId("tags-empty")).toHaveCount(0);

  await page
    .getByTestId("tags-error")
    .getByRole("button", { name: "重试" })
    .click();
  await expect(page.getByTestId("tags-empty")).toContainText("暂无标签");
  expect(tagCalls).toBe(2);

  await page.unroute(tagsPattern);
  await request.delete(`/api/v1/devices/${device.id}`, { headers });
  await request.delete(`/api/v1/products/${product.id}`, { headers });
});

test("a pending product update never writes onto another product", async ({
  page,
  request,
}) => {
  const suffix = Date.now();
  const productACode = `E2E-D2-PRACE-A-${suffix}`;
  const productAName = `产品竞态 A ${suffix}`;
  const productBCode = `E2E-D2-PRACE-B-${suffix}`;
  const productBName = `产品竞态 B ${suffix}`;
  const productBUpdatedName = `产品竞态 B 改名 ${suffix}`;

  const loginResponse = await request.post("/api/v1/auth/login", {
    data: { username: "admin", password: "admin123" },
  });
  const token = (await loginResponse.json()).access_token as string;
  const headers = { Authorization: `Bearer ${token}` };

  const emptyModel = {
    schemaVersion: 2,
    properties: [],
    events: [],
    services: [],
  };
  const productAResponse = await request.post("/api/v1/products", {
    headers,
    data: { code: productACode, name: productAName, thing_model: emptyModel },
  });
  expect(productAResponse.ok()).toBeTruthy();
  const productA = (await productAResponse.json()) as { id: number };

  const productBResponse = await request.post("/api/v1/products", {
    headers,
    data: { code: productBCode, name: productBName, thing_model: emptyModel },
  });
  expect(productBResponse.ok()).toBeTruthy();
  const productB = (await productBResponse.json()) as { id: number };

  const putPaths: string[] = [];
  page.on("request", (req) => {
    const url = new URL(req.url());
    if (
      req.method() === "PUT" &&
      /^\/api\/v1\/products\/\d+$/.test(url.pathname)
    ) {
      putPaths.push(url.pathname);
    }
  });

  await login(page);

  // A duplicate product code is mapped to the 编码 field, not a generic banner.
  await page
    .getByTestId("rail")
    .getByRole("link", { name: "产品", exact: true })
    .click();
  await page.getByRole("button", { name: "新建产品" }).click();
  const createDialog = page.getByRole("dialog");
  await expect(createDialog).toBeVisible();
  await createDialog.getByPlaceholder("编码").fill(productACode);
  await createDialog.getByPlaceholder("名称").fill("重复编码产品");
  await createDialog.getByRole("button", { name: "保存" }).click();
  await expect(createDialog.getByText("产品编码已存在")).toBeVisible();
  await createDialog.getByRole("button", { name: "取消" }).click();
  await expect(createDialog).toBeHidden();

  await page.goto(`/products/${productA.id}?tab=overview`);
  await expect(page.getByTestId("product-overview")).toContainText(
    productACode,
  );

  // Delay A's update long enough to navigate to B while it is in flight.
  const updatePattern = new RegExp(`/api/v1/products/${productA.id}$`);
  await page.route(updatePattern, async (route) => {
    if (route.request().method() !== "PUT") return route.continue();
    await new Promise((resolve) => setTimeout(resolve, 2500));
    try {
      await route.continue();
    } catch {
      // The page may have navigated while the request was delayed.
    }
  });

  await page.getByRole("button", { name: "编辑" }).click();
  const editDialog = page.getByRole("dialog");
  await expect(editDialog).toBeVisible();
  await editDialog.getByPlaceholder("名称").fill(`产品竞态 A 改名 ${suffix}`);
  await editDialog.getByRole("button", { name: "保存" }).click();
  // Close the dialog while the delayed PUT is still in flight.
  await page.keyboard.press("Escape");
  await expect(editDialog).toBeHidden();

  await page.keyboard.press("Control+k");
  const palette = page.getByRole("dialog", { name: "命令面板" });
  await expect(palette).toBeVisible();
  await palette.getByRole("combobox").fill(productBCode);
  const option = palette.getByRole("option").filter({ hasText: productBName });
  await expect(option).toBeVisible();
  await option.click();
  await expect(page).toHaveURL(new RegExp(`/products/${productB.id}$`));

  // B's identity must be visible immediately...
  await expect(page.getByTestId("product-overview")).toContainText(
    productBCode,
  );
  await expect(page.getByTestId("product-overview")).toContainText(
    productBName,
  );

  // ...and still after A's delayed PUT resolves.
  await page.waitForTimeout(3000);
  await expect(page).toHaveURL(new RegExp(`/products/${productB.id}$`));
  await expect(page.getByTestId("product-overview")).toContainText(
    productBCode,
  );
  await expect(page.getByTestId("product-overview")).not.toContainText(
    productACode,
  );
  await expect(page.getByText(/保存失败/)).toHaveCount(0);

  await page.getByRole("tab", { name: "版本" }).click();
  await expect(page.getByTestId("version-row")).toHaveCount(1);
  await expect(page.getByTestId("version-row").first()).toContainText("当前");

  // Editing B must address B, never the product A's stale continuation held.
  await page.getByRole("tab", { name: "概览" }).click();
  await page.getByRole("button", { name: "编辑" }).click();
  const bEditDialog = page.getByRole("dialog");
  await expect(bEditDialog.getByPlaceholder("名称")).toHaveValue(productBName);
  await bEditDialog.getByPlaceholder("名称").fill(productBUpdatedName);
  await bEditDialog.getByRole("button", { name: "保存" }).click();
  await expect(bEditDialog).toBeHidden();
  await expect(page.getByTestId("product-overview")).toContainText(
    productBUpdatedName,
  );

  expect(putPaths).toEqual([
    `/api/v1/products/${productA.id}`,
    `/api/v1/products/${productB.id}`,
  ]);

  await page.unroute(updatePattern);
  await request.delete(`/api/v1/products/${productA.id}`, { headers });
  await request.delete(`/api/v1/products/${productB.id}`, { headers });
});

test("an inactive device disables command, credential and shadow actions", async ({
  page,
  request,
}) => {
  const suffix = Date.now();
  const productCode = `E2E-D2-INACTIVE-P-${suffix}`;
  const deviceCode = `E2E-D2-INACTIVE-D-${suffix}`;

  const loginResponse = await request.post("/api/v1/auth/login", {
    data: { username: "admin", password: "admin123" },
  });
  const token = (await loginResponse.json()).access_token as string;
  const headers = { Authorization: `Bearer ${token}` };

  const productResponse = await request.post("/api/v1/products", {
    headers,
    data: { code: productCode, name: `停用表单产品 ${suffix}` },
  });
  expect(productResponse.ok()).toBeTruthy();
  const product = (await productResponse.json()) as { id: number };

  const deviceResponse = await request.post("/api/v1/devices", {
    headers,
    data: {
      code: deviceCode,
      name: `停用表单设备 ${suffix}`,
      product_id: product.id,
    },
  });
  expect(deviceResponse.ok()).toBeTruthy();
  const device = (await deviceResponse.json()) as { id: number };

  const retire = await request.post(`/api/v1/devices/${device.id}/retire`, {
    headers,
  });
  expect(retire.ok()).toBeTruthy();

  let mutationRequests = 0;
  page.on("request", (req) => {
    const url = new URL(req.url());
    if (
      req.method() === "POST" &&
      /^\/api\/v1\/devices\/\d+\/(commands|credentials)$/.test(url.pathname)
    ) {
      mutationRequests += 1;
    }
    if (
      req.method() === "PATCH" &&
      /^\/api\/v1\/devices\/\d+\/shadow$/.test(url.pathname)
    ) {
      mutationRequests += 1;
    }
  });

  await login(page);
  await page.goto(`/devices/${device.id}?tab=commands`);

  await expect(page.getByTestId("command-disabled-reason")).toContainText(
    "已退役设备不可下发命令",
  );
  await expect(page.getByTestId("command-service-input")).toBeDisabled();
  await expect(page.getByTestId("submit-command")).toBeDisabled();
  await expect(
    page.getByTestId("command-params").locator("textarea"),
  ).toBeDisabled();
  await page.getByTestId("submit-command").click({ force: true }).catch(() => {
    // Disabled controls do not dispatch the click.
  });

  await openDeviceTab(page, "凭证");
  await expect(page.getByTestId("credential-disabled-reason")).toContainText(
    "已退役设备不可签发凭据",
  );
  await expect(page.getByTestId("open-create-credential")).toBeDisabled();
  await page
    .getByTestId("open-create-credential")
    .click({ force: true })
    .catch(() => {
      // Disabled controls do not dispatch the click.
    });
  await expect(page.getByRole("dialog")).toHaveCount(0);

  await openDeviceTab(page, "影子");
  await expect(page.getByTestId("shadow-disabled-reason")).toContainText(
    "已退役设备不可修改期望值",
  );
  await expect(page.getByTestId("save-desired")).toBeDisabled();
  await expect(page.getByTestId("clear-desired")).toBeDisabled();
  const frozenEditor = await shadowJsonEditor(page);
  await expect(frozenEditor).toBeDisabled();
  await page.getByTestId("save-desired").click({ force: true }).catch(() => {
    // Disabled controls do not dispatch the click.
  });
  await expect(page.getByTestId("shadow-desired-json")).toContainText("{}");

  await page.waitForTimeout(400);
  expect(mutationRequests).toBe(0);

  // The retired device cannot be deleted, so its product stays as a fixture.
  const deleteResponse = await request.delete(
    `/api/v1/products/${product.id}`,
    { headers },
  );
  expect([200, 409]).toContain(deleteResponse.status());
});

test.describe("device certificates", () => {
  // Playwright traces may capture the open one-time PEM dialog when a retry
  // is recorded. These tests are local-only; do not upload test artifacts
  // from a run that retried a certificate test.

  test("device certificates issue once only, rotate, revoke and download the CA", async ({
  page,
  request,
}) => {
  const suffix = Date.now();
  const productCode = `E2E-D2-CERT-P-${suffix}`;
  const productName = `证书产品 ${suffix}`;
  const deviceCode = `E2E-D2-CERT-D-${suffix}`;
  const deviceName = `证书设备 ${suffix}`;
  const certificateName = `e2e-cert-${suffix}`;

  const loginResponse = await request.post("/api/v1/auth/login", {
    data: { username: "admin", password: "admin123" },
  });
  const token = (await loginResponse.json()).access_token as string;
  const headers = { Authorization: `Bearer ${token}` };

  // The certificate flow depends on an operator CA. When the backend answers
  // 503 the environment has no CA files; skip with an actionable reason
  // instead of faking a response.
  const caCheck = await request.get("/api/v1/x509/ca", { headers });
  test.skip(
    caCheck.status() === 503,
    "设备证书 CA 未配置（GET /x509/ca 返回 503）；请用 scripts/gen_dev_ca.py 生成 CA 并设置 INDUHUB_CA_CERT_FILE/INDUHUB_CA_KEY_FILE 后重跑。",
  );
  expect(caCheck.ok()).toBeTruthy();

  // An auto-activating product creates an active device, which is allowed to
  // receive certificates.
  const productResponse = await request.post("/api/v1/products", {
    headers,
    data: { code: productCode, name: productName, auto_activate: true },
  });
  expect(productResponse.ok()).toBeTruthy();
  const product = (await productResponse.json()) as { id: number };

  const deviceResponse = await request.post("/api/v1/devices", {
    headers,
    data: { code: deviceCode, name: deviceName, product_id: product.id },
  });
  expect(deviceResponse.ok()).toBeTruthy();
  const device = (await deviceResponse.json()) as { id: number };

  const consoleText: string[] = [];
  page.on("console", (message) => consoleText.push(message.text()));

  await login(page);
  await page.goto(`/devices/${device.id}?tab=certificates`);

  await expect(page.getByTestId("device-certificates")).toBeVisible();
  await expect(page.getByTestId("certificates-empty")).toContainText(
    "暂无设备证书",
  );
  // The count chip only appears once the list is loaded.
  await expect(page.getByTestId("certificates-count")).toHaveCount(0);

  // Issue: the form defaults to name `default` and 365 days.
  await page.getByTestId("open-issue-certificate").click();
  const issueForm = page.getByTestId("certificate-issue-form");
  await expect(issueForm).toBeVisible();
  await expect(issueForm.getByTestId("certificate-name")).toHaveValue(
    "default",
  );
  await expect(
    issueForm.getByTestId("certificate-validity-days").locator("input"),
  ).toHaveValue("365");
  await issueForm.getByTestId("certificate-name").fill(certificateName);
  await issueForm.getByTestId("save-certificate").click();

  // The one-time dialog shows both PEMs, the warning and copy actions.
  const issuedDialog = page.getByTestId("certificate-issued-dialog");
  await expect(issuedDialog).toBeVisible();
  await expect(
    issuedDialog.getByTestId("issued-private-key-warning"),
  ).toContainText("私钥仅显示一次");
  const certificatePem = (
    await issuedDialog.getByTestId("issued-certificate-pem").innerText()
  ).trim();
  const privateKeyPem = (
    await issuedDialog.getByTestId("issued-private-key-pem").innerText()
  ).trim();
  expect(certificatePem).toContain("BEGIN CERTIFICATE");
  expect(privateKeyPem).toContain("PRIVATE KEY");
  await expect(
    issuedDialog.getByTestId("copy-certificate-pem"),
  ).toBeVisible();
  await expect(
    issuedDialog.getByTestId("copy-private-key-pem"),
  ).toBeVisible();

  // Both copy actions report success through their button feedback.
  await page
    .context()
    .grantPermissions(["clipboard-read", "clipboard-write"]);
  await issuedDialog.getByTestId("copy-certificate-pem").click();
  await expect(
    issuedDialog.getByTestId("copy-certificate-pem"),
  ).toContainText("已复制");
  await issuedDialog.getByTestId("copy-private-key-pem").click();
  await expect(
    issuedDialog.getByTestId("copy-private-key-pem"),
  ).toContainText("已复制");

  // The list reload is fire-and-forget after issuance; wait for its row
  // before checking that the key never appears in list content.
  await expect(page.getByTestId("certificate-row")).toHaveCount(1);
  const listHasPrivateKey = await page
    .getByTestId("certificate-row")
    .evaluateAll(
      (rows, secret) =>
        rows.some((row) => (row.textContent ?? "").includes(secret)),
      privateKeyPem,
    );
  expect(listHasPrivateKey).toBe(false);

  // Closing drops both PEMs from the component and the DOM.
  await page.getByTestId("certificate-saved").click();
  await expect(issuedDialog).toBeHidden();
  await expect(
    issuedDialog.getByTestId("issued-private-key-pem"),
  ).toHaveCount(0);
  const bodyHasPrivateKey = await page.evaluate((secret) => {
    const root = document.documentElement;
    return root.innerHTML.includes(secret) || (root.textContent ?? "").includes(secret);
  }, privateKeyPem);
  expect(bodyHasPrivateKey).toBe(false);

  await expect(page.getByTestId("certificate-row")).toHaveCount(1);
  const firstRow = page.getByTestId("certificate-row").first();
  await expect(firstRow).toContainText(certificateName);
  await expect(firstRow.getByTestId("certificate-status")).toContainText(
    "有效",
  );
  await expect(firstRow.locator(".cn-cell")).toContainText(/^induhub-/);
  const currentYear = String(new Date().getFullYear());
  await expect(firstRow.getByTestId("certificate-validity")).toContainText(
    currentYear,
  );
  await expect(firstRow.getByTestId("certificate-validity")).toContainText(
    /\d{4}-\d{2}-\d{2} \d{2}:\d{2}/,
  );
  const firstSerial =
    (await firstRow.getByTestId("certificate-serial").getAttribute("title")) ??
    "";
  expect(firstSerial).toMatch(/^[0-9a-f]{32}$/);
  const fingerprint =
    (await firstRow
      .getByTestId("certificate-fingerprint")
      .getAttribute("title")) ?? "";
  expect(fingerprint).toMatch(/^[0-9a-f]{64}$/);
  await expect(page.getByTestId("certificate-table")).not.toContainText(
    "PRIVATE KEY",
  );
  await expect(page.getByTestId("certificates-count")).toContainText(
    "共 1 张",
  );

  // Rotate with the optional old-certificate revocation; the new PEMs are
  // shown once and the list then carries two rows, one revoked.
  await firstRow.getByTestId("rotate-certificate").click();
  const rotateForm = page.getByTestId("certificate-rotate-form");
  await expect(rotateForm).toBeVisible();
  await expect(rotateForm.getByTestId("rotate-certificate-name")).toHaveValue(
    certificateName,
  );
  await expect(rotateForm.getByTestId("rotate-revoke-old")).not.toBeChecked();
  await rotateForm.getByTestId("rotate-revoke-old").check();
  await rotateForm.getByTestId("save-rotated-certificate").click();

  await expect(issuedDialog).toBeVisible();
  const rotatedKeyPem = (
    await issuedDialog.getByTestId("issued-private-key-pem").innerText()
  ).trim();
  expect(rotatedKeyPem).toContain("PRIVATE KEY");
  await page.getByTestId("certificate-saved").click();
  await expect(issuedDialog).toBeHidden();

  await expect(page.getByTestId("certificate-row")).toHaveCount(2);
  await expect(page.getByTestId("certificates-count")).toContainText(
    "共 2 张",
  );
  const revokedRow = page
    .getByTestId("certificate-row")
    .filter({ hasText: "已吊销" });
  await expect(revokedRow).toHaveCount(1);
  await expect(revokedRow.getByTestId("certificate-serial")).toHaveAttribute(
    "title",
    firstSerial,
  );
  // Revoked history offers no further actions.
  await expect(revokedRow.getByTestId("rotate-certificate")).toHaveCount(0);
  await expect(revokedRow.getByTestId("revoke-certificate")).toHaveCount(0);

  // Revoke the remaining active certificate through the reason dialog and
  // the destructive confirmation.
  const activeRow = page
    .getByTestId("certificate-row")
    .filter({ hasText: "有效" });
  await activeRow.getByTestId("revoke-certificate").click();
  const revokeForm = page.getByTestId("certificate-revoke-form");
  await expect(revokeForm).toBeVisible();
  await revokeForm.getByTestId("revoke-reason").fill("e2e 轮换清理");
  await revokeForm.getByTestId("confirm-revoke-certificate").click();

  const confirm = page.locator(".el-message-box");
  await expect(confirm).toBeVisible();
  // A destructive confirmation defaults to its safe action.
  await expect(
    confirm.getByRole("button", { name: "关闭", exact: true }),
  ).toBeFocused();
  await confirm.getByRole("button", { name: "吊销" }).click();
  await expect(revokeForm).toBeHidden();
  await expect(page.getByTestId("certificate-row")).toHaveCount(2);
  const statuses = await page.getByTestId("certificate-status").allInnerTexts();
  expect(statuses.every((status) => status.trim() === "已吊销")).toBe(true);

  // The public CA downloads as ca.crt.
  const downloadPromise = page.waitForEvent("download");
  await page.getByTestId("download-ca").click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toBe("ca.crt");
  const downloadPath = await download.path();
  if (!downloadPath) throw new Error("CA download has no path");
  const downloadedCa = await readFile(downloadPath, "utf8");
  expect(downloadedCa).toContain("BEGIN CERTIFICATE");
  expect(downloadedCa).not.toContain("PRIVATE KEY");

  // No key material may reach the console during the whole flow.
  const consoleOutput = consoleText.join("\n");
  expect(consoleOutput).not.toContain("PRIVATE KEY");
  const keyLine = privateKeyPem.split("\n")[1] ?? "";
  const rotatedKeyLine = rotatedKeyPem.split("\n")[1] ?? "";
  if (keyLine) expect(consoleOutput).not.toContain(keyLine);
  if (rotatedKeyLine) expect(consoleOutput).not.toContain(rotatedKeyLine);

  // The device is active, so retire it before touching the product.
  const retire = await request.post(`/api/v1/devices/${device.id}/retire`, {
    headers,
  });
  expect([200, 409]).toContain(retire.status());
  const deleteResponse = await request.delete(
    `/api/v1/products/${product.id}`,
    { headers },
  );
  expect([200, 409]).toContain(deleteResponse.status());
});

test("a pending certificate issuance never leaks to another device", async ({
  page,
  request,
}) => {
  const suffix = Date.now();
  const productCode = `E2E-D2-CERTRACE-P-${suffix}`;
  const deviceACode = `E2E-D2-CERTRACE-A-${suffix}`;
  const deviceBCode = `E2E-D2-CERTRACE-B-${suffix}`;
  const certificateName = `e2e-race-${suffix}`;

  const loginResponse = await request.post("/api/v1/auth/login", {
    data: { username: "admin", password: "admin123" },
  });
  const token = (await loginResponse.json()).access_token as string;
  const headers = { Authorization: `Bearer ${token}` };

  const caCheck = await request.get("/api/v1/x509/ca", { headers });
  test.skip(
    caCheck.status() === 503,
    "设备证书 CA 未配置（GET /x509/ca 返回 503）；请用 scripts/gen_dev_ca.py 生成 CA 并设置 INDUHUB_CA_CERT_FILE/INDUHUB_CA_KEY_FILE 后重跑。",
  );
  expect(caCheck.ok()).toBeTruthy();

  // Pre-registered devices let the test delete both fixtures afterwards.
  const productResponse = await request.post("/api/v1/products", {
    headers,
    data: { code: productCode, name: `证书竞态产品 ${suffix}`, auto_activate: false },
  });
  expect(productResponse.ok()).toBeTruthy();
  const product = (await productResponse.json()) as { id: number };

  const deviceAResponse = await request.post("/api/v1/devices", {
    headers,
    data: {
      code: deviceACode,
      name: `证书竞态设备 A ${suffix}`,
      product_id: product.id,
    },
  });
  expect(deviceAResponse.ok()).toBeTruthy();
  const deviceA = (await deviceAResponse.json()) as { id: number };

  const deviceBResponse = await request.post("/api/v1/devices", {
    headers,
    data: {
      code: deviceBCode,
      name: `证书竞态设备 B ${suffix}`,
      product_id: product.id,
    },
  });
  expect(deviceBResponse.ok()).toBeTruthy();
  const deviceB = (await deviceBResponse.json()) as { id: number };

  await login(page);
  await page.goto(`/devices/${deviceA.id}?tab=certificates`);
  await expect(page.getByTestId("certificates-empty")).toContainText(
    "暂无设备证书",
  );

  // Delay A's post-create list reload so the device switch happens first.
  const listPattern = new RegExp(
    `/api/v1/devices/${deviceA.id}/certificates$`,
  );
  await page.route(listPattern, async (route) => {
    if (route.request().method() !== "GET") return route.continue();
    await new Promise((resolve) => setTimeout(resolve, 2500));
    try {
      await route.continue();
    } catch {
      // The app aborted the reload when the device changed.
    }
  });

  await page.getByTestId("open-issue-certificate").click();
  const issueForm = page.getByTestId("certificate-issue-form");
  await expect(issueForm).toBeVisible();
  await issueForm.getByTestId("certificate-name").fill(certificateName);
  const reloadRequest = page.waitForRequest(
    (req) =>
      req.method() === "GET" &&
      listPattern.test(new URL(req.url()).pathname),
  );
  await issueForm.getByTestId("save-certificate").click();

  // The one-time dialog opens before the delayed list reload resolves.
  const issuedDialog = page.getByTestId("certificate-issued-dialog");
  await expect(issuedDialog).toBeVisible({ timeout: 1200 });
  const privateKeyPem = (
    await issuedDialog.getByTestId("issued-private-key-pem").innerText()
  ).trim();
  expect(privateKeyPem).toContain("PRIVATE KEY");
  await reloadRequest;

  // Switch devices through the palette so the detail component is reused.
  await page.keyboard.press("Control+k");
  const palette = page.getByRole("dialog", { name: "命令面板" });
  await expect(palette).toBeVisible();
  await palette.getByRole("combobox").fill(deviceBCode);
  const option = palette.getByRole("option").filter({ hasText: deviceBCode });
  await expect(option).toBeVisible();
  await option.click();
  await expect(page).toHaveURL(new RegExp(`/devices/${deviceB.id}$`));

  // A's dialog and key must be gone before B's certificate tab is opened.
  await expect(page.getByTestId("certificate-issued-dialog")).toHaveCount(0);
  await expect(page.getByTestId("issued-private-key-pem")).toHaveCount(0);
  const domAfterSwitch = await page.evaluate(
    () => document.documentElement.innerHTML,
  );
  expect(domAfterSwitch).not.toContain("PRIVATE KEY");
  const keyLine = privateKeyPem.split("\n")[1] ?? "";
  if (keyLine) expect(domAfterSwitch).not.toContain(keyLine);

  await openDeviceTab(page, "证书");
  await expect(page).toHaveURL(/[?&]tab=certificates/);
  await expect(page.getByTestId("device-certificates")).toBeVisible();
  await expect(page.getByTestId("certificates-empty")).toContainText(
    "暂无设备证书",
  );
  await expect(page.getByTestId("certificate-row")).toHaveCount(0);
  await expect(page.getByText(certificateName)).toHaveCount(0);
  await expect(page.getByText(/证书加载失败/)).toHaveCount(0);

  // A's delayed reload must not repopulate B or raise a stale error banner.
  await page.waitForTimeout(3000);
  await expect(page.getByTestId("certificates-empty")).toBeVisible();
  await expect(page.getByTestId("certificate-row")).toHaveCount(0);
  await expect(page.getByText(/证书加载失败/)).toHaveCount(0);
  const domAfterDelay = await page.evaluate(
    () => document.documentElement.innerHTML,
  );
  expect(domAfterDelay).not.toContain("PRIVATE KEY");
  if (keyLine) expect(domAfterDelay).not.toContain(keyLine);

  await page.unroute(listPattern);
  const deleteB = await request.delete(`/api/v1/devices/${deviceB.id}`, {
    headers,
  });
  expect(deleteB.ok()).toBeTruthy();
  const deleteA = await request.delete(`/api/v1/devices/${deviceA.id}`, {
    headers,
  });
  expect(deleteA.ok()).toBeTruthy();
  const deleteProduct = await request.delete(
    `/api/v1/products/${product.id}`,
    { headers },
  );
  expect(deleteProduct.ok()).toBeTruthy();
});

test("certificate rotation is disabled for a retired device but revoke stays available", async ({
  page,
  request,
}) => {
  const suffix = Date.now();
  const productCode = `E2E-D2-CERTLIFE-P-${suffix}`;
  const deviceCode = `E2E-D2-CERTLIFE-D-${suffix}`;

  const loginResponse = await request.post("/api/v1/auth/login", {
    data: { username: "admin", password: "admin123" },
  });
  const token = (await loginResponse.json()).access_token as string;
  const headers = { Authorization: `Bearer ${token}` };

  const caCheck = await request.get("/api/v1/x509/ca", { headers });
  test.skip(
    caCheck.status() === 503,
    "设备证书 CA 未配置（GET /x509/ca 返回 503）；请用 scripts/gen_dev_ca.py 生成 CA 并设置 INDUHUB_CA_CERT_FILE/INDUHUB_CA_KEY_FILE 后重跑。",
  );
  expect(caCheck.ok()).toBeTruthy();

  const productResponse = await request.post("/api/v1/products", {
    headers,
    data: { code: productCode, name: `证书状态产品 ${suffix}`, auto_activate: true },
  });
  expect(productResponse.ok()).toBeTruthy();
  const product = (await productResponse.json()) as { id: number };

  const deviceResponse = await request.post("/api/v1/devices", {
    headers,
    data: {
      code: deviceCode,
      name: `证书状态设备 ${suffix}`,
      product_id: product.id,
    },
  });
  expect(deviceResponse.ok()).toBeTruthy();
  const device = (await deviceResponse.json()) as { id: number };

  const issued = await request.post(
    `/api/v1/devices/${device.id}/certificates`,
    { headers, data: { name: "lifecycle", validity_days: 30 } },
  );
  expect(issued.status()).toBe(201);

  const retire = await request.post(`/api/v1/devices/${device.id}/retire`, {
    headers,
  });
  expect(retire.ok()).toBeTruthy();

  await login(page);
  await page.goto(`/devices/${device.id}?tab=certificates`);
  await expect(page.getByTestId("certificate-row")).toHaveCount(1);

  // The same issuance reason disables both the header issue action and the
  // row-level rotation, while revocation remains available.
  await expect(page.getByTestId("certificate-disabled-reason")).toContainText(
    "已退役设备不可签发或轮换证书",
  );
  await expect(page.getByTestId("open-issue-certificate")).toBeDisabled();
  const row = page.getByTestId("certificate-row").first();
  await expect(row.getByTestId("certificate-status")).toContainText("有效");
  await expect(row.getByTestId("certificate-device-hint")).toContainText(
    "设备已退役，证书不会被认证",
  );
  await expect(row.getByTestId("rotate-certificate")).toBeDisabled();
  await expect(row.getByTestId("rotate-certificate")).toHaveAttribute(
    "title",
    "已退役设备不可签发或轮换证书",
  );
  await expect(row.getByTestId("revoke-certificate")).toBeEnabled();
  await row
    .getByTestId("rotate-certificate")
    .click({ force: true })
    .catch(() => {
      // Disabled controls do not dispatch the click.
    });
  await expect(page.getByRole("dialog")).toHaveCount(0);

  // The retired device cannot be deleted, so its product stays as a fixture.
  const deleteProduct = await request.delete(
    `/api/v1/products/${product.id}`,
    { headers },
  );
  expect([200, 409]).toContain(deleteProduct.status());
});
});

/**
 * OTA console and device delivery.
 *
 * The package is uploaded through the browser, the rollout is driven from the
 * console, and the device side is simulated with the real `/ingest/http`
 * endpoints and its credential. Nothing is mocked; every status asserted is
 * what the server stored after a real request.
 */
test.describe("ota console and device delivery", () => {
  function firmwareFixture(size = 64 * 1024): Buffer {
    const buffer = Buffer.alloc(size);
    for (let index = 0; index < size; index += 1) {
      // Mix newlines with binary bytes so a text-mode upload would corrupt it.
      buffer[index] = index % 7 === 0 ? 0x0a : (index * 31 + 7) & 0xff;
    }
    return buffer;
  }

  test("upload a package, rollout a device, report success and roll back", async ({
    page,
    request,
  }) => {
    test.setTimeout(180_000);
    const suffix = Date.now();
    const packageName = `E2E-OTA-PKG-${suffix}`;
    const jobName = `E2E-OTA-JOB-${suffix}`;
    const payload = firmwareFixture();
    const fullSha = createHash("sha256").update(payload).digest("hex");
    const sliceSha = createHash("sha256")
      .update(payload.subarray(0, 10))
      .digest("hex");

    const loginResponse = await request.post("/api/v1/auth/login", {
      data: { username: "admin", password: "admin123" },
    });
    expect(loginResponse.ok()).toBeTruthy();
    const token = (await loginResponse.json()).access_token as string;
    const headers = { Authorization: `Bearer ${token}` };
    const publicKey = await request.get("/api/v1/ota/public-key", {
      headers,
    });
    if (publicKey.status() === 503) {
      test.skip(true, "OTA signing key is not configured");
      return;
    }
    expect(publicKey.ok()).toBeTruthy();

    const productResponse = await request.post("/api/v1/products", {
      headers,
      data: {
        code: `E2E-OTA-P-${suffix}`,
        name: `OTA 产品 ${suffix}`,
      },
    });
    expect(productResponse.ok()).toBeTruthy();
    const product = (await productResponse.json()) as { id: number };

    const deviceResponse = await request.post("/api/v1/devices", {
      headers,
      data: {
        code: `E2E-OTA-D-${suffix}`,
        name: `OTA 设备 ${suffix}`,
        product_id: product.id,
      },
    });
    expect(deviceResponse.ok()).toBeTruthy();
    const device = (await deviceResponse.json()) as {
      id: number;
      code: string;
    };

    const credentialResponse = await request.post(
      `/api/v1/devices/${device.id}/credentials`,
      { headers },
    );
    expect(credentialResponse.ok()).toBeTruthy();
    const credential = (await credentialResponse.json()) as {
      secret: string;
    };
    const deviceHeaders = { "X-Device-Secret": credential.secret };

    await login(page);

    // OTA lives in the business workspace; the rail is its entry point.
    await page
      .getByTestId("rail")
      .getByRole("link", { name: "OTA", exact: true })
      .click();
    await expect(page).toHaveURL(/\/ota$/);
    await expect(
      page.getByRole("heading", { name: "OTA 升级", level: 1 }),
    ).toBeVisible();
    await expect(page.getByTestId("ota-tab-packages")).toHaveAttribute(
      "aria-selected",
      "true",
    );

    // Upload 64 KiB through the console.
    await page.getByTestId("ota-open-upload").click();
    const uploadDialog = page.getByRole("dialog");
    await expect(uploadDialog).toBeVisible();
    await uploadDialog.getByTestId("ota-upload-name").fill(packageName);
    await uploadDialog.getByTestId("ota-upload-version").fill("1.0.0");
    await uploadDialog.getByTestId("ota-upload-file").setInputFiles({
      name: "firmware-e2e.bin",
      mimeType: "application/octet-stream",
      buffer: payload,
    });
    await expect(
      uploadDialog.getByTestId("ota-upload-file-info"),
    ).toContainText("64.0 KiB");
    await uploadDialog.getByTestId("ota-upload-submit").click();
    await expect(uploadDialog).toBeHidden();

    const packageRow = page
      .getByTestId("ota-package-row")
      .filter({ hasText: packageName });
    await expect(packageRow).toBeVisible();
    await expect(packageRow.getByTestId("ota-package-version")).toHaveText(
      "1.0.0",
    );
    await expect(packageRow.getByTestId("ota-package-file")).toHaveText(
      "firmware-e2e.bin",
    );
    await expect(packageRow.getByTestId("ota-package-size")).toContainText(
      "64.0 KiB",
    );
    // The server hashed the stored bytes; a text-mode upload would differ.
    await expect(packageRow.getByTestId("ota-package-sha")).toHaveText(
      `${fullSha.slice(0, 12)}…`,
    );
    await expect(packageRow.getByTestId("ota-package-signature")).toHaveText(
      /^[0-9a-f]{12}…$/,
    );
    await expect(packageRow.getByTestId("ota-package-created")).not.toHaveText(
      "—",
    );

    // Create a job for exactly this device from the console.
    await page.getByTestId("ota-tab-jobs").click();
    await expect(page).toHaveURL(/[?&]tab=jobs/);
    await page.getByTestId("ota-open-create-job").click();
    const createDialog = page.getByRole("dialog");
    await expect(createDialog).toBeVisible();
    await createDialog.getByTestId("ota-job-package-select").click();
    await page
      .getByRole("option", { name: `${packageName} 1.0.0`, exact: true })
      .click();
    await createDialog.getByTestId("ota-job-name-input").fill(jobName);
    await createDialog.getByTestId("ota-job-target-type").click();
    await page
      .getByRole("option", { name: "设备 ID", exact: true })
      .click();
    await createDialog
      .getByTestId("ota-job-device-ids")
      .fill(String(device.id));
    await createDialog.getByTestId("ota-create-job-submit").click();
    await expect(createDialog).toBeHidden();

    const jobRow = page.getByTestId("ota-job-row").filter({
      hasText: jobName,
    });
    await expect(jobRow).toBeVisible();
    await expect(jobRow.getByTestId("ota-job-status")).toContainText("待开始");
    await expect(jobRow.getByTestId("ota-job-package")).toContainText(
      packageName,
    );

    // The frozen target set is visible in the expanded job detail.
    const jobDetail = page.getByTestId("ota-job-detail");
    await expect(jobDetail.getByTestId("ota-job-target-row")).toHaveCount(1);
    await expect(
      jobDetail.getByTestId("ota-job-target-row").first(),
    ).toContainText(device.code);
    await expect(
      jobDetail.getByTestId("ota-job-target-status").first(),
    ).toContainText("待下发");

    const jobsResponse = await request.get("/api/v1/ota/jobs", { headers });
    expect(jobsResponse.ok()).toBeTruthy();
    const jobItems = (await jobsResponse.json()).items as Array<{
      id: number;
      name: string;
    }>;
    const createdJob = jobItems.find((item) => item.name === jobName);
    if (!createdJob) throw new Error("created OTA job not found");

    // A package referenced by a job cannot be deleted; the 409 is surfaced.
    await page.getByTestId("ota-tab-packages").click();
    const guardedPackageRow = page
      .getByTestId("ota-package-row")
      .filter({ hasText: packageName });
    await guardedPackageRow.getByTestId("ota-package-delete").click();
    const deleteConfirm = page.locator(".el-message-box");
    await expect(deleteConfirm).toBeVisible();
    await deleteConfirm
      .getByRole("button", { name: "删除", exact: true })
      .click();
    await expect(
      page.getByText("升级包仍被 1 个升级任务引用，无法删除"),
    ).toBeVisible();
    await expect(guardedPackageRow).toBeVisible();
    await page.getByTestId("ota-tab-jobs").click();
    await expect(page).toHaveURL(/[?&]tab=jobs/);
    await expect(jobRow).toBeVisible();

    // Start the rollout.
    await jobRow.getByTestId("ota-job-action-start").click();
    const startConfirm = page.locator(".el-message-box");
    await expect(startConfirm).toBeVisible();
    await startConfirm
      .getByRole("button", { name: "开始", exact: true })
      .click();
    await expect(jobRow.getByTestId("ota-job-status")).toContainText("进行中");

    // The device sees the dispatched target through the real ingest endpoint.
    const deviceListResponse = await request.get(
      `/api/v1/ingest/http/${device.code}/ota/jobs`,
      { headers: deviceHeaders },
    );
    expect(deviceListResponse.ok()).toBeTruthy();
    const deviceJobs = (await deviceListResponse.json()).items as Array<{
      job_id: number;
      status: string;
      action: string;
    }>;
    const deviceTarget = deviceJobs.find(
      (item) => item.job_id === createdJob.id,
    );
    expect(deviceTarget?.status).toBe("dispatched");
    expect(deviceTarget?.action).toBe("install");

    // HTTP Range returns exactly the first ten stored bytes.
    const rangeResponse = await request.get(
      `/api/v1/ingest/http/${device.code}/ota/jobs/${createdJob.id}/artifact`,
      {
        headers: { ...deviceHeaders, Range: "bytes=0-9" },
      },
    );
    expect(rangeResponse.status()).toBe(206);
    expect(rangeResponse.headers()["content-range"]).toBe(
      `bytes 0-9/${payload.length}`,
    );
    const rangeBody = await rangeResponse.body();
    expect(rangeBody.length).toBe(10);
    expect(rangeBody.equals(payload.subarray(0, 10))).toBeTruthy();
    expect(createHash("sha256").update(rangeBody).digest("hex")).toBe(
      sliceSha,
    );

    // Report the real device state machine to success.
    for (const [status, progress] of [
      ["downloading", 25],
      ["verifying", 55],
      ["applying", 85],
      ["success", 100],
    ] as const) {
      const report = await request.post(
        `/api/v1/ingest/http/${device.code}/ota/jobs/${createdJob.id}/status`,
        { headers: deviceHeaders, data: { status, progress } },
      );
      expect(report.ok()).toBeTruthy();
      const body = (await report.json()) as { status: string; progress: number };
      expect(body.status).toBe(status);
    }

    // Reload the console; the job is complete and the target succeeded.
    await page.reload();
    await expect(page).toHaveURL(/[?&]tab=jobs/);
    const completedRow = page.getByTestId("ota-job-row").filter({
      hasText: jobName,
    });
    await expect(completedRow.getByTestId("ota-job-status")).toContainText(
      "已完成",
    );
    await completedRow.getByTestId("ota-job-details-toggle").click();
    const completedDetail = page.getByTestId("ota-job-detail");
    await expect(
      completedDetail.getByTestId("ota-job-target-row"),
    ).toHaveCount(1);
    await expect(
      completedDetail.getByTestId("ota-job-target-status"),
    ).toContainText("成功");
    await expect(
      completedDetail.getByTestId("ota-job-target-progress"),
    ).toContainText("100%");

    // Roll the completed job back from the console.
    await completedRow.getByTestId("ota-job-action-rollback").click();
    const rollbackConfirm = page.locator(".el-message-box");
    await expect(rollbackConfirm).toBeVisible();
    await rollbackConfirm
      .getByRole("button", { name: "回滚", exact: true })
      .click();
    await expect(completedRow.getByTestId("ota-job-status")).toContainText(
      "回滚中",
    );

    // The device is offered the rollback action and reports it done.
    const rollbackList = await request.get(
      `/api/v1/ingest/http/${device.code}/ota/jobs`,
      { headers: deviceHeaders },
    );
    expect(rollbackList.ok()).toBeTruthy();
    const rollbackItems = (await rollbackList.json()).items as Array<{
      job_id: number;
      status: string;
      action: string;
    }>;
    const rollbackTarget = rollbackItems.find(
      (item) => item.job_id === createdJob.id,
    );
    expect(rollbackTarget?.action).toBe("rollback");
    expect(rollbackTarget?.status).toBe("rollback_pending");

    const rolledBack = await request.post(
      `/api/v1/ingest/http/${device.code}/ota/jobs/${createdJob.id}/status`,
      { headers: deviceHeaders, data: { status: "rolled_back", progress: 100 } },
    );
    expect(rolledBack.ok()).toBeTruthy();
    expect(((await rolledBack.json()) as { status: string }).status).toBe(
      "rolled_back",
    );

    // Reload and confirm the terminal server state is shown, not guessed.
    await page.reload();
    await expect(page).toHaveURL(/[?&]tab=jobs/);
    const rolledBackRow = page.getByTestId("ota-job-row").filter({
      hasText: jobName,
    });
    await expect(rolledBackRow.getByTestId("ota-job-status")).toContainText(
      "已回滚",
    );

    // The device detail OTA tab lists the same job with its target state.
    await page.goto(`/devices/${device.id}?tab=ota`);
    await expect(page.getByTestId("device-ota")).toBeVisible();
    const deviceOtaRow = page
      .getByTestId("ota-target-row")
      .filter({ hasText: jobName });
    await expect(deviceOtaRow).toBeVisible();
    await expect(deviceOtaRow.getByTestId("ota-target-package")).toContainText(
      packageName,
    );
    await expect(deviceOtaRow.getByTestId("ota-target-status")).toContainText(
      "已回滚",
    );
    await expect(
      deviceOtaRow.getByTestId("ota-target-progress"),
    ).toHaveAttribute("aria-valuenow", "100");
  });

  test("failed completion can be retried without re-uploading", async ({
    page,
    request,
  }) => {
    test.setTimeout(180_000);
    const suffix = Date.now();
    const packageName = `E2E-OTA-RESUME-${suffix}`;
    const payload = firmwareFixture(32 * 1024);

    const loginResponse = await request.post("/api/v1/auth/login", {
      data: { username: "admin", password: "admin123" },
    });
    expect(loginResponse.ok()).toBeTruthy();
    const token = (await loginResponse.json()).access_token as string;
    const headers = { Authorization: `Bearer ${token}` };
    const status = await request.get("/api/v1/ota/status", { headers });
    if (!status.ok()) {
      test.skip(true, "OTA status unavailable");
      return;
    }
    if (!((await status.json()) as { enabled: boolean }).enabled) {
      test.skip(true, "OTA is disabled");
      return;
    }

    await login(page);
    await page.goto("/system/ota");

    let putCount = 0;
    let completeCount = 0;
    await page.route("**/api/v1/ota/uploads/**", async (route) => {
      const request_ = route.request();
      if (request_.method() === "PUT") putCount += 1;
      if (
        request_.method() === "POST" &&
        request_.url().endsWith("/complete")
      ) {
        completeCount += 1;
        if (completeCount === 1) {
          await route.fulfill({
            status: 503,
            contentType: "application/json",
            body: JSON.stringify({
              code: "OTA_SIGNING_UNAVAILABLE",
              message: "OTA 签名未配置",
              details: {},
              trace_id: "e2e-retry",
            }),
          });
          return;
        }
      }
      await route.continue();
    });

    await page.getByTestId("ota-open-upload").click();
    const dialog = page.getByRole("dialog");
    await dialog.getByTestId("ota-upload-name").fill(packageName);
    await dialog.getByTestId("ota-upload-version").fill("1.0.0");
    await dialog.getByTestId("ota-upload-file").setInputFiles({
      name: "firmware-retry.bin",
      mimeType: "application/octet-stream",
      buffer: payload,
    });
    await dialog.getByTestId("ota-upload-submit").click();

    // The first completion fails; the session and durable offset survive.
    await expect(dialog.getByTestId("ota-upload-error")).toBeVisible();
    await expect(dialog.getByTestId("ota-upload-offset")).toContainText(
      "服务端已持久化",
    );
    await expect(dialog.getByTestId("ota-upload-submit")).toContainText(
      "重试完成",
    );
    await expect(dialog.getByTestId("ota-upload-cancel")).toBeVisible();

    await dialog.getByTestId("ota-upload-submit").click();
    await expect(dialog).toBeHidden();

    // Only one chunk PUT happened: the retry completed without re-uploading.
    expect(putCount).toBe(1);
    expect(completeCount).toBe(2);
    await expect(
      page.getByTestId("ota-package-row").filter({ hasText: packageName }),
    ).toBeVisible();
  });

  test("cancel aborts the upload and deletes the session", async ({
    page,
    request,
  }) => {
    test.setTimeout(180_000);
    const suffix = Date.now();
    const packageName = `E2E-OTA-CANCEL-${suffix}`;
    const payload = firmwareFixture(4 * 1024 * 1024);

    const loginResponse = await request.post("/api/v1/auth/login", {
      data: { username: "admin", password: "admin123" },
    });
    expect(loginResponse.ok()).toBeTruthy();
    const token = (await loginResponse.json()).access_token as string;
    const headers = { Authorization: `Bearer ${token}` };
    const status = await request.get("/api/v1/ota/status", { headers });
    if (!status.ok()) {
      test.skip(true, "OTA status unavailable");
      return;
    }
    if (!((await status.json()) as { enabled: boolean }).enabled) {
      test.skip(true, "OTA is disabled");
      return;
    }

    await login(page);
    await page.goto("/system/ota");

    let uploadId: string | null = null;
    await page.route("**/api/v1/ota/uploads/**", async (route) => {
      const request_ = route.request();
      if (request_.method() === "PUT") {
        const match = request_.url().match(/\/ota\/uploads\/([^/?]+)/);
        if (match) uploadId = match[1];
        // Hold the chunk long enough for the user to cancel mid-upload.
        await new Promise((resolve) => setTimeout(resolve, 5000));
      }
      try {
        await route.continue();
      } catch {
        // The browser aborted the request when cancel was pressed.
      }
    });

    await page.getByTestId("ota-open-upload").click();
    const dialog = page.getByRole("dialog");
    await dialog.getByTestId("ota-upload-name").fill(packageName);
    await dialog.getByTestId("ota-upload-version").fill("1.0.0");
    await dialog.getByTestId("ota-upload-file").setInputFiles({
      name: "firmware-cancel.bin",
      mimeType: "application/octet-stream",
      buffer: payload,
    });
    await dialog.getByTestId("ota-upload-submit").click();
    await expect(dialog.getByTestId("ota-upload-cancel")).toBeVisible();
    await expect.poll(() => uploadId).not.toBeNull();

    await dialog.getByTestId("ota-upload-cancel").click();
    await expect(dialog).toBeHidden();

    const sessionId = uploadId as string | null;
    expect(sessionId).not.toBeNull();
    await expect
      .poll(async () => {
        const response = await request.get(
          `/api/v1/ota/uploads/${sessionId}`,
          { headers },
        );
        if (response.status() === 404) return "gone";
        const body = (await response.json()) as { status?: string };
        return body.status ?? "unknown";
      })
      .not.toBe("uploading");
  });

  test("console shows an honest disabled state", async ({ page }) => {
    await page.route("**/api/v1/ota/status", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ enabled: false, max_bytes: 1024 }),
      });
    });
    await login(page);
    await page.goto("/system/ota");
    await expect(page.getByTestId("ota-disabled")).toBeVisible();
    await expect(page.getByTestId("ota-tab-packages")).toHaveCount(0);
  });
});

test.describe("rules, alarms and notification channels console", () => {
  async function apiToken(request: APIRequestContext): Promise<string> {
    const response = await request.post("/api/v1/auth/login", {
      data: { username: "admin", password: "admin123" },
    });
    expect(response.ok()).toBeTruthy();
    return (await response.json()).access_token as string;
  }

  async function confirmMessageBox(page: Page, label: string): Promise<void> {
    const box = page.locator(".el-message-box");
    await expect(box).toBeVisible();
    await box.getByRole("button", { name: label, exact: true }).click();
    await expect(box).toHaveCount(0);
  }

  function localDatetime(minutesFromNow: number): string {
    const date = new Date(Date.now() + minutesFromNow * 60_000);
    const pad = (value: number) => String(value).padStart(2, "0");
    return [
      `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`,
      `${pad(date.getHours())}:${pad(date.getMinutes())}`,
    ].join("T");
  }

  /**
   * Element Plus may forward data-testid to the wrapper or the inner input
   * depending on the component. Target whichever actually exists.
   */
  async function fillControl(
    scope: Locator,
    testId: string,
    value: string,
  ): Promise<void> {
    const control = scope.getByTestId(testId);
    const textbox = control.locator("input, textarea");
    if ((await textbox.count()) > 0) {
      await textbox.first().fill(value);
    } else {
      await control.fill(value);
    }
  }

  async function chooseSelectOption(
    page: Page,
    scope: Locator,
    testId: string,
    label: string,
  ): Promise<void> {
    // Wait out the previous dropdown's closing transition first.
    await expect(page.locator(".el-select-dropdown:visible")).toHaveCount(0);
    await scope.getByTestId(testId).click();
    await expect(page.locator(".el-select-dropdown:visible")).toHaveCount(1);
    await page
      .locator('.el-select-dropdown__item:visible[aria-selected="false"]')
      .filter({ hasText: label })
      .click();
    await expect(page.locator(".el-select-dropdown:visible")).toHaveCount(0);
  }

  async function controlValue(scope: Locator, testId: string): Promise<string> {
    const control = scope.getByTestId(testId);
    const textbox = control.locator("input, textarea");
    if ((await textbox.count()) > 0) {
      return textbox.first().inputValue();
    }
    return control.inputValue();
  }

  function normalizeRule(rule: {
    name: string;
    enabled: boolean;
    severity: string;
    trigger: unknown;
    condition: unknown;
    actions: { type: string; channel_ids?: number[]; [key: string]: unknown }[];
  }) {
    return {
      name: rule.name,
      enabled: rule.enabled,
      severity: rule.severity,
      trigger: rule.trigger,
      condition: rule.condition,
      actions: [...rule.actions]
        .map((action) => ({ ...action }))
        .sort((left, right) =>
          JSON.stringify(left).localeCompare(JSON.stringify(right)),
        ),
    };
  }

  async function activeTotal(
    request: APIRequestContext,
    headers: { Authorization: string },
  ): Promise<number> {
    const response = await request.get(
      "/api/v1/alarms?status=active&page=1&limit=1",
      { headers },
    );
    expect(response.ok()).toBeTruthy();
    return ((await response.json()) as { total: number }).total;
  }

  test("create a rule, trigger an alarm, acknowledge, silence and resolve", async ({
    page,
    request,
  }) => {
    test.setTimeout(180_000);
    const suffix = Date.now();
    const token = await apiToken(request);
    const headers = { Authorization: `Bearer ${token}` };

    const productResponse = await request.post("/api/v1/products", {
      headers,
      data: {
        code: `E2E-RULE-P-${suffix}`,
        name: `规则产品 ${suffix}`,
        thing_model: { properties: [] },
      },
    });
    expect(productResponse.ok()).toBeTruthy();
    const product = (await productResponse.json()) as { id: number };
    const deviceResponse = await request.post("/api/v1/devices", {
      headers,
      data: {
        code: `E2E-RULE-D-${suffix}`,
        name: `规则设备 ${suffix}`,
        product_id: product.id,
      },
    });
    expect(deviceResponse.ok()).toBeTruthy();
    const device = (await deviceResponse.json()) as {
      id: number;
      code: string;
    };
    const pointResponse = await request.post(
      `/api/v1/devices/${device.id}/points`,
      { headers, data: { code: "T01", name: "温度" } },
    );
    expect(pointResponse.ok()).toBeTruthy();
    const credentialResponse = await request.post(
      `/api/v1/devices/${device.id}/credentials`,
      { headers },
    );
    expect(credentialResponse.ok()).toBeTruthy();
    const credential = (await credentialResponse.json()) as { secret: string };

    const ruleName = `E2E-HIGH-TEMP-${suffix}`;
    await login(page);
    await page.goto("/system/rules");
    await expect(
      page.getByRole("heading", { name: "规则", level: 1 }),
    ).toBeVisible();
    await page.getByTestId("rule-open-create").click();
    const builder = page.getByRole("dialog");
    await expect(builder).toBeVisible();
    await fillControl(builder, "rule-name", ruleName);
    await fillControl(builder, "rule-point-code", "T01");
    await chooseSelectOption(
      page,
      builder,
      "rule-severity",
      "critical（严重）",
    );
    await chooseSelectOption(
      page,
      builder,
      "rule-alarm-severity",
      "critical（严重）",
    );
    await fillControl(
      builder,
      "rule-alarm-message",
      `温度过高 {value} ${suffix}`,
    );
    await builder.getByTestId("rule-save").click();
    await expect(builder).toBeHidden();

    const ruleRow = page.getByTestId("rule-row").filter({ hasText: ruleName });
    await expect(ruleRow).toBeVisible();
    await expect(ruleRow.getByTestId("rule-row-trigger")).toContainText("遥测");
    await expect(ruleRow.getByTestId("rule-row-severity")).toContainText("严重");

    await ruleRow.getByTestId("rule-more").click();
    await page.locator(".el-dropdown-menu:visible").getByTestId("rule-test").click();
    const testDialog = page
      .getByRole("dialog")
      .filter({ has: page.getByTestId("rule-test-context") });
    await expect(testDialog).toBeVisible();
    await testDialog.getByTestId("rule-test-submit").click();
    await expect(testDialog.getByTestId("rule-test-result")).toContainText(
      "匹配",
    );

    const ingest = await request.post(`/api/v1/ingest/http/${device.code}`, {
      headers: { "X-Device-Secret": credential.secret },
      data: { ts: new Date().toISOString(), points: { T01: 90 } },
    });
    expect(ingest.ok()).toBeTruthy();
    expect((await ingest.json()).accepted).toBe(1);

    await page.goto("/alarms");
    const alarmMessage = `温度过高 90 ${suffix}`;
    const alarmRow = page
      .getByTestId("alarm-row")
      .filter({ hasText: alarmMessage })
      .first();
    await expect(alarmRow).toBeVisible();
    await expect(alarmRow.getByTestId("alarm-status")).toContainText("活动");

    // The badges mirror the backend's active total, not a hard-coded number.
    const activeAfter = await activeTotal(request, headers);
    const badgeText = activeAfter > 99 ? "99+" : String(activeAfter);
    await expect(page.getByTestId("topbar-alarm-badge")).toHaveText(badgeText);
    await expect(page.getByTestId("rail-alarm-badge")).toHaveText(badgeText);

    await alarmRow.getByTestId("alarm-more").click();
    await page.locator(".el-dropdown-menu:visible").getByTestId("alarm-ack").click();
    await confirmMessageBox(page, "确认");
    // The list defaults to active alarms, so an acknowledged row leaves it.
    await page.getByTestId("alarm-filter-status").click();
    await page.getByRole("option", { name: "全部状态" }).click();
    await expect(alarmRow.getByTestId("alarm-status")).toContainText("已确认");
    const activeAfterAck = await activeTotal(request, headers);
    expect(activeAfterAck).toBe(activeAfter - 1);
    if (activeAfterAck === 0) {
      await expect(page.getByTestId("topbar-alarm-badge")).toHaveCount(0);
    } else {
      await expect(page.getByTestId("topbar-alarm-badge")).toHaveText(
        activeAfterAck > 99 ? "99+" : String(activeAfterAck),
      );
    }

    await alarmRow.getByTestId("alarm-more").click();
    await page.locator(".el-dropdown-menu:visible").getByTestId("alarm-silence").click();
    const silenceDialog = page
      .getByRole("dialog")
      .filter({ has: page.getByTestId("alarm-silence-until") });
    await expect(silenceDialog).toBeVisible();
    await page.getByTestId("alarm-silence-until").fill(localDatetime(60));
    await silenceDialog.getByTestId("alarm-silence-submit").click();
    await confirmMessageBox(page, "静默");
    await expect(alarmRow.getByTestId("alarm-status")).toContainText("已静默");

    await alarmRow.getByTestId("alarm-more").click();
    await page.locator(".el-dropdown-menu:visible").getByTestId("alarm-resolve").click();
    await confirmMessageBox(page, "解决");
    await expect(alarmRow.getByTestId("alarm-status")).toContainText("已解决");
  });

  test("rule builder round-trips contains, combined filters and notify rows", async ({
    page,
    request,
  }) => {
    test.setTimeout(120_000);
    const suffix = Date.now();
    const token = await apiToken(request);
    const headers = { Authorization: `Bearer ${token}` };

    const groupResponse = await request.post("/api/v1/device-groups", {
      headers,
      data: { code: `E2E-RT-G-${suffix}`, name: `往返分组 ${suffix}` },
    });
    expect(groupResponse.ok()).toBeTruthy();
    const group = (await groupResponse.json()) as {
      id: number;
      code: string;
    };
    const channelOne = await request.post("/api/v1/notification-channels", {
      headers,
      data: {
        name: `E2E-RT-CH1-${suffix}`,
        type: "webhook",
        config: { url: "https://example.com/hook-one" },
        enabled: true,
      },
    });
    const channelTwo = await request.post("/api/v1/notification-channels", {
      headers,
      data: {
        name: `E2E-RT-CH2-${suffix}`,
        type: "webhook",
        config: { url: "https://example.com/hook-two" },
        enabled: true,
      },
    });
    expect(channelOne.ok()).toBeTruthy();
    expect(channelTwo.ok()).toBeTruthy();
    const ch1 = (await channelOne.json()) as { id: number; name: string };
    const ch2 = (await channelTwo.json()) as { id: number; name: string };

    const payload = {
      name: `E2E-ROUND-TRIP-${suffix}`,
      enabled: true,
      severity: "warning",
      trigger: {
        type: "telemetry",
        device_ids: [1, 2],
        group_id: group.id,
        tag_key: "env",
        tag_value: "prod",
        point_code: null,
        event_key: null,
        service: null,
      },
      condition: {
        logic: "all",
        conditions: [
          { field: "value", op: "contains", value: "abc" },
          { field: "state", op: "eq", value: "hello" },
          { field: "value", op: "gt", value: 80 },
        ],
        labels: { site: "plant-a" },
      },
      actions: [
        {
          type: "alarm",
          severity: "critical",
          message: "round trip {value}",
        },
        { type: "notify", channel_ids: [ch1.id] },
        { type: "notify", channel_ids: [ch2.id] },
      ],
    };
    const createdResponse = await request.post("/api/v1/rules", {
      headers,
      data: payload,
    });
    expect(createdResponse.ok()).toBeTruthy();
    const created = (await createdResponse.json()) as typeof payload & {
      id: number;
    };

    await login(page);
    await page.goto("/system/rules");
    const row = page
      .getByTestId("rule-row")
      .filter({ hasText: payload.name });
    await expect(row).toBeVisible();
    await row.getByTestId("rule-edit").click();
    const dialog = page.getByRole("dialog");
    await expect(dialog).toBeVisible();

    expect(await controlValue(dialog, "rule-condition-value-0")).toBe("abc");
    expect(await controlValue(dialog, "rule-condition-value-1")).toBe("hello");
    expect(await controlValue(dialog, "rule-condition-value-2")).toBe("80");
    expect(await controlValue(dialog, "rule-device-ids")).toBe("1, 2");
    expect(await controlValue(dialog, "rule-tag-key")).toBe("env");
    expect(await controlValue(dialog, "rule-tag-value")).toBe("prod");
    await expect(dialog.getByTestId("rule-group-id")).toContainText(
      group.code,
    );
    const notifyRows = dialog.getByTestId("rule-notify-row");
    await expect(notifyRows).toHaveCount(2);
    await expect(notifyRows.nth(0)).toContainText(ch1.name);
    await expect(notifyRows.nth(1)).toContainText(ch2.name);

    await dialog.getByTestId("rule-save").click();
    await expect(dialog).toBeHidden();

    const savedResponse = await request.get(
      `/api/v1/rules/${created.id}`,
      { headers },
    );
    expect(savedResponse.ok()).toBeTruthy();
    const saved = (await savedResponse.json()) as typeof created;
    expect(normalizeRule(saved)).toEqual(normalizeRule(created));
    expect(
      saved.trigger.device_ids.includes(1) &&
        saved.trigger.device_ids.includes(2),
    ).toBe(true);
    expect(saved.trigger.group_id).toBe(group.id);
    expect(saved.trigger.tag_key).toBe("env");
    expect(saved.trigger.tag_value).toBe("prod");
    expect(saved.condition.conditions[0].value).toBe("abc");
    expect(saved.condition.conditions[1].value).toBe("hello");
    expect(saved.condition.conditions[2].value).toBe(80);
    const notifyIds = saved.actions
      .filter((action) => action.type === "notify")
      .map((action) => action.channel_ids[0])
      .sort();
    expect(notifyIds).toEqual([ch1.id, ch2.id].sort());

    await page.getByTestId("rule-filter-severity").click();
    await page
      .locator(".el-select-dropdown__item:visible")
      .filter({ hasText: "警告" })
      .click();
    await expect(
      page.getByTestId("rule-row").filter({ hasText: payload.name }),
    ).toBeVisible();
  });

  test("editing a URL warns before clearing stored headers", async ({
    page,
    request,
  }) => {
    test.setTimeout(120_000);
    const suffix = Date.now();
    const token = await apiToken(request);
    const headers = { Authorization: `Bearer ${token}` };
    const channelName = `E2E-HEADERS-${suffix}`;
    const created = await request.post("/api/v1/notification-channels", {
      headers,
      data: {
        name: channelName,
        type: "webhook",
        config: {
          url: "http://127.0.0.1:1/headers-one",
          method: "PATCH",
          headers: { "X-Secret": "keep-me" },
        },
        enabled: true,
      },
    });
    expect(created.ok()).toBeTruthy();
    const channel = (await created.json()) as {
      id: number;
      summary: { headers_configured?: boolean; method?: string };
    };
    expect(channel.summary.headers_configured).toBe(true);
    expect(channel.summary.method).toBe("PATCH");

    await login(page);
    await page.goto("/system/channels");
    const row = page.getByTestId("channel-row").filter({ hasText: channelName });
    await expect(row).toBeVisible();
    await row.getByTestId("channel-edit").click();
    const dialog = page.getByRole("dialog", { name: "编辑通知渠道" });
    await expect(dialog).toBeVisible();
    await expect(
      dialog.getByTestId("channel-webhook-method"),
    ).toContainText("PATCH");
    await fillControl(
      dialog,
      "channel-webhook-url",
      "http://127.0.0.1:1/headers-two",
    );
    await dialog.getByTestId("channel-save").click();

    const confirm = page.locator(".el-message-box");
    await expect(confirm).toBeVisible();
    await expect(confirm).toContainText("请求头");
    await confirm.getByRole("button", { name: "继续", exact: true }).click();
    await expect(dialog).toBeHidden();

    const detail = await request.get(
      `/api/v1/notification-channels/${channel.id}`,
      { headers },
    );
    expect(detail.ok()).toBeTruthy();
    const body = (await detail.json()) as {
      summary: { headers_configured?: boolean; method?: string };
    };
    expect(body.summary.headers_configured).toBe(false);
    expect(body.summary.method).toBe("PATCH");
  });

  test("create, test and disable a webhook channel with honest results", async ({
    page,
    request,
  }) => {
    test.setTimeout(120_000);
    const token = await apiToken(request);
    const headers = { Authorization: `Bearer ${token}` };
    const suffix = Date.now();
    const channelName = `E2E-HOOK-${suffix}`;

    await login(page);
    await page.goto("/system/channels");
    await expect(
      page.getByRole("heading", { name: "通知渠道", level: 1 }),
    ).toBeVisible();
    await page.getByTestId("channel-open-create").click();
    const dialog = page.getByRole("dialog");
    await expect(dialog).toBeVisible();
    await fillControl(dialog, "channel-name", channelName);
    await fillControl(
      dialog,
      "channel-webhook-url",
      "http://127.0.0.1:1/e2e-hook",
    );
    await chooseSelectOption(page, dialog, "channel-webhook-method", "PUT");
    await dialog.getByTestId("channel-save").click();
    await expect(dialog).toBeHidden();

    const row = page.getByTestId("channel-row").filter({ hasText: channelName });
    await expect(row).toBeVisible();
    await expect(row.getByTestId("channel-row-summary")).toContainText(
      "127.0.0.1",
    );
    await expect(row.getByTestId("channel-row-summary")).toContainText("PUT");

    const listResponse = await request.get(
      "/api/v1/notification-channels?page=1&limit=200",
      { headers },
    );
    expect(listResponse.ok()).toBeTruthy();
    const list = (await listResponse.json()) as {
      items: { id: number; name: string }[];
    };
    const channel = list.items.find((item) => item.name === channelName);
    expect(channel).toBeTruthy();
    const channelId = (channel as { id: number }).id;
    const detail = async () => {
      const response = await request.get(
        `/api/v1/notification-channels/${channelId}`,
        { headers },
      );
      expect(response.ok()).toBeTruthy();
      return (await response.json()) as {
        summary: { method?: string; host?: string | null };
      };
    };
    expect((await detail()).summary.method).toBe("PUT");

    // Editing the URL preserves the configured non-secret method.
    await row.getByTestId("channel-edit").click();
    const editDialog = page.getByRole("dialog");
    await expect(editDialog).toBeVisible();
    await expect(
      editDialog.getByTestId("channel-webhook-method"),
    ).toContainText("PUT");
    await fillControl(
      editDialog,
      "channel-webhook-url",
      "http://127.0.0.1:1/e2e-hook-2",
    );
    await editDialog.getByTestId("channel-save").click();
    await expect(editDialog).toBeHidden();
    expect((await detail()).summary.method).toBe("PUT");

    // Never fake a send: port 1 is closed, and private URLs may be disabled.
    await row.getByTestId("channel-test").click();
    const result = page.getByTestId("channel-test-result");
    await expect(result).toBeVisible();
    await expect(result).toContainText("失败");

    // PATCH disable keeps the encrypted config and needs no secret re-entry.
    await row.getByTestId("channel-toggle").click();
    await expect(row.getByTestId("channel-row-enabled")).toContainText("已停用");
    expect((await detail()).summary.method).toBe("PUT");
    await row.getByTestId("channel-toggle").click();
    await expect(row.getByTestId("channel-row-enabled")).toContainText("已启用");
    expect((await detail()).summary.method).toBe("PUT");

    // The retained config can still be exercised after toggling.
    await row.getByTestId("channel-test").click();
    await expect(result).toContainText("失败");
  });

  test("channel load failure warns and rules save without notify", async ({
    page,
    request,
  }) => {
    test.setTimeout(120_000);
    await apiToken(request);
    const suffix = Date.now();
    const ruleName = `E2E-NO-CHANNELS-${suffix}`;

    await page.route("**/api/v1/notification-channels*", async (route) => {
      await route.fulfill({
        status: 500,
        contentType: "application/json",
        body: JSON.stringify({
          code: "INTERNAL",
          message: "channel service unavailable",
          details: {},
          trace_id: "e2e-no-channels",
        }),
      });
    });

    await login(page);
    await page.goto("/system/rules");
    await expect(page.getByTestId("rules-channels-warning")).toBeVisible();
    await page.getByTestId("rule-open-create").click();
    const dialog = page.getByRole("dialog");
    await expect(dialog.getByTestId("rule-channels-warning")).toBeVisible();
    await fillControl(dialog, "rule-name", ruleName);
    await fillControl(dialog, "rule-point-code", "T01");
    await fillControl(dialog, "rule-alarm-message", "no channels");
    await dialog.getByTestId("rule-save").click();
    await expect(dialog).toBeHidden();
    await expect(
      page.getByTestId("rule-row").filter({ hasText: ruleName }),
    ).toBeVisible();
  });

  test("active alarm badge queues a follow-up refresh", async ({ page }) => {
    test.setTimeout(60_000);
    let requests = 0;
    await page.route("**/api/v1/alarms?status=active*", async (route) => {
      requests += 1;
      if (requests === 1) {
        await new Promise((resolve) => setTimeout(resolve, 1200));
      }
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          items: [],
          total: requests === 1 ? 1 : 2,
          page: 1,
          limit: 1,
        }),
      });
    });

    await login(page);
    // Both navigations happen while the first (delayed) count request is in
    // flight; the store must queue one follow-up instead of dropping them.
    await page
      .getByRole("link", { name: "管理后台", exact: true })
      .click();
    await expect(page).toHaveURL(/\/admin$/);
    await page.goto("/rules");
    await expect(page).toHaveURL(/\/rules$/);
    await expect(page.getByTestId("rail-alarm-badge")).toHaveText("2");
  });

  test("a late rule test response cannot populate another rule", async ({
    page,
    request,
  }) => {
    test.setTimeout(90_000);
    const suffix = Date.now();
    const token = await apiToken(request);
    const headers = { Authorization: `Bearer ${token}` };
    const makeRule = async (name: string) => {
      const response = await request.post("/api/v1/rules", {
        headers,
        data: {
          name,
          enabled: true,
          severity: "warning",
          trigger: { type: "telemetry", point_code: "T01" },
          condition: {
            logic: "all",
            conditions: [{ field: "value", op: "gt", value: 80 }],
          },
          actions: [{ type: "alarm", message: "x" }],
        },
      });
      expect(response.ok()).toBeTruthy();
      return (await response.json()) as { id: number; name: string };
    };
    const ruleA = await makeRule(`E2E-TEST-A-${suffix}`);
    const ruleB = await makeRule(`E2E-TEST-B-${suffix}`);
    const resultA = {
      matched: true,
      conditions: [{ field: "value", op: "gt", matched: true }],
      message: "A",
      trigger_matched: true,
      note: null,
    };
    const resultB = {
      matched: false,
      conditions: [{ field: "value", op: "gt", matched: false }],
      message: "B",
      trigger_matched: true,
      note: null,
    };
    await page.route(`**/api/v1/rules/${ruleA.id}/test`, async (route) => {
      await new Promise((resolve) => setTimeout(resolve, 1500));
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(resultA),
      });
    });
    await page.route(`**/api/v1/rules/${ruleB.id}/test`, async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(resultB),
      });
    });

    await login(page);
    await page.goto("/system/rules");
    const rowA = page
      .getByTestId("rule-row")
      .filter({ hasText: ruleA.name });
    const rowB = page
      .getByTestId("rule-row")
      .filter({ hasText: ruleB.name });
    await rowA.getByTestId("rule-more").click();
    await page.locator(".el-dropdown-menu:visible").getByTestId("rule-test").click();
    const dialogA = page
      .getByRole("dialog")
      .filter({ has: page.getByTestId("rule-test-context") });
    await dialogA.getByTestId("rule-test-submit").click();
    await dialogA
      .getByRole("button", { name: "Close this dialog" })
      .click();
    await expect(dialogA).toBeHidden();

    await rowB.getByTestId("rule-more").click();
    await page.locator(".el-dropdown-menu:visible").getByTestId("rule-test").click();
    const dialogB = page
      .getByRole("dialog")
      .filter({ has: page.getByTestId("rule-test-context") });
    await dialogB.getByTestId("rule-test-submit").click();
    await expect(dialogB.getByTestId("rule-test-result")).toContainText("B");
    await page.waitForTimeout(1700);
    await expect(dialogB.getByTestId("rule-test-result")).not.toContainText(
      "A",
    );
  });
});
