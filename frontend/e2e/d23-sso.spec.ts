import { expect, test, type Page } from "@playwright/test";

/**
 * D23 SSO/OIDC frontend, with a mocked control plane.
 *
 * Covers: the login screen listing an enabled provider and resolving its
 * authorization URL, the `/sso/callback` fragment consuming the token and
 * honouring `next`, and the tenant admin console creating a provider and
 * editing it without overwriting the stored client secret.
 */

const ME = {
  id: 1,
  username: "sso-admin",
  email: null,
  status: "active",
  tenant_id: 1,
  tenant_code: "acme",
  tenant_name: "Acme",
  is_platform_admin: false,
  permissions: [
    "overview.overview.read",
    "iam.user.read",
    "iam.user.write",
  ],
  scope: {
    site_ids: null,
    asset_ids: null,
    device_ids: null,
    group_ids: null,
  },
};

const PROVIDER = {
  id: 1,
  code: "corp-oidc",
  name: "企业 SSO",
  issuer: "https://idp.example.com",
  client_id: "induhub-web",
  scopes: "openid email profile",
  default_role_code: "viewer",
  auto_create_users: true,
  enabled: true,
  has_client_secret: true,
  created_at: "2026-11-26T08:00:00Z",
  updated_at: "2026-11-26T08:00:00Z",
};

interface CapturedRequest {
  method: string;
  path: string;
  body: unknown;
  authorization: string | undefined;
}

async function mockApi(
  page: Page,
  options: { authenticated?: boolean } = {},
): Promise<{ requests: CapturedRequest[] }> {
  const requests: CapturedRequest[] = [];

  if (options.authenticated) {
    await page.addInitScript(() => {
      localStorage.setItem("induhub_token", "e2e-mock-token");
    });
  }

  await page.route("**/api/v1/**", (route) => {
    const request = route.request();
    const method = request.method();
    const path = new URL(request.url()).pathname;
    let body: unknown = null;
    if (method === "POST" || method === "PUT" || method === "PATCH") {
      try {
        body = request.postDataJSON();
      } catch {
        body = null;
      }
    }
    requests.push({
      method,
      path,
      body,
      authorization: request.headers()["authorization"],
    });

    const json = (status: number, payload: unknown) =>
      route.fulfill({
        status,
        contentType: "application/json",
        body: JSON.stringify(payload),
      });

    if (path === "/api/v1/me" && method === "GET") {
      return json(200, ME);
    }
    if (
      path === "/api/v1/auth/sso/providers" &&
      method === "GET"
    ) {
      return json(200, {
        items: [
          { id: PROVIDER.id, code: PROVIDER.code, name: PROVIDER.name },
        ],
      });
    }
    if (
      path === `/api/v1/auth/sso/${PROVIDER.id}/login` &&
      method === "GET"
    ) {
      return json(200, {
        authorization_url: "/mock-idp?state=e2e-state",
      });
    }
    if (path === "/api/v1/sso/providers" && method === "GET") {
      return json(200, { items: [PROVIDER] });
    }
    if (path === "/api/v1/sso/providers" && method === "POST") {
      const payload = (body ?? {}) as Partial<typeof PROVIDER>;
      return json(201, {
        ...PROVIDER,
        id: 2,
        code: payload.code ?? "corp-new",
        name: payload.name ?? "新 SSO",
      });
    }
    if (
      path === `/api/v1/sso/providers/${PROVIDER.id}` &&
      method === "PUT"
    ) {
      const payload = (body ?? {}) as Partial<typeof PROVIDER>;
      return json(200, {
        ...PROVIDER,
        name: payload.name ?? PROVIDER.name,
        updated_at: "2026-11-26T09:00:00Z",
      });
    }

    return json(200, { items: [] });
  });

  return { requests };
}

test("login page lists the provider and requests its authorization URL", async ({
  page,
}) => {
  const mock = await mockApi(page);
  await page.route("**/mock-idp*", (route) =>
    route.fulfill({
      status: 200,
      contentType: "text/html",
      body: "<!doctype html><html><body>Mock IdP</body></html>",
    }),
  );

  await page.goto("/login");
  const provider = page.getByTestId(`sso-provider-${PROVIDER.code}`);
  await expect(provider).toBeVisible();
  await expect(provider).toHaveText(PROVIDER.name);
  await expect(page.getByText("或使用单点登录")).toBeVisible();

  const loginRequest = page.waitForRequest(
    (request) =>
      request.method() === "GET" &&
      new URL(request.url()).pathname ===
        `/api/v1/auth/sso/${PROVIDER.id}/login`,
  );
  await provider.click();
  const request = await loginRequest;

  expect(new URL(request.url()).searchParams.get("next")).toBe("/overview");
  await expect(page).toHaveURL(/\/mock-idp\?state=e2e-state/);
  expect(
    mock.requests.some(
      (item) =>
        item.path === `/api/v1/auth/sso/${PROVIDER.id}/login` &&
        item.method === "GET",
    ),
  ).toBe(true);
});

