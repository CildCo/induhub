import { execFileSync } from "node:child_process";
import path from "node:path";
import { openDeviceTab } from "./deviceTabs";
import { expect, test, type Page } from "@playwright/test";

/**
 * Live command/shadow closed loop. Configuration and UI actions happen in the
 * console; MQTT messages come from scripts/mqtt_device_action.py, acting as
 * the device (data plane only).
 */

async function shadowJsonEditor(page: Page) {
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

const LIVE = process.env.INDUHUB_LIVE_E2E === "1";
const ADMIN_USER = process.env.INDUHUB_ADMIN_USER ?? "admin";
const ADMIN_PASSWORD = process.env.INDUHUB_ADMIN_PASSWORD ?? "admin123";
const DEVICE_CODE = "E2E-FLOW-D";
const PRODUCT_NAME = "E2E 验收产品";
const PYTHON = path.resolve(process.cwd(), "../backend/.venv/Scripts/python");
const SCRIPT = path.resolve(process.cwd(), "../scripts/mqtt_device_action.py");
const MQTT_HOST = process.env.INDUHUB_E2E_MQTT_HOST ?? "127.0.0.1";
const MQTT_PORT = process.env.INDUHUB_E2E_MQTT_PORT ?? "18091";

async function login(page: Page) {
  await page.goto("/login");
  await page.evaluate(() => localStorage.clear());
  await page.reload();
  await page.getByPlaceholder("用户名").fill(ADMIN_USER);
  await page.getByPlaceholder("密码").fill(ADMIN_PASSWORD);
  await page.getByRole("button", { name: "登录" }).click();
  await expect(page.getByTestId("rail")).toBeVisible();
}

async function ensureRebootService(page: Page): Promise<string> {
  const suffix = String(Date.now()).slice(-6);
  const serviceName = `重启${suffix}`;
  await page.goto("/products");
  await page.getByRole("link", { name: PRODUCT_NAME, exact: true }).click();
  await page.getByRole("tab", { name: "物模型" }).click();
  const services = page.getByTestId("model-services");
  await services.getByRole("button", { name: "添加服务" }).click();
  const row = services.getByTestId("service-row").last();
  await row.getByTestId("service-key").fill(`reboot${suffix}`);
  await row.getByTestId("service-name").fill(serviceName);
  await page.getByTestId("create-draft").click();
  const draft = page.getByTestId("version-row").filter({ hasText: "草稿" }).first();
  await draft.getByRole("button", { name: "发布" }).click();
  const confirm = page.locator(".el-message-box");
  await confirm.getByRole("button", { name: "发布" }).click();
  await expect(confirm).toBeHidden();
  await page.waitForTimeout(1000);
  return serviceName;
}

async function apiSecret(request: any): Promise<string> {
  const login = await request.post("/api/v1/auth/login", {
    data: { username: ADMIN_USER, password: ADMIN_PASSWORD },
  });
  const token = (await login.json()).access_token as string;
  const headers = { Authorization: `Bearer ${token}` };
  const devices = await request.get("/api/v1/devices?limit=200", { headers });
  const items = (await devices.json()).items as { id: number; code: string }[];
  const device = items.find((item) => item.code === DEVICE_CODE);
  if (!device) throw new Error(`${DEVICE_CODE} not found`);
  const credential = await request.post(
    `/api/v1/devices/${device.id}/credentials`,
    { headers },
  );
  expect(credential.ok()).toBeTruthy();
  return (await credential.json()).secret as string;
}

function publish(args: string[]) {
  execFileSync(PYTHON, [SCRIPT, ...args], {
    cwd: path.resolve(process.cwd(), ".."),
    stdio: "pipe",
    timeout: 30_000,
  });
}

test.describe("command and shadow closed loop", () => {
  test.skip(!LIVE, "Command/shadow acceptance is opt-in; set INDUHUB_LIVE_E2E=1.");

  test("command reply and shadow report update the console", async ({ page, request }) => {
    test.setTimeout(240_000);
    await login(page);
    await ensureRebootService(page);
    const secret = await apiSecret(request);

    await page.goto("/devices");
    await page.waitForTimeout(1200);
    await page.getByTestId("device-row").filter({ hasText: DEVICE_CODE }).getByRole("link").first().click();
    await openDeviceTab(page, "命令");
    const form = page.getByTestId("command-form");
    await form.locator(".el-select").click();
    await page.locator(".el-select-dropdown__item:visible").first().click();
    const createResponse = page.waitForResponse(
      (response) =>
        response.request().method() === "POST" &&
        /\/devices\/\d+\/commands$/.test(new URL(response.url()).pathname),
    );
    await page.getByTestId("submit-command").click();
    const created = await createResponse;
    expect(created.ok(), await created.text()).toBeTruthy();
    const commandId = (await created.json()).command_id as string;
    expect(commandId).toMatch(/^cmd_[0-9a-f]+$/);

    const replyArgs = [
      "reply",
      "--host",
      MQTT_HOST,
      "--port",
      MQTT_PORT,
      "--device",
      DEVICE_CODE,
      "--secret",
      secret,
      "--command-id",
      commandId!,
      "--status",
      "success",
    ];
    // A shared demo broker can drop a one-off client under load; the reply is
    // idempotent, so publish twice with a short gap.
    publish(replyArgs);
    await page.waitForTimeout(500);
    publish(replyArgs);
    await page.reload();
    await openDeviceTab(page, "命令");
    await expect(
      page
        .getByTestId("command-row")
        .filter({ hasText: commandId!.slice(0, 12) })
        .getByTestId("command-status"),
    ).toContainText("成功");

    // Shadow desired from the console, reported from the device.
    await openDeviceTab(page, "影子");
    await expect(page.getByTestId("shadow-meta")).toBeVisible();
    const desiredEditor = await shadowJsonEditor(page);
    await expect(page.getByTestId("save-desired")).toBeEnabled();
    await desiredEditor.fill('{"mode":"auto"}');
    await expect(desiredEditor).toHaveValue('{"mode":"auto"}');
    await page.getByTestId("save-desired").click();
    await page
      .getByRole("dialog")
      .filter({ hasText: "保存期望值" })
      .getByRole("button", { name: "保存", exact: true })
      .click();
    await expect(page.getByTestId("shadow-desired-json")).toContainText("auto");

    publish([
      "shadow",
      "--host",
      MQTT_HOST,
      "--port",
      MQTT_PORT,
      "--device",
      DEVICE_CODE,
      "--secret",
      secret,
      "--reported",
      '{"mode":"auto"}',
    ]);
    await page.goto(page.url().replace(/tab=[^&]+/, "tab=shadow"));
    await expect(page.getByTestId("shadow-reported-json")).toContainText("auto");
    await expect(page.getByTestId("shadow-delta-equal")).toBeVisible();
  });
});
