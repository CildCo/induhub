import {
  expect,
  test,
  type APIRequestContext,
  type Page,
} from "@playwright/test";

/**
 * First dashboard console slice: navigation, create through the dialog and the
 * resulting card. The deployed backend may predate the dashboard module, so a
 * capability probe installs a contract-faithful in-memory route only when the
 * collection endpoint is absent. The flow and assertions are identical either
 * way, which keeps the slice deterministic.
 */

async function login(page: Page): Promise<void> {
  await page.goto("/login");
  await page.getByPlaceholder("用户名").fill("admin");
  await page.getByPlaceholder("密码").fill("admin123");
  await page.getByRole("button", { name: "登录" }).click();
  await expect(page).toHaveURL(/\/overview/);
}

async function adminToken(request: APIRequestContext): Promise<string> {
  const response = await request.post("/api/v1/auth/login", {
    data: { username: "admin", password: "admin123" },
  });
  expect(response.ok()).toBeTruthy();
  return (await response.json()).access_token as string;
}

/** Status codes a backend without the dashboard module answers with. */
const DASHBOARD_ABSENT = new Set([404, 405, 501]);

async function dashboardsSupported(
  request: APIRequestContext,
): Promise<boolean> {
  const token = await adminToken(request);
  const response = await request.get("/api/v1/dashboards", {
    headers: { Authorization: `Bearer ${token}` },
  });
  return !DASHBOARD_ABSENT.has(response.status());
}

interface MockSummary {
  id: number;
  code: string;
  name: string;
  description: string;
  widget_count: number;
  version: number;
  is_public: boolean;
  is_template: boolean;
  created_at: string;
  updated_at: string;
}

/**
 * In-memory dashboard collection matching the backend list/create contract.
 * Only the collection path is intercepted; everything else falls through.
 */
async function installDashboardMock(page: Page): Promise<void> {
  const store: MockSummary[] = [];
  let nextId = 1;

  await page.route(/\/api\/v1\/dashboards(\?.*)?$/, async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.pathname !== "/api/v1/dashboards") {
      await route.continue();
      return;
    }

    if (request.method() === "GET") {
      const q = (url.searchParams.get("q") ?? "").trim().toLowerCase();
      const current = Number(url.searchParams.get("page") ?? "1") || 1;
      const limit = Number(url.searchParams.get("limit") ?? "20") || 20;
      const filtered = store.filter(
        (item) =>
          !q ||
          item.name.toLowerCase().includes(q) ||
          item.code.toLowerCase().includes(q),
      );
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          items: filtered.slice((current - 1) * limit, current * limit),
          total: filtered.length,
          page: current,
          limit,
        }),
      });
      return;
    }

    if (request.method() === "POST") {
      const payload = JSON.parse(request.postData() ?? "{}") as {
        code?: string;
        name?: string;
        description?: string;
        widgets?: unknown[];
        is_template?: boolean;
      };
      const now = new Date().toISOString();
      const record: MockSummary = {
        id: nextId,
        code: String(payload.code ?? ""),
        name: String(payload.name ?? ""),
        description: String(payload.description ?? ""),
        widget_count: Array.isArray(payload.widgets)
          ? payload.widgets.length
          : 0,
        version: 1,
        is_public: false,
        is_template: Boolean(payload.is_template),
        created_at: now,
        updated_at: now,
      };
      nextId += 1;
      store.unshift(record);
      await route.fulfill({
        status: 201,
        contentType: "application/json",
        body: JSON.stringify({
          ...record,
          layout: { columns: 12, rowHeight: 80, gap: 12 },
          widgets: [],
          variables: [],
          created_by: null,
        }),
      });
      return;
    }

    await route.continue();
  });
}

test("dashboard list creates a dashboard through the dialog", async ({
  page,
  request,
}) => {
  const supported = await dashboardsSupported(request);
  if (!supported) await installDashboardMock(page);

  const suffix = Date.now();
  const code = `e2e-dash-${suffix}`;
  const name = `E2E 看板 ${suffix}`;

  await login(page);

  // The rail exposes 看板 directly after 总览.
  await page
    .getByTestId("rail")
    .getByRole("link", { name: "看板", exact: true })
    .click();
  await expect(page).toHaveURL(/\/dashboards$/);
  await expect(
    page.getByRole("heading", { name: "看板", level: 1 }),
  ).toBeVisible();

  await page.getByTestId("dashboard-create-open").click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText("新建看板", { exact: true })).toBeVisible();

  await dialog.getByTestId("dashboard-name").fill(name);
  await dialog.getByTestId("dashboard-code").fill(code);
  await dialog
    .getByTestId("dashboard-description")
    .fill("E2E 自动化创建的看板");
  await dialog.getByTestId("dashboard-save").click();
  await expect(page.getByRole("dialog")).toHaveCount(0);

  const card = page.getByTestId("dashboard-card").filter({ hasText: code });
  await expect(card).toBeVisible();
  await expect(card.locator(".card-code")).toHaveText(code);
  await expect(card).toContainText(name);
  await expect(card.getByTestId("dashboard-card-widgets")).toHaveText(
    "0 个组件",
  );
  await expect(card.getByTestId("dashboard-card-share")).toHaveCount(0);
});

