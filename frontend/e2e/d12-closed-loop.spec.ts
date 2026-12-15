import { openDeviceTab } from "./deviceTabs";
import { expect, test, type Page } from "@playwright/test";

/**
 * Live P2 acceptance: product/device/point/credential, telemetry ingest,
 * device timeline, rule, alarm action — configuration through the console,
 * data-plane ingest through HTTP, verification back in the console.
 */

const LIVE = process.env.INDUHUB_LIVE_E2E === "1";
const ADMIN_USER = process.env.INDUHUB_ADMIN_USER ?? "admin";
const ADMIN_PASSWORD = process.env.INDUHUB_ADMIN_PASSWORD ?? "admin123";
const PRODUCT_CODE = "E2E-ACCEPT-P";
const DEVICE_CODE = "E2E-FLOW-D";

async function login(page: Page) {
  await page.goto("/login");
  await page.evaluate(() => localStorage.clear());
  await page.reload();
  await page.getByPlaceholder("用户名").fill(ADMIN_USER);
  await page.getByPlaceholder("密码").fill(ADMIN_PASSWORD);
  await page.getByRole("button", { name: "登录" }).click();
  await expect(page.getByTestId("rail")).toBeVisible();
}

async function ensureDevice(page: Page): Promise<number> {
  await page.goto("/devices");
  await page.waitForTimeout(1200);
  const existing = page.getByTestId("device-row").filter({ hasText: DEVICE_CODE });
  if ((await existing.count()) === 0) {
    await page.getByRole("button", { name: "注册设备" }).click();
    const dialog = page.getByRole("dialog").filter({ hasText: "注册设备" });
    await dialog.getByPlaceholder("编码").fill(DEVICE_CODE);
    await dialog.getByPlaceholder("名称").fill("E2E 数据流设备");
    await dialog.locator(".el-select").nth(0).click();
    await page.locator(".el-select-dropdown__item:visible", { hasText: "E2E 验收产品" }).first().click();
    await dialog.locator(".el-select").nth(1).click();
    await page.locator(".el-select-dropdown__item:visible", { hasText: "E2E 站点 A" }).first().click();
    await dialog.getByRole("button", { name: "保存" }).click();
  }
  await existing.getByRole("link").first().click();
  await expect(page.getByRole("heading", { name: "设备详情", level: 1 })).toBeVisible();
  const match = page.url().match(/\/devices\/(\d+)/);
  if (!match) throw new Error(`device id not in URL: ${page.url()}`);
  return Number(match[1]);
}

async function ensurePoint(page: Page) {
  await openDeviceTab(page, "遥测");
  if ((await page.getByTestId("telemetry-point-select").count()) > 0) {
    const text = await page.getByTestId("telemetry-point-select").innerText();
    if (text.includes("T01")) return;
  }
  await page.getByTestId("open-add-point").click();
  const dialog = page.getByRole("dialog").filter({ hasText: "添加测点" });
  await dialog.getByLabel("编码").fill("T01");
  await dialog.getByLabel("名称").fill("温度");
  await dialog.getByRole("button", { name: "保存" }).click();
  await expect(page.getByTestId("telemetry-point-select")).toContainText("T01");
}

async function ensureCredential(page: Page): Promise<string> {
  await openDeviceTab(page, "凭证");
  const rows = page.getByTestId("credential-row");
  if ((await rows.count()) > 0) {
    // A previous run's secret cannot be shown again; ingest verification can
    // still use the latest reading, so create a fresh one only when the tab is empty.
  }
  await page.getByTestId("open-create-credential").click();
  const dialog = page.getByRole("dialog").filter({ hasText: "签发凭据" });
  await dialog.getByLabel("名称").fill("e2e-flow");
  await dialog.getByRole("button", { name: "签发" }).click();
  const secret = await page.getByTestId("credential-secret").innerText();
  await page.getByTestId("secret-saved").click();
  return secret.trim();
}

