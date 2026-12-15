import { openDeviceTab } from "./deviceTabs";
import { expect, test, type Page } from "@playwright/test";

/**
 * Live notification loop: create a webhook channel, test it, create a rule
 * with a notify action, ingest a triggering reading, then verify the alarm
 * drawer shows a sent delivery.
 */

const LIVE = process.env.INDUHUB_LIVE_E2E === "1";
const ADMIN_USER = process.env.INDUHUB_ADMIN_USER ?? "admin";
const ADMIN_PASSWORD = process.env.INDUHUB_ADMIN_PASSWORD ?? "admin123";
const DEVICE_CODE = "E2E-FLOW-D";
const CHANNEL_NAME = "E2E-WEBHOOK";

async function login(page: Page) {
  await page.goto("/login");
  await page.evaluate(() => localStorage.clear());
  await page.reload();
  await page.getByPlaceholder("用户名").fill(ADMIN_USER);
  await page.getByPlaceholder("密码").fill(ADMIN_PASSWORD);
  await page.getByRole("button", { name: "登录" }).click();
  await expect(page.getByTestId("rail")).toBeVisible();
}

async function newCredential(page: Page): Promise<string> {
  await page.goto("/devices");
  await page.waitForTimeout(1200);
  const row = page.getByTestId("device-row").filter({ hasText: DEVICE_CODE });
  await row.getByRole("link").first().click();
  await openDeviceTab(page, "凭证");
  await page.getByTestId("open-create-credential").click();
  const dialog = page.getByRole("dialog").filter({ hasText: "签发凭据" });
  await dialog.getByLabel("名称").fill(`notify-${Date.now()}`);
  await dialog.getByRole("button", { name: "签发" }).click();
  const secret = await page.getByTestId("credential-secret").innerText();
  await page.getByTestId("secret-saved").click();
  return secret.trim();
}

test.describe("notification closed loop", () => {
  test.skip(!LIVE, "Notification acceptance is opt-in; set INDUHUB_LIVE_E2E=1.");

  test("webhook channel, notify rule and delivery are visible", async ({ page, request }) => {
    test.setTimeout(240_000);
    await login(page);

    // Create the channel through the console.
    await page.goto("/system/channels");
    const existing = page.getByTestId("channel-row").filter({ hasText: CHANNEL_NAME });
    if ((await existing.count()) === 0) {
      await page.getByTestId("channel-open-create").click();
      const dialog = page.getByTestId("channel-form-dialog");
      await dialog.getByLabel("名称").fill(CHANNEL_NAME);
      await dialog.getByLabel("Webhook URL").fill("https://httpbin.org/post");
      await dialog.getByTestId("channel-save").click();
    }
    const channelRow = page.getByTestId("channel-row").filter({ hasText: CHANNEL_NAME }).first();
    await expect(channelRow).toBeVisible();
    await channelRow.getByTestId("channel-test").click();
    await expect(page.getByTestId("channel-test-result")).toContainText(/成功|已发送|投递/);

    const secret = await newCredential(page);

    // Rule with a notify action on the same point.
    const ruleName = `E2E-NOTIFY-${Date.now()}`;
    await page.goto("/system/rules");
    await page.getByTestId("rule-open-create").click();
    const builder = page.getByTestId("rule-builder-dialog");
    await builder.getByLabel("名称").fill(ruleName);
    await builder.getByLabel("测点编码（可选）").fill("T01");
    await builder.getByLabel("告警消息").fill(`通知告警 {value} ${ruleName}`);
    await builder.getByTestId("rule-add-notify").click();
    const notifyRow = builder.getByTestId("rule-notify-row").first();
    await notifyRow.locator(".el-select").click();
    await page.locator(".el-select-dropdown__item:visible", { hasText: CHANNEL_NAME }).first().click();
    await page.keyboard.press("Escape");
    await builder.getByRole("button", { name: "保存" }).click();
    await expect(builder).toBeHidden();

    const ingest = await request.post(`/api/v1/ingest/http/${DEVICE_CODE}`, {
      headers: { "X-Device-Secret": secret },
      data: { ts: new Date().toISOString(), points: { T01: 97 } },
    });
    expect(ingest.ok(), await ingest.text()).toBeTruthy();

    await page.goto("/alarms");
    const alarmRow = page.getByTestId("alarm-row").filter({ hasText: ruleName }).first();
    await expect(alarmRow).toBeVisible({ timeout: 15_000 });
    await alarmRow.getByTestId("alarm-detail").click();
    const drawer = page.getByTestId("alarm-detail-drawer");
    await expect(drawer).toBeVisible();
    await expect(drawer).toContainText("通知投递");
    await expect(drawer.getByText("已发送").first()).toBeVisible({ timeout: 30_000 });
    await expect(drawer).toContainText(CHANNEL_NAME);
  });
});