/**
 * Template slice: a contract-faithful collection that stores full documents so
 * the filter, create, save-as-template and use-template flows can be exercised
 * without touching a live backend.
 */

interface MockDashboard extends MockSummary {
  layout: Record<string, unknown>;
  widgets: unknown[];
  variables: unknown[];
  created_by: number | null;
}

const TEMPLATE_MOCK_IDS = {
  template: 9301,
  board: 9302,
  firstCopy: 9400,
} as const;

async function installTemplateMock(page: Page): Promise<void> {
  const now = new Date().toISOString();
  const layout = { columns: 12, rowHeight: 80, gap: 12 };
  const store: MockDashboard[] = [
    {
      id: TEMPLATE_MOCK_IDS.template,
      code: "e2e-template-src",
      name: "E2E 模板源",
      description: "模板行",
      widget_count: 0,
      version: 2,
      is_public: false,
      is_template: true,
      created_at: now,
      updated_at: now,
      layout,
      widgets: [],
      variables: [],
      created_by: null,
    },
    {
      id: TEMPLATE_MOCK_IDS.board,
      code: "e2e-board-src",
      name: "E2E 普通看板",
      description: "普通看板行",
      widget_count: 0,
      version: 3,
      is_public: false,
      is_template: false,
      created_at: now,
      updated_at: now,
      layout,
      widgets: [],
      variables: [],
      created_by: null,
    },
  ];
  let nextId = TEMPLATE_MOCK_IDS.firstCopy;

  // Item endpoints are registered after the collection route so the more
  // specific patterns are consulted first.
  await page.route(/\/api\/v1\/dashboards(\?.*)?$/, async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.pathname !== "/api/v1/dashboards") {
      await route.continue();
      return;
    }

    if (request.method() === "GET") {
      const q = (url.searchParams.get("q") ?? "").trim().toLowerCase();
      const templateParam = url.searchParams.get("template");
      const current = Number(url.searchParams.get("page") ?? "1") || 1;
      const limit = Number(url.searchParams.get("limit") ?? "20") || 20;
      const filtered = store.filter(
        (item) =>
          (templateParam === null ||
            String(item.is_template) === templateParam) &&
          (!q ||
            item.name.toLowerCase().includes(q) ||
            item.code.toLowerCase().includes(q)),
      );
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          items: filtered.slice((current - 1) * limit, current * limit),
          total: filtered.length,
          page: current,
          limit,
        }),
      });
      return;
    }

    if (request.method() === "POST") {
      const payload = JSON.parse(request.postData() ?? "{}") as {
        code?: string;
        name?: string;
        description?: string;
        layout?: Record<string, unknown>;
        widgets?: unknown[];
        variables?: unknown[];
        is_template?: boolean;
      };
      const record: MockDashboard = {
        id: nextId,
        code: String(payload.code ?? ""),
        name: String(payload.name ?? ""),
        description: String(payload.description ?? ""),
        widget_count: Array.isArray(payload.widgets)
          ? payload.widgets.length
          : 0,
        version: 1,
        is_public: false,
        is_template: Boolean(payload.is_template),
        created_at: now,
        updated_at: now,
        layout: payload.layout ?? layout,
        widgets: payload.widgets ?? [],
        variables: payload.variables ?? [],
        created_by: null,
      };
      nextId += 1;
      store.unshift(record);
      await route.fulfill({
        status: 201,
        contentType: "application/json",
        body: JSON.stringify(record),
      });
      return;
    }

    await route.continue();
  });

  await page.route(
    /\/api\/v1\/dashboards\/\d+(\?.*)?$/,
    async (route) => {
      const request = route.request();
      const url = new URL(request.url());
      const id = Number(url.pathname.split("/").pop());
      const index = store.findIndex((item) => item.id === id);
      if (index < 0) {
        await route.fulfill({
          status: 404,
          contentType: "application/json",
          body: JSON.stringify({ detail: "看板不存在" }),
        });
        return;
      }
      if (request.method() === "GET") {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify(store[index]),
        });
        return;
      }
      if (request.method() === "PUT") {
        const payload = JSON.parse(request.postData() ?? "{}") as Record<
          string,
          unknown
        >;
        const current = store[index];
        const widgets = Array.isArray(payload.widgets)
          ? (payload.widgets as unknown[])
          : current.widgets;
        const next: MockDashboard = {
          ...current,
          ...payload,
          widgets,
          widget_count: widgets.length,
          version: Number(payload.version ?? current.version) + 1,
          updated_at: new Date().toISOString(),
        } as MockDashboard;
        store[index] = next;
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify(next),
        });
        return;
      }
      await route.continue();
    },
  );

  await page.route(
    /\/api\/v1\/dashboards\/\d+\/duplicate(\?.*)?$/,
    async (route) => {
      if (route.request().method() !== "POST") {
        await route.continue();
        return;
      }
      const url = new URL(route.request().url());
      const segments = url.pathname.split("/");
      const sourceId = Number(segments[segments.length - 2]);
      const source = store.find((item) => item.id === sourceId);
      if (!source) {
        await route.fulfill({
          status: 404,
          contentType: "application/json",
          body: JSON.stringify({ detail: "看板不存在" }),
        });
        return;
      }
      const copy: MockDashboard = {
        ...source,
        id: nextId,
        code: `${source.code}-copy`,
        name: `${source.name} 副本`,
        version: 1,
        is_public: false,
        is_template: false,
        created_at: now,
        updated_at: now,
        created_by: null,
      };
      nextId += 1;
      store.unshift(copy);
      await route.fulfill({
        status: 201,
        contentType: "application/json",
        body: JSON.stringify(copy),
      });
    },
  );
}

