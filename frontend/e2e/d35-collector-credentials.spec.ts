import { expect, test, type Page } from "@playwright/test";

const NOW = "2026-12-02T08:00:00.000Z";

async function login(page: Page) {
  await page.goto("/login");
  await page.getByPlaceholder("用户名").fill("admin");
  await page.getByPlaceholder("密码").fill("admin123");
  await page.getByRole("button", { name: "登录" }).click();
  await expect(page).toHaveURL(/\/overview/);
}

function instance() {
  return {
    id: 1,
    driver_id: 1,
    site_id: null,
    edge_node_id: null,
    channel_id: null,
    name: "Credential PLC",
    config: { host: "127.0.0.1", port: 502 },
    runtime: "python",
    status: "running",
    device_code: "CRED-PLC",
    collector_token_prefix: "oc_oldprefix",
    deploy_revision: 1,
    deployed_at: NOW,
    last_test_ok: null,
    last_test_error: null,
    last_test_at: null,
    created_at: NOW,
  };
}

test("collector key rotation reveals the new token once", async ({ page }) => {
  await login(page);

  let rotated = false;
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const method = request.method();
    const json = (body: unknown, status = 200) =>
      route.fulfill({ status, json: body });

    if (path === "/api/v1/collector-catalog" && method === "GET")
      return json({ items: [] });
    if (path === "/api/v1/me" && method === "GET")
      return json({
        id: 1,
        username: "admin",
        email: null,
        status: "active",
        tenant_id: 1,
        tenant_code: "default",
        tenant_name: "Default",
        is_platform_admin: false,
        permissions: ["*"],
        scope: {
          site_ids: null,
          asset_ids: null,
          device_ids: null,
          group_ids: null,
        },
      });
    if (path === "/api/v1/drivers" && method === "GET") return json({ items: [] });
    if (path === "/api/v1/driver-channels" && method === "GET")
      return json({ items: [] });
    if (path === "/api/v1/sites" && method === "GET") return json({ items: [] });
    if (path === "/api/v1/driver-instances" && method === "GET")
      return json({ items: [instance()] });
    if (
      path === "/api/v1/driver-instances/1/collector-token/rotate" &&
      method === "POST"
    ) {
      rotated = true;
      return json({
        collector_token: "oc_new_secret_token",
        collector_token_prefix: "oc_newsecr",
        collector_token_rotated_at: NOW,
      });
    }
    return json({ items: [] });
  });

  await page.goto("/collectors");
  await expect(page.getByTestId("collector-row")).toHaveCount(1);
  await page.getByTestId("collector-more").first().click();
  await page.getByTestId("collector-rotate-token").click();
  await page.getByRole("button", { name: "轮换", exact: true }).click();

  const dialog = page.getByTestId("collector-token-dialog");
  await expect(dialog).toBeVisible();
  await expect(dialog.getByTestId("collector-token-value")).toHaveText(
    "oc_new_secret_token",
  );
  expect(rotated).toBe(true);
  await page.getByTestId("collector-token-saved").click();
  await expect(dialog).toHaveCount(0);
});
