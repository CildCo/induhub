import { expect, test } from "@playwright/test";

test("login and reach overview", async ({ page }) => {
  await page.goto("/login");
  await page.getByPlaceholder("用户名").fill("admin");
  await page.getByPlaceholder("密码").fill("admin123");
  await page.getByRole("button", { name: "登录" }).click();
  await expect(page).toHaveURL(/\/overview/);
  await expect(page.getByText("设备总数")).toBeVisible();
});

test("create site, product and device, then see detail", async ({ page }) => {
  const suffix = Date.now();
  const siteName = `E2E 厂区 ${suffix}`;
  const productName = `E2E 产品 ${suffix}`;
  const deviceName = `E2E 设备 ${suffix}`;

  await page.goto("/login");
  await page.getByPlaceholder("用户名").fill("admin");
  await page.getByPlaceholder("密码").fill("admin123");
  await page.getByRole("button", { name: "登录" }).click();
  await expect(page).toHaveURL(/\/overview/);

  await page.getByTestId("rail").getByRole("link", { name: "站点", exact: true }).click();
  await page.getByRole("button", { name: "新建站点" }).click();
  const siteDialog = page.getByRole("dialog");
  await siteDialog.getByPlaceholder("编码").fill(`E2E-SITE-${suffix}`);
  await siteDialog.getByPlaceholder("名称").fill(siteName);
  await siteDialog.getByRole("button", { name: "保存" }).click();
  await expect(page.getByText(siteName)).toBeVisible();

  await page.getByTestId("rail").getByRole("link", { name: "产品", exact: true }).click();
  await page.getByRole("button", { name: "新建产品" }).click();
  const productDialog = page.getByRole("dialog");
  await productDialog.getByPlaceholder("编码").fill(`E2E-PRODUCT-${suffix}`);
  await productDialog.getByPlaceholder("名称").fill(productName);
  await productDialog.getByRole("button", { name: "保存" }).click();
  await expect(page.getByText(productName)).toBeVisible();

  await page.getByTestId("rail").getByRole("link", { name: "设备", exact: true }).click();
  await page.getByRole("button", { name: "注册设备" }).click();
  const deviceDialog = page.getByRole("dialog");
  await deviceDialog.getByPlaceholder("编码").fill(`E2E-DEVICE-${suffix}`);
  await deviceDialog.getByPlaceholder("名称").fill(deviceName);
  await deviceDialog.getByText("选择产品").click();
  await page.getByRole("option", { name: productName }).click();
  await deviceDialog.getByRole("button", { name: "保存" }).click();
  await expect(page.getByText(deviceName)).toBeVisible();
  await page.getByText(deviceName).click();
  await expect(page.getByRole("heading", { name: "设备详情" })).toBeVisible();
});

test("HTTP ingest updates the device latest value", async ({ page, request }) => {
  const suffix = Date.now();
  const login = await request.post("/api/v1/auth/login", {
    data: { username: "admin", password: "admin123" },
  });
  const token = (await login.json()).access_token;
  const headers = { Authorization: `Bearer ${token}` };

  const product = await (
    await request.post("/api/v1/products", {
      headers,
      data: {
        code: `E2E-ING-${suffix}`,
        name: "Ingest",
        thing_model: { properties: [] },
      },
    })
  ).json();
  const device = await (
    await request.post("/api/v1/devices", {
      headers,
      data: {
        code: `E2E-DEV-${suffix}`,
        name: "Ingest Device",
        product_id: product.id,
      },
    })
  ).json();
  await request.post(`/api/v1/devices/${device.id}/points`, {
    headers,
    data: { code: "T01", name: "温度" },
  });
  const credential = await (
    await request.post(`/api/v1/devices/${device.id}/credentials`, { headers })
  ).json();
  const ingest = await request.post(`/api/v1/ingest/http/${device.code}`, {
    headers: { "X-Device-Secret": credential.secret },
    data: { ts: new Date().toISOString(), points: { T01: 42.5 } },
  });
  expect(ingest.ok()).toBeTruthy();

  await page.goto("/login");
  await page.getByPlaceholder("用户名").fill("admin");
  await page.getByPlaceholder("密码").fill("admin123");
  await page.getByRole("button", { name: "登录" }).click();
  await expect(page).toHaveURL(/\/overview/);
  await page.goto(`/devices/${device.id}`);
  await expect(page.getByText("42.5")).toBeVisible();
});