function dashboardCard(page: Page, code: string) {
  return page.getByTestId("dashboard-card").filter({ hasText: code });
}

test("dashboard template filter tabs reload with the template parameter", async ({
  page,
}) => {
  await installTemplateMock(page);
  await login(page);
  await page.goto("/dashboards");

  const boardCard = dashboardCard(page, "e2e-board-src");
  const templateCard = dashboardCard(page, "e2e-template-src");
  await expect(boardCard).toBeVisible();
  await expect(templateCard).toBeVisible();

  const templatesRequest = page.waitForRequest((request) => {
    if (request.method() !== "GET") return false;
    const url = new URL(request.url());
    return (
      url.pathname === "/api/v1/dashboards" &&
      url.searchParams.get("template") === "true"
    );
  });
  await page.getByTestId("dashboard-filter-templates").click();
  await templatesRequest;
  await expect(templateCard).toBeVisible();
  await expect(boardCard).toHaveCount(0);

  const boardsRequest = page.waitForRequest((request) => {
    if (request.method() !== "GET") return false;
    const url = new URL(request.url());
    return (
      url.pathname === "/api/v1/dashboards" &&
      url.searchParams.get("template") === "false"
    );
  });
  await page.getByTestId("dashboard-filter-boards").click();
  await boardsRequest;
  await expect(boardCard).toBeVisible();
  await expect(templateCard).toHaveCount(0);

  const allRequest = page.waitForRequest((request) => {
    if (request.method() !== "GET") return false;
    const url = new URL(request.url());
    return (
      url.pathname === "/api/v1/dashboards" &&
      !url.searchParams.has("template")
    );
  });
  await page.getByTestId("dashboard-filter-all").click();
  await allRequest;
  await expect(boardCard).toBeVisible();
  await expect(templateCard).toBeVisible();
});

test("dashboard create dialog sends is_template when saved as template", async ({
  page,
}) => {
  await installTemplateMock(page);
  await login(page);
  await page.goto("/dashboards");

  const suffix = Date.now();
  const code = `e2e-template-create-${suffix}`;
  const name = `E2E 模板 ${suffix}`;

  await page.getByTestId("dashboard-create-open").click();
  const dialog = page.getByRole("dialog");
  await dialog.getByTestId("dashboard-name").fill(name);
  await dialog.getByTestId("dashboard-code").fill(code);
  await dialog.getByTestId("dashboard-form-template").click();

  const createRequest = page.waitForRequest((request) => {
    if (request.method() !== "POST") return false;
    const url = new URL(request.url());
    return url.pathname === "/api/v1/dashboards";
  });
  await dialog.getByTestId("dashboard-save").click();
  const request = await createRequest;
  const payload = (request.postDataJSON() ?? {}) as {
    is_template?: boolean;
  };
  expect(payload.is_template).toBe(true);
  await expect(page.getByRole("dialog")).toHaveCount(0);

  const card = dashboardCard(page, code);
  await expect(card).toBeVisible();
  await expect(card.getByTestId("dashboard-card-template")).toHaveText("模板");
});

