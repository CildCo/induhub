import { expect, test, type Page } from "@playwright/test";

/** Live P3 acceptance for rule templates, device packages, bulk import and theme. */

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

test.describe("P3 onboarding live", () => {
  test.skip(!LIVE, "P3 onboarding acceptance is opt-in; set INDUHUB_LIVE_E2E=1.");

  test("rule template, device package, CSV import and theme", async ({ page }) => {
    test.setTimeout(240_000);
    await login(page);
    const suffix = Date.now();

    // Rule template + note.
    const ruleName = `E2E-P3-RULE-${suffix}`;
    await page.goto("/system/rules");
    await page.getByTestId("rule-open-create").click();
    const builder = page.getByTestId("rule-builder-dialog");
    await builder.getByTestId("rule-templates").click();
    await page.getByRole("menuitem", { name: "高温告警" }).click();
    await builder.getByLabel("名称").fill(ruleName);
    await builder.getByTestId("rule-note").fill("E2E P3 备注");
    await builder.getByRole("button", { name: "保存" }).click();
    await expect(builder).toBeHidden();
    const ruleRow = page.getByTestId("rule-row").filter({ hasText: ruleName });
    await expect(ruleRow).toBeVisible();
    await ruleRow.getByTestId("rule-edit").click();
    await expect(page.getByTestId("rule-builder-dialog").getByTestId("rule-note")).toHaveValue(
      "E2E P3 备注",
    );
    await page.getByTestId("rule-builder-dialog").getByRole("button", { name: "取消" }).click();

    // Device package create + install.
    const pkgCode = `E2E-P3-PKG-${suffix}`;
    const productCode = `E2E-P3-P-${suffix}`;
    const deviceCode = `E2E-P3-D-${suffix}`;
    await page.goto("/system/packages");
    await page.getByTestId("package-open-create").click();
    const createDialog = page.getByTestId("package-create-dialog");
    await createDialog.getByLabel("编码").fill(pkgCode);
    await createDialog.getByLabel("名称").fill(`E2E 设备包 ${suffix}`);
    const manifest = {
      product: { code: productCode, name: `E2E 产品 ${suffix}` },
      devices: [{ code: deviceCode, name: `E2E 设备 ${suffix}` }],
      points: [{ code: "T01", name: "温度", data_type: "number", unit: "C" }],
    };
    await createDialog.getByTestId("package-advanced").click();
    await createDialog
      .getByTestId("package-manifest")
      .locator("textarea")
      .fill(JSON.stringify(manifest, null, 2));
    await createDialog.getByTestId("package-create-submit").click();
    const pkgRow = page.getByTestId("package-row").filter({ hasText: pkgCode });
    await expect(pkgRow).toBeVisible();
    await pkgRow.getByTestId("package-install").click();
    const installDialog = page.getByTestId("package-install-dialog");
    await installDialog.getByTestId("package-install-submit").click();
    await expect(installDialog.getByTestId("package-install-result")).toBeVisible();
    await expect(installDialog.getByTestId("package-install-created")).toContainText("1 台");
    await installDialog.getByTestId("package-install-done").click();

    // CSV import: one new device, one duplicate.
    await page.goto("/devices");
    await page.getByTestId("device-import-open").click();
    const importDialog = page.getByTestId("device-import-dialog");
    const csv = `code,name,product_code\nE2E-P3-IMP-${suffix},E2E 导入设备,${productCode}\nE2E-P3-D-${suffix},重复设备,${productCode}\n`;
    await importDialog.getByTestId("device-import-file").setInputFiles({
      name: "devices.csv",
      mimeType: "text/csv",
      buffer: Buffer.from(csv, "utf-8"),
    });
    await expect(importDialog.getByTestId("device-import-preview")).toBeVisible();
    await importDialog.getByTestId("device-import-submit").click();
    await expect(importDialog.getByTestId("device-import-results")).toBeVisible();
    await expect(importDialog.getByTestId("device-import-summary")).toContainText("创建 1");
    await expect(importDialog.getByTestId("device-import-summary")).toContainText("失败 1");

    // Close the import dialog before touching the shell.
    await importDialog.getByRole("button", { name: "关闭" }).click();
    await expect(importDialog).toBeHidden();

    // Appearance persists.
    await page.getByTestId("appearance-toggle").click();
    await page.getByTestId("appearance-theme-control").click();
    await page.reload();
    await expect(page.locator("html")).toHaveClass(/theme-control/);
    await page.getByTestId("appearance-toggle").click();
    await page.getByTestId("appearance-theme-light").click();
  });
});