test.describe("closed-loop acceptance", () => {
  test.skip(!LIVE, "Closed-loop acceptance is opt-in; set INDUHUB_LIVE_E2E=1.");

  test("device telemetry flows into timeline, rules and alarms", async ({ page, request }) => {
    test.setTimeout(240_000);
    await login(page);
    const deviceId = await ensureDevice(page);
    await ensurePoint(page);
    const secret = await ensureCredential(page);

    const ingest = await request.post(`/api/v1/ingest/http/${DEVICE_CODE}`, {
      headers: { "X-Device-Secret": secret },
      data: { ts: new Date().toISOString(), points: { T01: 90 } },
    });
    expect(ingest.ok(), await ingest.text()).toBeTruthy();

    // Telemetry tab renders the ingested value. A full load makes the tab
    // fetch the series for the selected point.
    await page.goto(`/devices/${deviceId}?tab=telemetry`);
    await expect(page.getByTestId("telemetry-stats")).toContainText("个数据点", { timeout: 15_000 });

    // Data-flow tab records the reading.
    await openDeviceTab(page, "数据流");
    await expect(page.getByTestId("device-timeline")).toContainText("T01");
    await expect(page.getByTestId("device-timeline")).toContainText("遥测");

    // Create a rule through the builder.
    const ruleName = `E2E-FLOW-RULE-${Date.now()}`;
    await page.goto("/system/rules");
    await page.getByTestId("rule-open-create").click();
    const builder = page.getByTestId("rule-builder-dialog");
    await builder.getByLabel("名称").fill(ruleName);
    await builder.getByLabel("测点编码（可选）").fill("T01");
    await builder.locator("label.field").filter({ hasText: "严重级别" }).locator(".el-select").click();
    await page.keyboard.press("End");
    await page.keyboard.press("Enter");
    await builder.locator("label.field").filter({ hasText: "告警级别" }).locator(".el-select").click();
    await page.keyboard.press("End");
    await page.keyboard.press("Enter");
    await builder.getByLabel("告警消息").fill(`数据流温度 {value} ${ruleName}`);
    await builder.getByRole("button", { name: "保存" }).click();
    await expect(builder).toBeHidden();

    const second = await request.post(`/api/v1/ingest/http/${DEVICE_CODE}`, {
      headers: { "X-Device-Secret": secret },
      data: { ts: new Date().toISOString(), points: { T01: 95 } },
    });
    expect(second.ok(), await second.text()).toBeTruthy();

    // Alarm appears and can be acknowledged and resolved.
    await page.goto("/alarms");
    const alarmRow = page.getByTestId("alarm-row").filter({ hasText: ruleName }).first();
    await expect(alarmRow).toBeVisible();
    await alarmRow.getByTestId("alarm-detail").click();
    const drawer = page.getByTestId("alarm-detail-drawer");
    await expect(drawer).toBeVisible();
    await page.getByTestId("alarm-detail-ack").click();
    await page
      .getByRole("dialog")
      .filter({ hasText: "确认告警" })
      .getByRole("button", { name: "确认", exact: true })
      .click();
    await expect(drawer).toContainText("已确认");
    await page.getByTestId("alarm-detail-resolve").click();
    await page
      .getByRole("dialog")
      .filter({ hasText: "解决告警" })
      .getByRole("button", { name: "解决", exact: true })
      .click();
    await expect(drawer).toContainText("已解决");

    // Timeline now contains the alarm hop.
    await page.goto(`/devices/${deviceId}?tab=timeline`);
    await expect(page.getByTestId("device-timeline")).toContainText("告警");

    // Every audited mutation carries a trace id that can be copied.
    await page.goto("/system/audit");
    await expect(
      page.getByRole("columnheader", { name: "Trace ID" }),
    ).toBeVisible();
    await expect(page.locator(".trace-copy").first()).toHaveText(/^[0-9a-f]{32}$/);
  });
});