test("dashboard card saves a board as a template with its version", async ({
  page,
}) => {
  await installTemplateMock(page);
  await login(page);
  await page.goto("/dashboards");

  const card = dashboardCard(page, "e2e-board-src");
  await expect(card).toBeVisible();

  const updateRequest = page.waitForRequest((request) => {
    if (request.method() !== "PUT") return false;
    const url = new URL(request.url());
    return url.pathname === `/api/v1/dashboards/${TEMPLATE_MOCK_IDS.board}`;
  });
  await card.getByTestId("dashboard-more").click();
  await page.locator(".el-dropdown-menu:visible").getByTestId("dashboard-save-template").click();
  const request = await updateRequest;
  const payload = (request.postDataJSON() ?? {}) as {
    version?: number;
    is_template?: boolean;
  };
  expect(payload.version).toBe(3);
  expect(payload.is_template).toBe(true);

  await expect(card.getByTestId("dashboard-card-template")).toHaveText("模板");
});

test("dashboard card duplicates a template and clears the template flag", async ({
  page,
}) => {
  await installTemplateMock(page);
  await login(page);
  await page.goto("/dashboards");

  const card = dashboardCard(page, "e2e-template-src");
  await expect(card).toBeVisible();

  const duplicateRequest = page.waitForRequest((request) => {
    if (request.method() !== "POST") return false;
    const url = new URL(request.url());
    return (
      url.pathname ===
      `/api/v1/dashboards/${TEMPLATE_MOCK_IDS.template}/duplicate`
    );
  });
  const updateRequest = page.waitForRequest((request) => {
    if (request.method() !== "PUT") return false;
    const url = new URL(request.url());
    return url.pathname === `/api/v1/dashboards/${TEMPLATE_MOCK_IDS.firstCopy}`;
  });

  await card.getByTestId("dashboard-more").click();
  await page.locator(".el-dropdown-menu:visible").getByTestId("dashboard-use-template").click();
  await duplicateRequest;
  const request = await updateRequest;
  const payload = (request.postDataJSON() ?? {}) as {
    version?: number;
    is_template?: boolean;
  };
  expect(payload.version).toBe(1);
  expect(payload.is_template).toBe(false);

  // The copy opens in the editor when the route exists.
  await expect(page).toHaveURL(
    new RegExp(`/dashboards/${TEMPLATE_MOCK_IDS.firstCopy}/edit$`),
  );
});

/**
 * Second slice: the editor shell with a deterministic dashboard document.
 * The document endpoint, the save endpoint and the device list are mocked so
 * the flow works against a backend that predates the dashboard module.
 */

const EDITOR_DASHBOARD_ID = 9101;

interface EditorMockOptions {
  /** Device rows returned by the editor's device picker. */
  devices?: Array<Record<string, unknown>>;
}

async function installEditorMock(
  page: Page,
  options: EditorMockOptions = {},
): Promise<void> {
  const base = {
    id: EDITOR_DASHBOARD_ID,
    code: "e2e-grid-editor",
    name: "E2E 网格编辑器",
    description: "editor slice",
    layout: { columns: 12, rowHeight: 80, gap: 12 },
    widgets: [] as unknown[],
    variables: [] as unknown[],
    version: 3,
    is_public: false,
    created_by: null,
    created_at: new Date().toISOString(),
    updated_at: new Date().toISOString(),
  };
  // Keep the last saved document so the preview page (and its kiosk variant)
  // sees the layout settings the editor just wrote.
  let current: Record<string, unknown> = { ...base };

  await page.route(
    new RegExp(`/api/v1/dashboards/${EDITOR_DASHBOARD_ID}(\\?.*)?$`),
    async (route) => {
      const request = route.request();
      if (request.method() === "GET") {
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify(current),
        });
        return;
      }
      if (request.method() === "PUT") {
        const payload = JSON.parse(request.postData() ?? "{}") as Record<
          string,
          unknown
        >;
        current = {
          ...current,
          ...payload,
          version: Number(payload.version ?? base.version) + 1,
          updated_at: new Date().toISOString(),
        };
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify(current),
        });
        return;
      }
      await route.continue();
    },
  );

  await page.route(/\/api\/v1\/devices(\?.*)?$/, async (route) => {
    if (route.request().method() !== "GET") {
      await route.continue();
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ items: options.devices ?? [] }),
    });
  });

  await page.route(/\/api\/v1\/devices\/\d+\/points(\?.*)?$/, async (route) => {
    if (route.request().method() !== "GET") {
      await route.continue();
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ items: [] }),
    });
  });
}

