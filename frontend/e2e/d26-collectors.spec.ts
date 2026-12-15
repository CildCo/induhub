import { expect, test, type Page } from "@playwright/test";

/** Live P4 acceptance for the collector console and S7 deployment. */

const LIVE = process.env.INDUHUB_LIVE_E2E === "1";
const ADMIN_USER = process.env.INDUHUB_ADMIN_USER ?? "admin";
const ADMIN_PASSWORD = process.env.INDUHUB_ADMIN_PASSWORD ?? "admin123";

async function login(page: Page) {
  await page.goto("/login");
  await page.evaluate(() => localStorage.clear());
  await page.reload();
  await page.getByPlaceholder("用户名").fill(ADMIN_USER);
  await page.getByPlaceholder("密码").fill(ADMIN_PASSWORD);
  await page.getByRole("button", { name: "登录" }).click();
  await expect(page.getByTestId("rail")).toBeVisible();
}

test.describe("P4 collectors live", () => {
  test.skip(!LIVE, "Collector acceptance is opt-in; set INDUHUB_LIVE_E2E=1.");

  test("create an S7 source, add a tag, deploy and create an external collector", async ({
    page,
  }) => {
    test.setTimeout(180_000);
    await login(page);
    const suffix = String(Date.now()).slice(-6);
    const deviceCode = `E2E-COL-${suffix}`;

    await page.goto("/collectors");
    await expect(page.getByRole("heading", { name: "数据采集", level: 1 })).toBeVisible();

    await page.getByTestId("collector-create-open").click();
    const dialog = page.getByTestId("collector-create-dialog");
    await dialog.getByTestId("collector-name").fill(`E2E PLC ${suffix}`);
    await dialog.getByTestId("collector-device-code").fill(deviceCode);
    await dialog.getByTestId("collector-ip").fill("127.0.0.1");
    await dialog.getByTestId("collector-create-submit").click();
    await expect(dialog).toBeHidden();

    const row = page.getByTestId("collector-row").filter({ hasText: `E2E PLC ${suffix}` });
    await expect(row).toBeVisible();
    await row.getByTestId("collector-tags").click();

    await page.getByTestId("tag-add-open").click();
    const tagDialog = page.getByTestId("tag-dialog");
    await tagDialog.getByTestId("tag-name").fill("T01");
    await tagDialog.getByTestId("tag-address").fill("DB1.DBD0");
    await tagDialog.getByTestId("tag-save").click();
    await expect(tagDialog).toBeHidden();
    await expect(page.getByTestId("tag-row").filter({ hasText: "T01" })).toBeVisible();

    await page.getByTestId("collector-deploy").click();
    const deployPreview = page.getByTestId("collector-deploy-preview");
    await expect(deployPreview).toBeVisible();
    await page.getByTestId("collector-deploy-confirm").click();
    await expect(deployPreview).toBeHidden();
    await expect(page.locator(".detail-meta")).toContainText("v1");

    await page.getByTestId("collector-flow-open").click();
    const flowDialog = page.getByTestId("collector-flow-dialog");
    await expect(flowDialog).toBeVisible();
    await expect(page.getByTestId("flow-graph")).toBeVisible();
    await expect(page.getByTestId("flow-graph")).toContainText("s7 endpoint");
    await expect(page.getByTestId("flow-graph")).toContainText("s7 in");
    const flowNode = flowDialog
      .locator(".flow-node")
      .filter({ hasText: "s7 in" })
      .first();
    await expect(flowNode).toBeVisible();
    await flowNode.click();
    await expect(page.getByTestId("flow-inspector")).toContainText("s7 in");
    await flowDialog.getByRole("button", { name: "关闭" }).click();
    await expect(flowDialog).toBeHidden();

    await page.goto("/collectors");
    await expect(page.getByTestId("collector-row").filter({ hasText: deviceCode })).toBeVisible();
    await page.getByRole("tab", { name: "外部采集器" }).click();

    await page.getByTestId("external-create-open").click();
    const externalDialog = page.getByTestId("external-create-dialog");
    await externalDialog.getByTestId("external-code").fill(`edge-${suffix}`);
    await externalDialog.getByTestId("external-name").fill(`E2E 采集器 ${suffix}`);
    await externalDialog.getByTestId("external-create-submit").click();
    await expect(page.getByTestId("external-secret-dialog")).toBeVisible();
    await expect(page.getByTestId("external-secret")).not.toBeEmpty();
    await page.getByTestId("external-secret-saved").click();
    await expect(
      page.getByTestId("external-row").filter({ hasText: `edge-${suffix}` }),
    ).toBeVisible();
  });
});
