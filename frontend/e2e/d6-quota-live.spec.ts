import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

/**
 * Live quota acceptance against a real deployment.
 *
 *   INDUHUB_LIVE_E2E=1 INDUHUB_WEB_URL=https://<host> \
 *   INDUHUB_ADMIN_USER=admin INDUHUB_ADMIN_PASSWORD=<secret> \
 *   INDUHUB_PLATFORM_USER=<platform> INDUHUB_PLATFORM_PASSWORD=<secret> \
 *   npx playwright test e2e/d6-quota-live.spec.ts
 *
 * The platform part is optional: without platform credentials the spec still
 * verifies the tenant quota page, and reports the skipped mutation.
 */

const LIVE = process.env.INDUHUB_LIVE_E2E === "1";
const ADMIN_USER = process.env.INDUHUB_ADMIN_USER ?? "admin";
const ADMIN_PASSWORD = process.env.INDUHUB_ADMIN_PASSWORD ?? "admin123";
const PLATFORM_USER = process.env.INDUHUB_PLATFORM_USER ?? "";
const PLATFORM_PASSWORD = process.env.INDUHUB_PLATFORM_PASSWORD ?? "";

async function login(page: Page): Promise<void> {
  await page.goto("/login");
  await page.getByPlaceholder("用户名").fill(ADMIN_USER);
  await page.getByPlaceholder("密码").fill(ADMIN_PASSWORD);
  await page.getByRole("button", { name: "登录" }).click();
  await expect(page).toHaveURL(/\/overview/);
}

async function token(
  request: APIRequestContext,
  username: string,
  password: string,
): Promise<string> {
  const response = await request.post("/api/v1/auth/login", {
    data: { username, password },
  });
  if (!response.ok()) {
    throw new Error(`login failed for ${username}: HTTP ${response.status()}`);
  }
  return (await response.json()).access_token as string;
}

test.describe("quota live acceptance", () => {
  test.skip(!LIVE, "Live quota acceptance is opt-in; set INDUHUB_LIVE_E2E=1.");

  test("tenant quota page renders and platform limits round-trip", async ({
    page,
    request,
  }) => {
    await login(page);
    await page.goto("/system/quota");
    await expect(page).toHaveURL(/\/admin\/quota$/);
    await expect(
      page.getByRole("heading", { name: "配额与用量", level: 1 }),
    ).toBeVisible();
    for (const key of [
      "devices",
      "users",
      "dashboards",
      "readings_today",
    ]) {
      await expect(page.getByTestId(`quota-row-${key}`)).toBeVisible();
    }

    if (!PLATFORM_USER || !PLATFORM_PASSWORD) {
      test.info().annotations.push({
        type: "skip-platform",
        description: "INDUHUB_PLATFORM_USER/PASSWORD not set",
      });
      return;
    }

    const platform = await token(request, PLATFORM_USER, PLATFORM_PASSWORD);
    const headers = { Authorization: `Bearer ${platform}` };
    const tenants = await request.get("/api/v1/tenants", { headers });
    expect(tenants.ok()).toBeTruthy();
    const tenantId = (await tenants.json()).items[0].id as number;

    const before = await request.get(
      `/api/v1/platform/tenants/${tenantId}/quota`,
      { headers },
    );
    expect(before.ok()).toBeTruthy();
    const original = await before.json();

    const update = await request.put(
      `/api/v1/platform/tenants/${tenantId}/quota`,
      { headers, data: { ...original, max_devices: 7 } },
    );
    expect(update.ok()).toBeTruthy();

    await page.reload();
    await expect(page.getByTestId("quota-row-devices")).toContainText("7");

    const restore = await request.put(
      `/api/v1/platform/tenants/${tenantId}/quota`,
      { headers, data: original },
    );
    expect(restore.ok()).toBeTruthy();
  });
});