test("dashboard editor adds a widget and saves the versioned document", async ({
  page,
}) => {
  await installEditorMock(page);
  await login(page);

  await page.goto(`/dashboards/${EDITOR_DASHBOARD_ID}/edit`);
  await expect(page.getByTestId("dashboard-editor")).toBeVisible();
  await expect(page.getByTestId("editor-name")).toHaveValue(
    "E2E 网格编辑器",
  );

  const paletteItems = page.locator('[data-testid^="palette-"]');
  await expect(paletteItems).toHaveCount(15);

  await page.getByTestId("palette-timeseries").click();
  const widget = page.getByTestId("canvas-widget");
  await expect(widget).toHaveCount(1);
  await expect(widget).toHaveAttribute("data-widget-type", "timeseries");
  await expect(page.getByTestId("editor-dirty")).toBeVisible();

  await page.getByTestId("prop-title").fill("E2E 趋势");
  await expect(widget).toContainText("E2E 趋势");

  const requestPromise = page.waitForRequest(
    (request) =>
      request.method() === "PUT" &&
      request.url().endsWith(`/api/v1/dashboards/${EDITOR_DASHBOARD_ID}`),
  );
  await page.getByTestId("dashboard-save").click();
  const request = await requestPromise;
  const payload = (request.postDataJSON() ?? {}) as {
    version?: number;
    name?: string;
    layout?: unknown;
    widgets?: Array<{
      type?: string;
      title?: string;
      x?: number;
      y?: number;
      w?: number;
      h?: number;
      config?: Record<string, unknown>;
    }>;
    variables?: unknown[];
  };

  expect(payload.version).toBe(3);
  expect(payload.name).toBe("E2E 网格编辑器");
  expect(payload.layout).toEqual({
    columns: 12,
    rowHeight: 80,
    gap: 12,
    time_window: { range: "24h" },
    theme: "light",
    mode: "grid",
    responsive: true,
  });
  expect(payload.variables).toEqual([]);
  expect(payload.widgets).toHaveLength(1);
  expect(payload.widgets?.[0]).toMatchObject({
    type: "timeseries",
    title: "E2E 趋势",
    x: 0,
    y: 0,
    w: 6,
    h: 4,
  });
  expect(payload.widgets?.[0]?.config).toMatchObject({
    range: "24h",
    agg: "avg",
    live: false,
  });

  await expect(page.getByTestId("editor-saved")).toContainText("已保存");
  await expect(page.getByTestId("editor-dirty")).toHaveCount(0);
});

test("dashboard editor supports undo, redo, copy, paste and duplicate", async ({
  page,
}) => {
  await installEditorMock(page);
  await login(page);

  await page.goto(`/dashboards/${EDITOR_DASHBOARD_ID}/edit`);
  await expect(page.getByTestId("dashboard-editor")).toBeVisible();
  await expect(page.getByTestId("editor-shortcut-hint")).toContainText(
    "Ctrl+Z",
  );

  const widgets = page.getByTestId("canvas-widget");
  await expect(widgets).toHaveCount(0);
  await expect(page.getByTestId("editor-undo")).toBeDisabled();
  await expect(page.getByTestId("editor-redo")).toBeDisabled();

  await page.getByTestId("palette-timeseries").click();
  await expect(widgets).toHaveCount(1);
  await expect(page.getByTestId("editor-dirty")).toBeVisible();
  await expect(page.getByTestId("editor-undo")).toBeEnabled();

  // Toolbar undo removes the added widget and restores the saved state.
  await page.getByTestId("editor-undo").click();
  await expect(widgets).toHaveCount(0);
  await expect(page.getByTestId("editor-dirty")).toHaveCount(0);
  await expect(page.getByTestId("editor-undo")).toBeDisabled();
  await expect(page.getByTestId("editor-redo")).toBeEnabled();

  // Keyboard redo restores it.
  await page.keyboard.press("Control+Shift+z");
  await expect(widgets).toHaveCount(1);
  await expect(page.getByTestId("editor-dirty")).toBeVisible();
  await expect(page.getByTestId("editor-redo")).toBeDisabled();

  // Copy/paste the selected widget, then duplicate the pasted one.
  await page.keyboard.press("Control+c");
  await page.keyboard.press("Control+v");
  await expect(widgets).toHaveCount(2);

  await page.keyboard.press("Control+d");
  await expect(widgets).toHaveCount(3);

  const requestPromise = page.waitForRequest(
    (request) =>
      request.method() === "PUT" &&
      request.url().endsWith(`/api/v1/dashboards/${EDITOR_DASHBOARD_ID}`),
  );
  await page.getByTestId("dashboard-save").click();
  const request = await requestPromise;
  const payload = (request.postDataJSON() ?? {}) as {
    widgets?: Array<{ type?: string }>;
  };
  expect(payload.widgets).toHaveLength(3);
  expect(
    payload.widgets?.every((widget) => widget.type === "timeseries"),
  ).toBe(true);
  await expect(page.getByTestId("editor-saved")).toContainText("已保存");
});