test("callback stores the token, calls me and redirects to next", async ({
  page,
}) => {
  await mockApi(page);

  const meRequest = page.waitForRequest(
    (request) =>
      request.method() === "GET" &&
      new URL(request.url()).pathname === "/api/v1/me",
  );

  await page.goto("/sso/callback#token=sso-callback-token&next=/forbidden");
  const request = await meRequest;
  expect(request.headers()["authorization"]).toBe(
    "Bearer sso-callback-token",
  );

  await page.waitForURL("**/forbidden");
  expect(new URL(page.url()).pathname).toBe("/forbidden");
  const stored = await page.evaluate(() =>
    localStorage.getItem("induhub_token"),
  );
  expect(stored).toBe("sso-callback-token");
  expect(page.url()).not.toContain("#token");
});

test("admin creates a provider with every create field", async ({ page }) => {
  const mock = await mockApi(page, { authenticated: true });
  await page.goto("/system/sso");

  await expect(page.getByTestId("sso-provider-row")).toHaveCount(1);
  await page.getByTestId("sso-open-create").click();

  const dialog = page.getByTestId("sso-dialog");
  await expect(dialog).toBeVisible();
  await dialog.getByTestId("sso-code-input").fill("corp-new");
  await dialog.getByTestId("sso-name-input").fill("新 SSO");
  await dialog
    .getByTestId("sso-issuer-input")
    .fill("https://idp2.example.com");
  await dialog.getByTestId("sso-client-id-input").fill("induhub-web-2");
  await dialog.getByTestId("sso-client-secret-input").fill("top-secret");
  await dialog.getByTestId("sso-scopes-input").fill("openid email profile");
  await dialog.getByTestId("sso-default-role-input").fill("viewer");

  const createRequest = page.waitForRequest(
    (request) =>
      request.method() === "POST" &&
      new URL(request.url()).pathname === "/api/v1/sso/providers",
  );
  await dialog.getByTestId("sso-submit").click();
  const request = await createRequest;

  expect(request.postDataJSON()).toEqual({
    code: "corp-new",
    name: "新 SSO",
    issuer: "https://idp2.example.com",
    client_id: "induhub-web-2",
    client_secret: "top-secret",
    scopes: "openid email profile",
    default_role_code: "viewer",
    auto_create_users: true,
    enabled: true,
  });

  await expect(page.getByTestId("sso-action-message")).toContainText(
    "已创建 SSO 提供方",
  );
  expect(
    mock.requests.some(
      (item) =>
        item.method === "POST" && item.path === "/api/v1/sso/providers",
    ),
  ).toBe(true);
});

test("edit leaves the client secret blank and omits it from the update", async ({
  page,
}) => {
  await mockApi(page, { authenticated: true });
  await page.goto("/system/sso");

  await expect(page.getByTestId("sso-provider-row")).toHaveCount(1);
  await page.getByTestId("sso-edit").click();

  const dialog = page.getByTestId("sso-dialog");
  await expect(dialog).toBeVisible();
  await expect(dialog.getByTestId("sso-code-input")).toHaveValue(
    PROVIDER.code,
  );
  await expect(dialog.getByTestId("sso-client-secret-input")).toHaveValue("");
  await dialog.getByTestId("sso-name-input").fill("企业 SSO 更新");

  const updateRequest = page.waitForRequest(
    (request) =>
      request.method() === "PUT" &&
      new URL(request.url()).pathname ===
        `/api/v1/sso/providers/${PROVIDER.id}`,
  );
  await dialog.getByTestId("sso-submit").click();
  const request = await updateRequest;
  const body = request.postDataJSON() as Record<string, unknown>;

  expect(body).toMatchObject({
    code: PROVIDER.code,
    name: "企业 SSO 更新",
    issuer: PROVIDER.issuer,
    client_id: PROVIDER.client_id,
    scopes: PROVIDER.scopes,
    default_role_code: PROVIDER.default_role_code,
    auto_create_users: true,
    enabled: true,
  });
  expect(body).not.toHaveProperty("client_secret");

  await expect(page.getByTestId("sso-action-message")).toContainText(
    "已更新 SSO 提供方",
  );
});
