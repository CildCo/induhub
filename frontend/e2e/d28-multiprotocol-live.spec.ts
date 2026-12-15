import { expect, test, type Page } from "@playwright/test";

/** Live P5 acceptance for Modbus TCP and HTTP Pull collectors. */

const LIVE = process.env.INDUHUB_LIVE_E2E === "1";
const ADMIN_USER = process.env.INDUHUB_ADMIN_USER ?? "admin";
const ADMIN_PASSWORD = process.env.INDUHUB_ADMIN_PASSWORD ?? "admin123";
const MOCK_HOST = process.env.INDUHUB_MOCK_HOST ?? "127.0.0.1";
const MODBUS_PORT = process.env.INDUHUB_MOCK_MODBUS_PORT ?? "15020";
const HTTP_PORT = process.env.INDUHUB_MOCK_HTTP_PORT ?? "15021";

async function login(page: Page) {
  await page.goto("/login");
  await page.evaluate(() => sessionStorage.clear());
  await page.reload();
  await page.getByPlaceholder("用户名").fill(ADMIN_USER);
  await page.getByPlaceholder("密码").fill(ADMIN_PASSWORD);
  await page.getByRole("button", { name: "登录" }).click();
  await expect(page.getByTestId("rail")).toBeVisible();
}

async function chooseProtocol(page: Page, label: string) {
  await page.getByTestId("collector-protocol").click();
  await page.locator(".el-select-dropdown__item:visible").filter({ hasText: label }).click();
}

async function fillNumber(page: Page, testId: string, value: string) {
  const input = page.getByTestId(testId).locator("input");
  if (await input.count()) await input.first().fill(value);
  else await page.getByTestId(testId).fill(value);
}

async function deviceId(page: Page, code: string): Promise<number> {
  const token = await page.evaluate(() => localStorage.getItem("induhub_token"));
  const response = await page.request.get("/api/v1/devices", {
    headers: { Authorization: `Bearer ${token}` },
  });
  const items = (await response.json()).items as Array<{ id: number; code: string }>;
  const found = items.find((item) => item.code === code);
  if (!found) throw new Error(`device ${code} not found`);
  return found.id;
}

async function latest(page: Page, id: number, point: string): Promise<number> {
  const token = await page.evaluate(() => localStorage.getItem("induhub_token"));
  return expect
    .poll(
      async () => {
        const response = await page.request.get(`/api/v1/devices/${id}/latest`, {
          headers: { Authorization: `Bearer ${token}` },
        });
        const items = (await response.json()).items as Array<{
          point_code: string;
          value: number;
        }>;
        return items.find((item) => item.point_code === point)?.value ?? null;
      },
      { timeout: 30_000 },
    )
    .toBe(23.5)
    .then(() => 23.5);
}

test.describe("P5 multi-protocol live", () => {
  test.skip(!LIVE, "P5 acceptance is opt-in; set INDUHUB_LIVE_E2E=1.");

  test("Modbus TCP reads a register and writes telemetry", async ({ page }) => {
    test.setTimeout(180_000);
    await login(page);
    const suffix = String(Date.now()).slice(-6);
    const deviceCode = `P5-MODBUS-${suffix}`;

    await page.goto("/collectors");
    await page.getByTestId("collector-create-open").click();
    const dialog = page.getByTestId("collector-create-dialog");
    await chooseProtocol(page, "Modbus TCP");
    await dialog.getByTestId("collector-name").fill(`P5 Modbus ${suffix}`);
    await dialog.getByTestId("collector-device-code").fill(deviceCode);
    await dialog.getByTestId("collector-host").fill(MOCK_HOST);
    await fillNumber(page, "collector-port", MODBUS_PORT);
    await dialog.getByTestId("collector-create-submit").click();
    await expect(dialog).toBeHidden();

    const row = page.getByTestId("collector-row").filter({ hasText: `P5 Modbus ${suffix}` });
    await expect(row).toBeVisible();
    await row.getByTestId("collector-tags").click();

    await page.getByTestId("tag-add-open").click();
    const tagDialog = page.getByTestId("tag-dialog");
    await tagDialog.getByTestId("tag-name").fill("T01");
    await tagDialog.getByTestId("tag-address").fill("HR:0");
    await tagDialog.getByTestId("tag-data-type").click();
    await page.locator(".el-select-dropdown__item:visible", { hasText: "uint16" }).click();
    await fillNumber(page, "tag-scale", "0.1");
    await tagDialog.getByTestId("tag-save").click();
    await expect(tagDialog).toBeHidden();

    await page.getByTestId("collector-deploy").click();
    const deployPreview = page.getByTestId("collector-deploy-preview");
    await expect(deployPreview).toBeVisible();
    await page.getByTestId("collector-deploy-confirm").click();
    await expect(deployPreview).toBeHidden();
    await expect(page.locator(".detail-meta")).toContainText("v1");
    const id = await deviceId(page, deviceCode);
    await latest(page, id, "T01");
  });

  test("HTTP Pull maps JSON paths and writes telemetry", async ({ page }) => {
    test.setTimeout(180_000);
    await login(page);
    const suffix = String(Date.now()).slice(-6);
    const deviceCode = `P5-HTTP-${suffix}`;

    await page.goto("/collectors");
    await page.getByTestId("collector-create-open").click();
    const dialog = page.getByTestId("collector-create-dialog");
    await chooseProtocol(page, "HTTP Pull");
    await dialog.getByTestId("collector-name").fill(`P5 HTTP ${suffix}`);
    await dialog.getByTestId("collector-device-code").fill(deviceCode);
    await dialog
      .getByTestId("collector-url")
      .fill(`http://${MOCK_HOST}:${HTTP_PORT}/measurements`);
    await dialog.getByTestId("collector-create-submit").click();
    await expect(dialog).toBeHidden();

    const row = page.getByTestId("collector-row").filter({ hasText: `P5 HTTP ${suffix}` });
    await expect(row).toBeVisible();
    await row.getByTestId("collector-tags").click();

    await page.getByTestId("tag-add-open").click();
    const tagDialog = page.getByTestId("tag-dialog");
    await tagDialog.getByTestId("tag-name").fill("temperature");
    await tagDialog.getByTestId("tag-address").fill("temperature");
    await tagDialog.getByTestId("tag-save").click();
    await expect(tagDialog).toBeHidden();

    await page.getByTestId("collector-deploy").click();
    const deployPreview = page.getByTestId("collector-deploy-preview");
    await expect(deployPreview).toBeVisible();
    await page.getByTestId("collector-deploy-confirm").click();
    await expect(deployPreview).toBeHidden();
    await expect(page.locator(".detail-meta")).toContainText("v1");
    const id = await deviceId(page, deviceCode);
    await latest(page, id, "temperature");
  });
});