test("dashboard settings save theme, range and free-form mode", async ({
  page,
}) => {
  await installEditorMock(page);
  await login(page);

  await page.goto(`/dashboards/${EDITOR_DASHBOARD_ID}/edit`);
  await expect(page.getByTestId("dashboard-editor")).toBeVisible();

  await page.getByTestId("editor-settings").click();
  const dialog = page.getByTestId("editor-settings-dialog");
  await expect(dialog).toBeVisible();
  await expect(dialog.getByText("看板设置", { exact: true })).toBeVisible();

  await page.getByTestId("settings-range").click();
  await page
    .locator(".el-select-dropdown__item:visible", { hasText: "最近 7 天" })
    .click();
  await page.getByTestId("settings-theme").click();
  await page
    .locator(".el-select-dropdown__item:visible", { hasText: "控制室" })
    .click();
  await page.getByTestId("settings-mode").click();
  await page
    .locator(".el-select-dropdown__item:visible", { hasText: "自由组态" })
    .click();
  await page.getByTestId("settings-close").click();
  await expect(dialog).toBeHidden();

  // The editor canvas reflects the saved settings before the document is saved.
  await expect(page.getByTestId("dashboard-canvas")).toContainText("自由组态");
  await expect(
    page.getByTestId("dashboard-canvas").locator(".canvas"),
  ).toHaveClass(/theme-control/);

  const requestPromise = page.waitForRequest(
    (request) =>
      request.method() === "PUT" &&
      request.url().endsWith(`/api/v1/dashboards/${EDITOR_DASHBOARD_ID}`),
  );
  await page.getByTestId("dashboard-save").click();
  const request = await requestPromise;
  const payload = (request.postDataJSON() ?? {}) as {
    layout?: Record<string, unknown>;
  };
  expect(payload.layout).toMatchObject({
    time_window: { range: "7d" },
    theme: "control",
    mode: "scada",
    responsive: true,
  });

  // The saved document drives the preview; kiosk mode hides the page header.
  await page.goto(`/dashboards/${EDITOR_DASHBOARD_ID}`);
  await expect(page.getByTestId("preview-header")).toBeVisible();
  await expect(page.getByTestId("dashboard-stage")).toHaveClass(
    /theme-control/,
  );

  await page.goto(`/dashboards/${EDITOR_DASHBOARD_ID}?kiosk=1`);
  await expect(page.getByTestId("preview-header")).toHaveCount(0);
  await expect(page.getByTestId("dashboard-stage")).toBeVisible();
});

/**
 * SCADA slice: the palette exposes the industrial widgets, and the command
 * button + alarm banner work against contract-faithful mocks.
 */

const SCADA_DEVICE = {
  id: 42,
  code: "CMD-42",
  name: "命令测试设备",
};

test("dashboard palette exposes pipe, command button and alarm banner", async ({
  page,
}) => {
  await installEditorMock(page);
  await login(page);

  await page.goto(`/dashboards/${EDITOR_DASHBOARD_ID}/edit`);
  await expect(page.getByTestId("dashboard-editor")).toBeVisible();

  await expect(page.locator('[data-testid^="palette-"]')).toHaveCount(15);
  await expect(page.getByTestId("palette-pipe")).toBeVisible();
  await expect(page.getByTestId("palette-connector")).toBeVisible();
  await expect(page.getByTestId("palette-command-button")).toBeVisible();
  await expect(page.getByTestId("palette-alarm-banner")).toBeVisible();
});

test("dashboard gallery searches and adds a connector widget", async ({
  page,
}) => {
  await installEditorMock(page);
  await login(page);

  await page.goto(`/dashboards/${EDITOR_DASHBOARD_ID}/edit`);
  await expect(page.getByTestId("dashboard-editor")).toBeVisible();

  await page.getByTestId("gallery-search").fill("三通");
  const paletteItems = page.locator('[data-testid^="palette-"]');
  await expect(paletteItems).toHaveCount(1);
  await expect(page.getByTestId("palette-connector")).toBeVisible();

  await page.getByTestId("palette-connector").click();
  const widget = page.getByTestId("canvas-widget");
  await expect(widget).toHaveCount(1);
  await expect(widget).toHaveAttribute("data-widget-type", "connector");

  await page.getByTestId("gallery-search").fill("");
  await page.getByTestId("gallery-filter-used").click();
  await expect(paletteItems).toHaveCount(1);
  await expect(page.getByTestId("palette-connector")).toBeVisible();
  await page.getByTestId("gallery-filter-all").click();
  await expect(paletteItems).toHaveCount(15);
});

test("command button holds to send and alarm banner renders active alarms", async ({
  page,
}) => {
  await installEditorMock(page, { devices: [SCADA_DEVICE] });
  await login(page);

  await page.goto(`/dashboards/${EDITOR_DASHBOARD_ID}/edit`);
  await expect(page.getByTestId("dashboard-editor")).toBeVisible();

  // Place a command button and bind it to a device and service.
  await page.getByTestId("palette-command-button").click();
  await expect(page.getByTestId("canvas-widget")).toHaveCount(1);
  await page.getByTestId("prop-device").click();
  await page
    .locator(".el-select-dropdown__item:visible", { hasText: "CMD-42" })
    .click();
  await page.getByTestId("prop-command-service").fill("start");
  await page.getByTestId("prop-command-hold").fill("200");

  // Place an alarm banner with its active/limit defaults.
  await page.getByTestId("palette-alarm-banner").click();
  await expect(page.getByTestId("canvas-widget")).toHaveCount(2);

  const saveRequest = page.waitForRequest(
    (request) =>
      request.method() === "PUT" &&
      request.url().endsWith(`/api/v1/dashboards/${EDITOR_DASHBOARD_ID}`),
  );
  await page.getByTestId("dashboard-save").click();
  await saveRequest;

  const now = new Date().toISOString();
  await page.route(/\/api\/v1\/alarms(\?.*)?$/, async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        items: [
          {
            id: 1,
            rule_id: 1,
            device_id: 42,
            severity: "critical",
            status: "active",
            message: "泵出口压力过高",
            labels: {},
            first_triggered_at: now,
            last_triggered_at: now,
            count: 2,
            acknowledged_by: null,
            acknowledged_at: null,
            silenced_until: null,
            resolved_at: null,
            created_at: now,
          },
          {
            id: 2,
            rule_id: 2,
            device_id: 42,
            severity: "warning",
            status: "active",
            message: "储罐液位偏低",
            labels: {},
            first_triggered_at: now,
            last_triggered_at: now,
            count: 1,
            acknowledged_by: null,
            acknowledged_at: null,
            silenced_until: null,
            resolved_at: null,
            created_at: now,
          },
        ],
        total: 2,
        page: 1,
        limit: 5,
      }),
    });
  });

  let commandBody: Record<string, unknown> | null = null;
  let idempotencyKey = "";
  await page.route(
    /\/api\/v1\/devices\/42\/commands(\?.*)?$/,
    async (route) => {
      if (route.request().method() !== "POST") {
        await route.continue();
        return;
      }
      const request = route.request();
      commandBody = JSON.parse(
        request.postData() ?? "{}",
      ) as Record<string, unknown>;
      idempotencyKey = request.headers()["idempotency-key"] ?? "";
      await route.fulfill({
        status: 201,
        contentType: "application/json",
        body: JSON.stringify({
          id: 1,
          command_id: "cmd-e2e",
          device_id: 42,
          service: "start",
          params: {},
          status: "pending",
          requested_at: now,
          expires_at: null,
          response: null,
          responded_at: null,
          retries: 0,
          error: null,
          idempotency_key: idempotencyKey || null,
        }),
      });
    },
  );

  // Preview loads the saved document so the real widgets render.
  await page.getByTestId("editor-preview").click();
  await expect(page).toHaveURL(
    new RegExp(`/dashboards/${EDITOR_DASHBOARD_ID}$`),
  );
  await expect(page.getByTestId("stage-widget")).toHaveCount(2);

  const commandButton = page.getByTestId("command-button");
  await expect(commandButton).toBeVisible();
  await expect(commandButton).toHaveText(/执行/);

  // Hold past the configured 200 ms threshold; releasing then sends.
  await commandButton.hover();
  await page.mouse.down();
  await page.waitForTimeout(350);
  await page.mouse.up();

  await expect.poll(() => commandBody).not.toBeNull();
  expect(commandBody).toMatchObject({ service: "start", params: {} });
  expect(idempotencyKey).not.toBe("");
  await expect(commandButton).toHaveAttribute("data-state", "sent");

  await expect(page.getByTestId("alarm-banner-row")).toHaveCount(2);
  await expect(page.getByTestId("alarm-banner")).toContainText(
    "泵出口压力过高",
  );
  await expect(page.getByTestId("alarm-banner")).toContainText(
    "储罐液位偏低",
  );

  // Authenticated alarm rows open the alarm console.
  await page.getByTestId("alarm-banner-row").first().click();
  await expect(page).toHaveURL(/\/alarms$/);
});

/**
 * Fourth slice: the unauthenticated public share page. A contract-faithful
 * public dashboard, series and latest response are mocked so the page can be
 * exercised against a backend that predates the dashboard module.
 */

const PUBLIC_DASHBOARD_TOKEN = "e2e-public-token";

interface PublicMockOptions {
  /** Return 404 instead of a dashboard (revoked/unknown link). */
  unavailable?: boolean;
}

async function installPublicDashboardMock(
  page: Page,
  options: PublicMockOptions = {},
): Promise<void> {
  const tokenPath = `/api/v1/public/dashboards/${PUBLIC_DASHBOARD_TOKEN}`;
  const now = new Date().toISOString();

  await page.route(
    new RegExp(`${tokenPath.replace(/[/.]/g, "\\$&")}$`),
    async (route) => {
      if (options.unavailable) {
        await route.fulfill({
          status: 404,
          contentType: "application/json",
          body: JSON.stringify({ detail: "分享链接不可用" }),
        });
        return;
      }
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          id: 9201,
          code: "e2e-public-dashboard",
          name: "E2E 公共看板",
          description: "public slice",
          layout: { columns: 12, rowHeight: 80, gap: 12 },
          widgets: [
            {
              id: "w-public-trend",
              type: "timeseries",
              title: "E2E 公共趋势",
              x: 0,
              y: 0,
              w: 8,
              h: 4,
              config: {
                device_id: 1,
                point_codes: ["T01"],
                range: "24h",
                agg: "avg",
                live: false,
              },
            },
          ],
          variables: [],
          version: 1,
          updated_at: now,
        }),
      });
    },
  );

  await page.route(
    new RegExp(`${tokenPath.replace(/[/.]/g, "\\$&")}/series(\\?.*)?$`),
    async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          items: [
            {
              time: new Date(Date.now() - 3_600_000).toISOString(),
              value: 21.5,
              quality: 0,
            },
          ],
          resolution: "1m",
          agg: "avg",
        }),
      });
    },
  );

  await page.route(
    new RegExp(`${tokenPath.replace(/[/.]/g, "\\$&")}/latest(\\?.*)?$`),
    async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          items: [
            {
              point_code: "T01",
              point_name: "温度",
              unit: "°C",
              value: 21.5,
              quality: 0,
              device_ts: now,
              received_ts: now,
            },
          ],
        }),
      });
    },
  );
}

test("public dashboard renders without login and supports embed mode", async ({
  page,
}) => {
  await installPublicDashboardMock(page);
  const seriesRequest = page.waitForRequest(
    (request) =>
      request.url().includes(
        `/public/dashboards/${PUBLIC_DASHBOARD_TOKEN}/series`,
      ),
  );

  await page.goto(`/share/dashboards/${PUBLIC_DASHBOARD_TOKEN}`);

  // The share path must not be redirected to the login page.
  await expect(page).toHaveURL(
    new RegExp(`/share/dashboards/${PUBLIC_DASHBOARD_TOKEN}$`),
  );
  await expect(page.getByTestId("public-dashboard-name")).toHaveText(
    "E2E 公共看板",
  );
  await expect(page.getByTestId("public-dashboard-header")).toBeVisible();
  await expect(
    page.getByTestId("public-dashboard-header").getByText("只读分享"),
  ).toBeVisible();
  await seriesRequest;
  await expect(
    page.getByTestId("stage-widget").getByText("E2E 公共趋势"),
  ).toBeVisible();

  // Public routes render top-level: the authenticated app rail is absent.
  await expect(page.getByTestId("rail")).toHaveCount(0);

  // Embed mode keeps the stage but removes the public header entirely.
  await page.goto(
    `/share/dashboards/${PUBLIC_DASHBOARD_TOKEN}?embed=1`,
  );
  await expect(page.getByTestId("public-dashboard-header")).toHaveCount(0);
  await expect(page.getByTestId("dashboard-stage")).toBeVisible();
  await expect(
    page.getByTestId("stage-widget").getByText("E2E 公共趋势"),
  ).toBeVisible();
});

test("revoked public dashboard shows an unavailable state", async ({
  page,
}) => {
  await installPublicDashboardMock(page, { unavailable: true });
  await page.goto(`/share/dashboards/${PUBLIC_DASHBOARD_TOKEN}`);

  await expect(
    page.getByTestId("public-dashboard-unavailable"),
  ).toBeVisible();
  await expect(
    page.getByTestId("public-dashboard-unavailable"),
  ).toContainText("分享链接不可用");
  // No login redirect on a revoked token.
  await expect(page).toHaveURL(
    new RegExp(`/share/dashboards/${PUBLIC_DASHBOARD_TOKEN}$`),
  );
});

test("an empty dashboard offers templates that insert a full layout", async ({
  page,
}) => {
  await installEditorMock(page);
  await login(page);

  await page.goto(`/dashboards/${EDITOR_DASHBOARD_ID}/edit`);
  await expect(page.getByTestId("dashboard-editor")).toBeVisible();

  const templates = page.getByTestId("dashboard-templates");
  await expect(templates).toBeVisible();
  await expect(templates).toContainText("设备监控");

  await page.getByTestId("dashboard-template-monitor").click();
  await expect(page.getByTestId("dashboard-templates")).toHaveCount(0);

  const widgets = page.getByTestId("canvas-widget");
  await expect(widgets).toHaveCount(4);
  await expect(
    page.locator('[data-widget-type="alarm-list"]'),
  ).toHaveCount(1);
  await expect(page.getByTestId("editor-dirty")).toBeVisible();
});
