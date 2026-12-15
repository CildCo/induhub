import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

async function login(page: Page) {
  await page.goto("/login");
  await page.getByPlaceholder("用户名").fill("admin");
  await page.getByPlaceholder("密码").fill("admin123");
  await page.getByRole("button", { name: "登录" }).click();
  await expect(page).toHaveURL(/\/overview/);
}

interface OverviewPayload {
  devices_total: number;
  devices_online: number;
  devices_offline: number;
  readings_total: number;
}

interface DeviceRow {
  id: number;
  code: string;
  name: string;
  site_id: number | null;
  lifecycle_status: string;
  connectivity_status: string;
}

interface SiteRow {
  id: number;
  code: string;
  name: string;
}

interface AuditRow {
  id: number;
  action: string;
  result: string;
}

interface DriverRow {
  id: number;
  name: string;
}

interface AlarmRow {
  id: number;
  device_id: number;
  severity: "info" | "warning" | "critical";
  status: string;
  message: string;
}

interface LatestItem {
  point_code: string;
  value: number | string | null;
}

async function apiHeaders(request: APIRequestContext) {
  const response = await request.post("/api/v1/auth/login", {
    data: { username: "admin", password: "admin123" },
  });
  expect(response.ok()).toBeTruthy();
  const body = (await response.json()) as { access_token: string };
  return { Authorization: `Bearer ${body.access_token}` };
}

async function apiJson<T>(
  request: APIRequestContext,
  headers: Record<string, string>,
  path: string,
): Promise<T> {
  const response = await request.get(path, { headers });
  expect(response.ok(), `${path} status ${response.status()}`).toBeTruthy();
  return (await response.json()) as T;
}

function parseRenderedCount(text: string): number {
  return Number(text.replace(/[^\d-]/g, ""));
}

interface FocusInfo {
  name: string;
  tag: string;
  outlineStyle: string;
  outlineWidth: string;
  outlineColor: string;
}

/** Accessible name and computed focus ring of the currently focused element. */
async function focusedRing(page: Page): Promise<FocusInfo | null> {
  return page.evaluate(() => {
    const element = document.activeElement as HTMLElement | null;
    if (!element) return null;
    const style = getComputedStyle(element);
    return {
      name: element.getAttribute("aria-label") ?? element.textContent?.trim() ?? "",
      tag: element.tagName.toLowerCase(),
      outlineStyle: style.outlineStyle,
      outlineWidth: style.outlineWidth,
      outlineColor: style.outlineColor,
    };
  });
}

type Rgb = [number, number, number];

function parseRgb(value: string): [number, number, number, number] {
  const parts = (value.match(/[\d.]+/g) ?? []).map(Number);
  return [parts[0] ?? 0, parts[1] ?? 0, parts[2] ?? 0, parts[3] ?? 1];
}

function relativeLuminance([r, g, b]: Rgb): number {
  const channel = (value: number) => {
    const scaled = value / 255;
    return scaled <= 0.03928
      ? scaled / 12.92
      : ((scaled + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b);
}

function contrastRatio(foreground: Rgb, background: Rgb): number {
  const [lighter, darker] = [
    relativeLuminance(foreground),
    relativeLuminance(background),
  ].sort((left, right) => right - left);
  return (lighter + 0.05) / (darker + 0.05);
}


test("login renders the Bento shell and the overview rail item", async ({ page }) => {
  await login(page);

  const overview = page.getByTestId("rail").getByRole("link", { name: "总览", exact: true });
  await expect(overview).toBeVisible();
  await expect(overview).toHaveAttribute("aria-current", "page");
  await expect(page.getByTestId("rail").getByRole("link", { name: "InduHub 首页", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "搜索" })).toBeVisible();
  await expect(page.getByText("admin", { exact: true })).toBeVisible();
});

test("text inputs draw a single 2px focus ring", async ({ page }) => {
  await page.goto("/login");
  const input = page.getByPlaceholder("用户名");
  await input.click();
  const styles = await input.evaluate((el) => {
    const wrapper = el.closest(".el-input__wrapper");
    return {
      innerOutline: getComputedStyle(el).outlineStyle,
      wrapperShadow: wrapper ? getComputedStyle(wrapper).boxShadow : "",
    };
  });
  expect(styles.innerOutline).toBe("none");
  await expect
    .poll(() =>
      input.evaluate((el) => {
        const wrapper = el.closest(".el-input__wrapper");
        return wrapper ? getComputedStyle(wrapper).boxShadow : "";
      }),
    )
    .toContain("2px");
});

test("rail tracks the active route", async ({ page }) => {
  await login(page);

  const products = page.getByTestId("rail").getByRole("link", { name: "产品", exact: true });
  await products.click();
  await expect(page).toHaveURL(/\/products$/);
  await expect(products).toHaveAttribute("aria-current", "page");
  await expect(page.getByTestId("rail").getByRole("link", { name: "总览", exact: true })).not.toHaveAttribute(
    "aria-current",
    "page",
  );

  const devices = page.getByTestId("rail").getByRole("link", { name: "设备", exact: true });
  await devices.click();
  await expect(page).toHaveURL(/\/devices$/);
  await expect(devices).toHaveAttribute("aria-current", "page");
  await expect(products).not.toHaveAttribute("aria-current", "page");
});

test("keyboard tab order reaches every shell control with a visible focus ring", async ({
  page,
}) => {
  await login(page);
  await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur());

  const expected = [
    "跳到主要内容",
    "InduHub 首页",
    "总览",
    "告警",
    "告警运维",
    "规则",
    "报表",
    "审批",
    "看板",
    "产品",
    "设备",
    "站点",
    "资产",
    "分组",
    "数据采集",
    "节点包",
    "连接",
    "边缘",
    "OTA",
    "总览",
    "全部标签页",
    "工作台",
    "搜索",
    "外观",
    "通知",
    "管理后台",
    "退出",
  ];

  for (const name of expected) {
    await page.keyboard.press("Tab");
    const focus = await focusedRing(page);
    if (name === "告警" || name === "通知") {
      // The accessible name includes the live active-alarm count when non-zero.
      expect(focus?.name, `tab stop for ${name}`).toMatch(
        new RegExp(`^${name}(?:，\\d+ 条活动告警)?$`),
      );
    } else {
      expect(focus?.name, `tab stop for ${name}`).toBe(name);
    }
    expect(focus?.outlineStyle, `${name} outline style`).toBe("solid");
    expect(focus?.outlineWidth, `${name} outline width`).toBe("2px");
    expect(focus?.outlineColor, `${name} outline color`).toBe("rgb(29, 78, 216)");
  }
});

test("skip link is revealed on focus and moves focus to main content", async ({
  page,
}) => {
  await login(page);
  await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur());

  const skip = page.getByRole("link", { name: "跳到主要内容" });
  await page.keyboard.press("Tab");
  await expect(skip).toBeFocused();
  await expect(skip).toHaveCSS("transform", "none");

  await page.keyboard.press("Enter");
  await expect(page.locator("#main-content")).toBeFocused();
});

test("root and unknown URLs resolve to the overview instead of a blank shell", async ({
  page,
}) => {
  await login(page);
  await page.goto("/");
  await expect(page).toHaveURL(/\/overview$/);
  await expect(page.getByRole("heading", { name: "总览", level: 1 })).toBeVisible();

  await page.goto("/does-not-exist");
  await expect(page).toHaveURL(/\/overview$/);
  await expect(page.getByTestId("card-telemetry")).toBeVisible();
});

test("notification button opens a labelled non-modal dialog", async ({ page }) => {
  await login(page);

  const button = page.getByRole("button", { name: "通知" });
  await button.click();
  await expect(button).toHaveAttribute("aria-expanded", "true");
  const panel = page.getByRole("dialog", { name: "通知" });
  await expect(panel).toBeVisible();
  // The bell now reports the real active-alarm count; an empty tenant still
  // shows the honest placeholder.
  await expect(panel).toContainText(/暂无通知|\d+ 条活动告警/);

  await page.keyboard.press("Escape");
  await expect(panel).toHaveCount(0);
  await expect(button).toHaveAttribute("aria-expanded", "false");
});

test("login form is keyboard reachable with visible focus", async ({ page }) => {
  await page.goto("/login");
  await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur());

  for (const control of ["用户名", "密码", "登录"] as const) {
    await page.keyboard.press("Tab");
    if (control === "登录") {
      await expect(page.getByRole("button", { name: "登录" })).toBeFocused();
      const focus = await focusedRing(page);
      expect(focus?.outlineStyle, `${control} outline style`).toBe("solid");
      expect(focus?.outlineWidth, `${control} outline width`).toBe("2px");
    } else {
      const input = page.getByPlaceholder(control);
      await expect(input).toBeFocused();
      await expect
        .poll(() =>
          input.evaluate((el) => {
            const wrapper = el.closest(".el-input__wrapper");
            return wrapper ? getComputedStyle(wrapper).boxShadow : "";
          }),
        )
        .toContain("2px");
    }
  }
});

test("topbar resolves the session without a logged-out flash", async ({
  page,
  request,
}) => {
  const loginResponse = await request.post("/api/v1/auth/login", {
    data: { username: "admin", password: "admin123" },
  });
  expect(loginResponse.ok()).toBeTruthy();
  const { access_token: token } = (await loginResponse.json()) as {
    access_token: string;
  };

  await page.goto("/login");
  await page.evaluate((value) => localStorage.setItem("induhub_token", value), token);

  await page.route("**/api/v1/me", async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 800));
    await route.continue();
  });

  await page.goto("/overview");
  await expect(page).toHaveURL(/\/overview$/);
  await expect(page.getByText("未登录")).toHaveCount(0);

  await expect(page.getByText("admin", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "退出" })).toBeVisible();
});

test("command palette opens by button and shortcut, and closes with Esc", async ({
  page,
}) => {
  await login(page);

  const dialog = page.getByRole("dialog", { name: "命令面板" });

  await page.getByRole("button", { name: "搜索" }).click();
  await expect(dialog).toBeVisible();
  await expect(dialog.getByRole("combobox")).toBeFocused();

  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(page.getByRole("button", { name: "搜索" })).toBeFocused();

  await page.keyboard.press("Control+k");
  await expect(dialog).toBeVisible();
  await expect(dialog.getByRole("combobox")).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(page.getByRole("button", { name: "搜索" })).toBeFocused();

  await page.keyboard.press("Control+k");
  await expect(dialog).toBeVisible();

  await dialog.getByRole("combobox").fill("站点");
  const option = dialog.getByRole("option", { name: /站点/ }).first();
  await expect(option).toBeVisible();

  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/sites$/);
  await expect(dialog).toHaveCount(0);
});

test("command palette keeps focus inside the dialog", async ({ page }) => {
  await login(page);

  const dialog = page.getByRole("dialog", { name: "命令面板" });
  const input = dialog.getByRole("combobox");
  const rail = page.getByTestId("rail");

  await page.getByRole("button", { name: "搜索" }).click();
  await expect(dialog).toBeVisible();
  await expect(input).toBeFocused();
  await expect(rail).toHaveAttribute("inert");

  const activeIsInside = () =>
    page.evaluate(() => !!document.activeElement?.closest('[role="dialog"]'));

  // input -> close button
  await page.keyboard.press("Tab");
  await expect(page.getByRole("button", { name: "关闭", exact: true })).toBeFocused();
  expect(await activeIsInside()).toBe(true);

  // close button -> input
  await page.keyboard.press("Shift+Tab");
  await expect(input).toBeFocused();

  // Shift+Tab from the first focusable wraps to the last
  await page.keyboard.press("Shift+Tab");
  await expect(page.getByRole("button", { name: "关闭", exact: true })).toBeFocused();

  // Tab from the last focusable wraps to the first
  await page.keyboard.press("Tab");
  await expect(input).toBeFocused();

  for (let index = 0; index < 4; index += 1) {
    await page.keyboard.press("Tab");
    expect(await activeIsInside()).toBe(true);
  }

  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(rail).not.toHaveAttribute("inert");
  await expect(page.getByRole("button", { name: "搜索" })).toBeFocused();
});

test("palette status notes stay outside the listbox", async ({ page }) => {
  await page.route(/\/api\/v1\/devices\?/, async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 600));
    await route.continue();
  });
  await page.route(/\/api\/v1\/products\?/, async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 600));
    await route.continue();
  });

  await login(page);
  await page.keyboard.press("Control+k");

  const dialog = page.getByRole("dialog", { name: "命令面板" });
  await expect(dialog).toBeVisible();
  await dialog.getByRole("combobox").fill("e");

  const note = dialog.getByText("搜索中…");
  await expect(note).toBeVisible();
  expect(await note.evaluate((element) => !!element.closest('[role="listbox"]'))).toBe(
    false,
  );

  const roles = await dialog.getByRole("listbox").evaluate((element) =>
    Array.from(element.children).map((child) => child.getAttribute("role")),
  );
  expect(roles.every((role) => role === "group")).toBe(true);

  await page.keyboard.press("Escape");
});

test("palette arrow keys move the highlight and Enter navigates", async ({
  page,
}) => {
  await login(page);

  const dialog = page.getByRole("dialog", { name: "命令面板" });
  const input = dialog.getByRole("combobox");

  await page.getByRole("button", { name: "搜索" }).click();
  await expect(dialog).toBeVisible();

  await input.fill("设备");
  await expect(dialog.getByRole("option").first()).toBeVisible();

  const first = (await input.getAttribute("aria-activedescendant")) ?? "";
  expect(first).not.toBe("");

  await page.keyboard.press("ArrowDown");
  await expect(input).not.toHaveAttribute("aria-activedescendant", first);

  const second = (await input.getAttribute("aria-activedescendant")) ?? "";
  expect(second).not.toBe("");
  expect(second).not.toBe(first);

  await expect(page.locator(`[id="${second}"]`)).toHaveAttribute(
    "aria-selected",
    "true",
  );

  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/devices$/);
  await expect(dialog).toHaveCount(0);
});

test("palette instant actions switch theme and reload the page", async ({
  page,
}) => {
  await login(page);
  const dialog = page.getByRole("dialog", { name: "命令面板" });

  await page.keyboard.press("Control+k");
  await dialog.getByRole("combobox").fill("深色");
  await page.keyboard.press("Enter");
  await expect(page.locator("html")).toHaveClass(/theme-dark/);
  expect(
    await page.evaluate(() => localStorage.getItem("induhub_theme")),
  ).toBe("dark");

  await page.keyboard.press("Control+k");
  await dialog.getByRole("combobox").fill("浅色");
  await page.keyboard.press("Enter");
  await expect(page.locator("html")).not.toHaveClass(/theme-dark/);

  await page.evaluate(() => {
    (window as unknown as { __beforeReload?: boolean }).__beforeReload = true;
  });
  await page.keyboard.press("Control+k");
  await dialog.getByRole("combobox").fill("刷新当前页面");
  const reloaded = page.waitForEvent("load", { timeout: 5000 });
  await page.keyboard.press("Enter");
  await reloaded;
  expect(
    await page.evaluate(
      () =>
        (window as unknown as { __beforeReload?: boolean }).__beforeReload,
    ),
  ).toBeUndefined();
});

test("system home, user administration and the audit console are real", async ({
  page,
}) => {
  await login(page);

  await page.getByRole("link", { name: "管理后台", exact: true }).click();
  await expect(page).toHaveURL(/\/admin$/);
  await expect(page.getByRole("heading", { name: "管理后台", level: 1 })).toBeVisible();
  await expect(page.getByText(/功能建设中，敬请期待/)).toHaveCount(0);
  await expect(page.getByTestId("admin-home-users")).toBeVisible();
  await expect(page.getByTestId("admin-home-roles")).toBeVisible();
  await expect(page.getByTestId("admin-home-api-keys")).toBeVisible();
  await expect(page.getByTestId("admin-home-audit")).toBeVisible();
  await expect(page.getByTestId("admin-home-tenants")).toHaveCount(0);

  await page.getByTestId("admin-home-users").click();
  await expect(page).toHaveURL(/\/admin\/users$/);
  await expect(page.getByRole("heading", { name: "用户管理", level: 1 })).toBeVisible();
  await expect(page.getByRole("button", { name: "新建用户" })).toBeVisible();

  await page.goto("/system/roles");
  await expect(page.getByRole("heading", { name: "角色管理", level: 1 })).toBeVisible();
  await expect(page.getByRole("button", { name: "新建角色" })).toBeVisible();

  await page.goto("/system/audit");
  await expect(page.getByRole("heading", { name: "审计", level: 1 })).toBeVisible();
  await expect(page.getByRole("tab", { name: "租户审计" })).toBeVisible();
  await expect(page.getByRole("tab", { name: "平台审计" })).toBeVisible();
  await expect(page.getByText(/功能建设中，敬请期待/)).toHaveCount(0);

  // Tenants is a platform-only page. The route guard redirects a tenant
  // administrator to the shared forbidden page before any tenant data loads.
  await page.goto("/system/tenants");
  await expect(page).toHaveURL(/\/forbidden$/);
  await expect(
    page.getByRole("heading", { name: "无权限访问", level: 1 }),
  ).toBeVisible();
  await expect(page.getByTestId("forbidden-page")).toBeVisible();
  await expect(page.getByTestId("tenant-row")).toHaveCount(0);
  await expect(page.getByText("暂无租户")).toHaveCount(0);
  await expect(page.getByText(/功能建设中，敬请期待/)).toHaveCount(0);

  await page.goto("/assets");
  await expect(page.getByRole("heading", { name: "资产", level: 1 })).toBeVisible();
  await expect(page.getByTestId("asset-site-select")).toBeVisible();

  await page.goto("/groups");
  await expect(
    page.getByRole("heading", { name: "设备分组", level: 1 }),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: "新建分组" })).toBeVisible();

  await page.goto("/connections");
  await expect(
    page.getByRole("heading", { name: "连接", level: 1 }),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: "注册驱动" })).toBeVisible();
});

test("shell has no horizontal overflow at 1440, 1280, 1100 and 760", async ({ page }) => {
  await login(page);

  for (const width of [1440, 1280, 1100, 760]) {
    await page.setViewportSize({ width, height: 900 });
    await page.waitForTimeout(150);

    if (width > 1100) {
      await expect(page.getByTestId("rail").getByRole("link", { name: "总览", exact: true })).toBeVisible();
      const railBox = await page.getByTestId("rail").boundingBox();
      expect(railBox?.width, `rail at ${width}`).toBe(220);
    } else {
      await expect(page.getByTestId("sidebar-toggle")).toBeVisible();
      await page.getByTestId("sidebar-toggle").click();
      await expect(page.getByTestId("rail").getByRole("link", { name: "总览", exact: true })).toBeVisible();
      const railBox = await page.getByTestId("rail").boundingBox();
      expect(railBox?.width, `drawer at ${width}`).toBe(220);
      await page.locator(".sidebar-backdrop").click();
    }

    const metrics = await page.evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      innerWidth: window.innerWidth,
    }));
    expect(metrics.scrollWidth, `viewport ${width}`).toBeLessThanOrEqual(
      metrics.innerWidth + 1,
    );
  }

  // A real table page must also stay inside the viewport at the narrow width.
  await page.setViewportSize({ width: 1440, height: 900 });
  await expect(page.getByTestId("rail").getByRole("link", { name: "设备", exact: true })).toBeVisible();
  await page.getByTestId("rail").getByRole("link", { name: "设备", exact: true }).click();
  await expect(page).toHaveURL(/\/devices$/);
  await expect(page.getByRole("heading", { name: "设备", level: 1 })).toBeVisible();
  const deviceMetrics = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    innerWidth: window.innerWidth,
  }));
  expect(deviceMetrics.scrollWidth).toBeLessThanOrEqual(deviceMetrics.innerWidth + 1);
});

test("overview renders real totals, device rows and telemetry selector", async ({
  page,
  request,
}) => {
  const headers = await apiHeaders(request);
  const overview = await apiJson<OverviewPayload>(
    request,
    headers,
    "/api/v1/overview",
  );
  const devices = await apiJson<{ items: DeviceRow[] }>(
    request,
    headers,
    "/api/v1/devices",
  );
  const sites = await apiJson<{ items: SiteRow[] }>(
    request,
    headers,
    "/api/v1/sites",
  );
  const drivers = await apiJson<{ items: DriverRow[] }>(
    request,
    headers,
    "/api/v1/driver-instances",
  );
  const events = await apiJson<{ items: AuditRow[] }>(
    request,
    headers,
    "/api/v1/audit-events?page=1&page_size=6",
  );

  await login(page);

  await expect(page.getByRole("heading", { name: "总览", level: 1 })).toBeVisible();
  expect(
    parseRenderedCount(
      await page.getByTestId("count-devices-total").innerText(),
    ),
  ).toBe(overview.devices_total);
  expect(
    parseRenderedCount(
      await page.getByTestId("count-devices-online").innerText(),
    ),
  ).toBe(overview.devices_online);
  expect(
    parseRenderedCount(
      await page.getByTestId("count-devices-offline").innerText(),
    ),
  ).toBe(overview.devices_offline);
  // A live driver may ingest between the API snapshot and the page render.
  expect(
    parseRenderedCount(
      await page.getByTestId("count-readings-total").innerText(),
    ),
  ).toBeGreaterThanOrEqual(overview.readings_total);

  const expectedRate = overview.devices_total
    ? Math.round((overview.devices_online / overview.devices_total) * 100)
    : 0;
  await expect(page.getByTestId("online-rate")).toContainText(`${expectedRate}%`);

  if (devices.items.length > 0) {
    const rows = page.getByTestId("device-row");
    await expect(rows).toHaveCount(Math.min(devices.items.length, 8));
    const firstCode = (
      await rows.first().locator(".code-text").innerText()
    ).trim();
    expect(
      devices.items.some((device) => device.code === firstCode),
    ).toBe(true);
    await page.getByTestId("device-select").click();
    await expect(
      page.locator(".el-select-dropdown:visible [role=option]"),
    ).toHaveCount(devices.items.length);
    await page.keyboard.press("Escape");
  } else {
    await expect(page.getByTestId("card-devices")).toContainText("暂无设备");
    await expect(page.getByTestId("card-telemetry")).toContainText("暂无设备");
  }

  if (drivers.items.length === 0) {
    await expect(page.getByTestId("card-drivers")).toContainText(
      "尚未注册驱动实例",
    );
  } else {
    const driverRows = page.getByTestId("driver-list").locator("li");
    await expect(driverRows.first()).toBeVisible();
    await expect(driverRows).toHaveCount(Math.min(drivers.items.length, 5));
  }

  if (events.items.length === 0) {
    await expect(page.getByTestId("card-events")).toContainText("暂无审计事件");
  } else {
    await expect(page.getByTestId("card-events")).toContainText(
      events.items[0].action,
    );
  }

  const unassigned = devices.items.some((device) => device.site_id === null);
  if (unassigned) {
    await expect(page.getByTestId("card-sites")).toContainText("未分配站点");
  } else if (sites.items.length > 0) {
    await expect(page.getByTestId("card-sites")).toContainText(
      sites.items[0].name,
    );
  } else {
    await expect(page.getByTestId("card-sites")).toContainText("暂无站点数据");
  }

  const siteRowCount = sites.items.length + (unassigned ? 1 : 0);
  if (siteRowCount > 6) {
    await expect(page.getByTestId("sites-more")).toContainText(
      `其余 ${siteRowCount - 6} 个站点`,
    );
  } else {
    await expect(page.getByTestId("sites-more")).toHaveCount(0);
  }

  if (devices.items.length > 0) {
    const firstRow = page.getByTestId("device-row").first();
    const firstCode = (await firstRow.locator(".code-text").innerText()).trim();
    const first = devices.items.find((device) => device.code === firstCode);
    expect(first).toBeTruthy();
    await firstRow.click();
    await expect(page).toHaveURL(new RegExp(`/devices/${first!.id}$`));
  }
});

test("overview alerts list active alarms with severity", async ({
  page,
  request,
}) => {
  const headers = await apiHeaders(request);
  const alarms = await apiJson<{ items: AlarmRow[]; total: number }>(
    request,
    headers,
    "/api/v1/alarms?status=active&page=1&limit=5",
  );

  await login(page);

  const card = page.getByTestId("card-alerts");
  await expect(card).toContainText("活动告警");
  if (alarms.items.length === 0) {
    await expect(card).toContainText("暂无活动告警");
  } else {
    // Other suites raise alarms while this page is mounted, so the first row
    // is a moving target; the card must still list rows with a severity.
    await expect(
      card.getByTestId("alert-list").locator("li").first(),
    ).toBeVisible();
    await expect(
      card.getByText(/严重|警告|提示/).first(),
    ).toBeVisible();
  }
});

test("overview keeps a 12-column Bento grid and no horizontal overflow", async ({
  page,
}) => {
  await login(page);
  await expect(page.getByTestId("card-telemetry")).toBeVisible();

  for (const width of [1440, 1280, 1100, 760]) {
    await page.setViewportSize({ width, height: 1000 });
    await expect(
      page.getByRole("heading", { name: "总览", level: 1 }),
    ).toBeVisible();
    const metrics = await page.evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      innerWidth: window.innerWidth,
    }));
    expect(metrics.scrollWidth, `viewport ${width}`).toBeLessThanOrEqual(
      metrics.innerWidth + 1,
    );
  }

  await page.setViewportSize({ width: 1440, height: 1000 });
  const telemetry = await page.getByTestId("card-telemetry").boundingBox();
  const alerts = await page.getByTestId("card-alerts").boundingBox();
  expect(telemetry && alerts).toBeTruthy();
  if (telemetry && alerts) {
    expect(telemetry.width).toBeGreaterThan(alerts.width * 1.6);
  }

  await page.setViewportSize({ width: 1100, height: 1000 });
  const midTelemetry = await page.getByTestId("card-telemetry").boundingBox();
  const midAlerts = await page.getByTestId("card-alerts").boundingBox();
  expect(midTelemetry && midAlerts).toBeTruthy();
  if (midTelemetry && midAlerts) {
    expect(Math.abs(midTelemetry.width - midAlerts.width)).toBeLessThanOrEqual(2);
    expect(Math.abs(midTelemetry.y - midAlerts.y)).toBeLessThanOrEqual(2);
    expect(midAlerts.x).toBeGreaterThan(midTelemetry.x + 10);
  }

  await page.setViewportSize({ width: 760, height: 1000 });
  const narrowTelemetry = await page
    .getByTestId("card-telemetry")
    .boundingBox();
  const narrowAlerts = await page.getByTestId("card-alerts").boundingBox();
  expect(narrowTelemetry && narrowAlerts).toBeTruthy();
  if (narrowTelemetry && narrowAlerts) {
    expect(Math.abs(narrowTelemetry.width - narrowAlerts.width)).toBeLessThanOrEqual(2);
    expect(Math.abs(narrowTelemetry.x - narrowAlerts.x)).toBeLessThanOrEqual(2);
    expect(narrowAlerts.y).toBeGreaterThan(narrowTelemetry.y + 10);
  }
});

test("overview shows a card error with a working retry when a request fails", async ({
  page,
}) => {
  let siteCalls = 0;
  await page.route("**/api/v1/sites", async (route) => {
    siteCalls += 1;
    if (siteCalls === 1) {
      await route.fulfill({
        status: 500,
        contentType: "application/json",
        body: JSON.stringify({
          code: "SERVER_ERROR",
          message: "站点服务不可用",
        }),
      });
    } else {
      await route.continue();
    }
  });

  await login(page);

  const card = page.getByTestId("card-sites");
  await expect(card).toContainText("站点加载失败：站点服务不可用");
  await expect(card.getByTestId("sites-count-chip")).toHaveCount(0);
  await card.getByRole("button", { name: "重试" }).click();

  await expect.poll(() => siteCalls).toBeGreaterThanOrEqual(2);
  await expect(card).not.toContainText("站点加载失败");
});

test("overview failure shows the retry banner without a loading line", async ({
  page,
}) => {
  let overviewCalls = 0;
  await page.route("**/api/v1/overview", async (route) => {
    overviewCalls += 1;
    if (overviewCalls === 1) {
      await route.fulfill({
        status: 500,
        contentType: "application/json",
        body: JSON.stringify({ message: "概览服务不可用" }),
      });
    } else {
      await route.continue();
    }
  });

  await login(page);

  const banner = page.getByTestId("overview-error");
  await expect(banner).toContainText("总览数据加载失败：概览服务不可用");
  await expect(page.getByText("正在加载平台概览…")).toHaveCount(0);
  await expect(page.getByTestId("overview-summary")).toHaveCount(0);

  await banner.getByRole("button", { name: "重试" }).click();
  await expect.poll(() => overviewCalls).toBeGreaterThanOrEqual(2);
  await expect(page.getByTestId("overview-summary")).toBeVisible();
  await expect(banner).toHaveCount(0);
});

test("device selector rapid switching settles on the final device", async ({
  page,
  request,
}) => {
  const headers = await apiHeaders(request);
  const devices = await apiJson<{ items: DeviceRow[] }>(
    request,
    headers,
    "/api/v1/devices",
  );
  const candidates = devices.items.slice(0, 8);
  const probes = await Promise.all(
    candidates.map(async (device) => {
      const response = await request.get(
        `/api/v1/devices/${device.id}/latest`,
        { headers },
      );
      if (!response.ok()) return null;
      const body = (await response.json()) as { items: LatestItem[] };
      return body.items.find((item) => typeof item.value === "number") ?? null;
    }),
  );
  const withValues = candidates
    .map((device, index) => ({ device, item: probes[index] }))
    .filter(
      (entry): entry is { device: DeviceRow; item: LatestItem } =>
        entry.item !== null,
    );
  test.skip(withValues.length < 2, "needs two devices with numeric readings");

  const first = withValues[0];
  const second =
    withValues.find((entry) => entry.item.value !== first.item.value) ??
    withValues[1];

  await login(page);

  const select = page.getByTestId("device-select");
  await expect(select).toBeVisible();
  const chooseDevice = async (device: { name: string; code: string }) => {
    await select.click();
    await page
      .locator(".el-select-dropdown:visible")
      .getByRole("option", { name: `${device.name}（${device.code}）` })
      .click();
  };
  await chooseDevice(first.device);
  await chooseDevice(second.device);

  await expect(select).toContainText(second.device.code);
  const telemetry = page.getByTestId("card-telemetry");
  await expect(telemetry.getByTestId("telemetry-device")).toContainText(
    second.device.code,
  );
  await expect(telemetry.getByTestId("telemetry-device")).not.toContainText(
    first.device.code,
  );
  await expect(telemetry.getByTestId("telemetry-value")).not.toBeEmpty();
});

test("driver health card labels instances when they exist", async ({
  page,
  request,
}) => {
  const headers = await apiHeaders(request);
  const drivers = await apiJson<{ items: DriverRow[] }>(
    request,
    headers,
    "/api/v1/driver-instances",
  );
  test.skip(drivers.items.length === 0, "seed has no driver instances");

  await login(page);
  const card = page.getByTestId("card-drivers");
  await expect(card.getByTestId("driver-list").locator("li")).toHaveCount(
    Math.min(drivers.items.length, 5),
  );
  await expect(
    card
      .getByText(/运行中|异常|暂无健康数据|已停止|健康查询失败/)
      .first(),
  ).toBeVisible();
});

test("device table name links activate with the keyboard", async ({ page }) => {
  await login(page);
  const row = page.getByTestId("device-row").first();
  await expect(row).toBeVisible();
  const link = row.getByRole("link").first();
  expect((await link.textContent())?.trim()).toBeTruthy();
  const href = await link.getAttribute("href");
  expect(href).toMatch(/^\/devices\/\d+$/);
  await link.focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(new RegExp(`${href}$`));
});

test("telemetry latest failure is an error, not an empty reading", async ({
  page,
  request,
}) => {
  const headers = await apiHeaders(request);
  const devices = await apiJson<{ items: Array<{ id: number }> }>(
    request,
    headers,
    "/api/v1/devices",
  );
  const device = devices.items[0];
  expect(device, "a device exists to open").toBeTruthy();

  await page.route(`**/api/v1/devices/${device.id}/latest`, async (route) => {
    await route.fulfill({
      status: 500,
      contentType: "application/json",
      body: JSON.stringify({ message: "最新读数不可用" }),
    });
  });

  await login(page);
  await page.goto(`/devices/${device.id}`);

  const card = page.getByTestId("device-overview");
  await expect(card).toContainText("最新读数加载失败：最新读数不可用");
  await expect(card).not.toContainText("暂无读数");
});

test("telemetry points failure is an error, not an empty reading", async ({
  page,
}) => {
  await page.route("**/api/v1/devices/*/points", async (route) => {
    await route.fulfill({
      status: 500,
      contentType: "application/json",
      body: JSON.stringify({ message: "测点服务不可用" }),
    });
  });

  await login(page);

  const card = page.getByTestId("card-telemetry");
  await expect(card).toContainText("测点加载失败：测点服务不可用");
  await expect(card).not.toContainText("暂无读数");
  await expect(card.getByRole("button", { name: "重试" })).toBeVisible();
});

test("telemetry series failure keeps the latest value and offers retry", async ({
  page,
}) => {
  await page.route("**/api/v1/telemetry/series*", async (route) => {
    await route.fulfill({
      status: 500,
      contentType: "application/json",
      body: JSON.stringify({ message: "趋势服务不可用" }),
    });
  });

  await login(page);

  const card = page.getByTestId("card-telemetry");
  await expect(card.getByTestId("telemetry-value")).toBeVisible({ timeout: 30_000 });
  await expect(card).toContainText("近 1 小时趋势加载失败：趋势服务不可用");
  await expect(card.getByRole("button", { name: "重试" })).toBeVisible();
});

test("overview caps the device table at eight rows and links to all devices", async ({
  page,
  request,
}) => {
  const headers = await apiHeaders(request);
  await apiJson<{ items: DeviceRow[] }>(request, headers, "/api/v1/devices");

  await login(page);

  // Other suites create and delete devices while this page is mounted, so the
  // rendered chip is the contract: rows and the hint derive from it.
  const countChip = page.getByTestId("devices-count-chip");
  const chipCount = parseRenderedCount(await countChip.innerText());
  const rowCount = Math.min(chipCount, 8);
  await expect(page.getByTestId("device-row")).toHaveCount(rowCount);

  const hint = page.getByTestId("devices-more");
  if (chipCount > 8) {
    await expect(hint).toBeVisible();
    await expect(hint).toContainText(`还有 ${chipCount - 8} 台设备`);
  } else {
    await expect(hint).toHaveCount(0);
  }

  await page
    .getByTestId("card-devices")
    .getByRole("link", { name: "全部设备" })
    .click();
  await expect(page).toHaveURL(/\/devices$/);
});

test("muted chips, kbd hints and login footer meet AA contrast", async ({
  page,
}) => {
  await login(page);
  await expect(page.getByTestId("devices-count-chip")).toBeVisible();
  const chipBackground: Rgb = [241, 245, 249]; // #f1f5f9

  const chipColors = await page.evaluate(() =>
    Array.from(document.querySelectorAll(".count-chip")).map(
      (element) => getComputedStyle(element).color,
    ),
  );
  expect(chipColors.length).toBeGreaterThan(0);
  for (const color of chipColors) {
    const [r, g, b] = parseRgb(color);
    expect(contrastRatio([r, g, b], chipBackground), color).toBeGreaterThanOrEqual(
      4.5,
    );
  }

  const kbdColors = await page.evaluate(() =>
    Array.from(document.querySelectorAll(".kbd")).map(
      (element) => getComputedStyle(element).color,
    ),
  );
  expect(kbdColors.length).toBeGreaterThan(0);
  for (const color of kbdColors) {
    const [r, g, b] = parseRgb(color);
    expect(contrastRatio([r, g, b], chipBackground), color).toBeGreaterThanOrEqual(
      4.5,
    );
  }

  await page.keyboard.press("Control+k");
  await expect(page.getByRole("dialog", { name: "命令面板" })).toBeVisible();
  const paletteKbd = await page.evaluate(() =>
    Array.from(document.querySelectorAll(".palette .kbd")).map(
      (element) => getComputedStyle(element).color,
    ),
  );
  expect(paletteKbd.length).toBeGreaterThan(0);
  for (const color of paletteKbd) {
    const [r, g, b] = parseRgb(color);
    expect(contrastRatio([r, g, b], chipBackground), color).toBeGreaterThanOrEqual(
      4.5,
    );
  }
  await page.keyboard.press("Escape");

  await page.goto("/login");
  const footer = await page.evaluate(() => {
    const text = document.querySelector(".brand-foot") as HTMLElement;
    const panel = document.querySelector(".login-brand") as HTMLElement;
    return {
      color: getComputedStyle(text).color,
      background: getComputedStyle(panel).backgroundColor,
    };
  });
  const [fr, fg, fb, alpha] = parseRgb(footer.color);
  const [br, bg, bb] = parseRgb(footer.background);
  const blended: Rgb = [
    alpha * fr + (1 - alpha) * br,
    alpha * fg + (1 - alpha) * bg,
    alpha * fb + (1 - alpha) * bb,
  ];
  expect(
    contrastRatio(blended, [br, bg, bb]),
    `${footer.color} over ${footer.background}`,
  ).toBeGreaterThanOrEqual(4.5);
});

test("telemetry hero keeps a skeleton while the initial device selection probes", async ({
  page,
}) => {
  let firstProbe = true;
  await page.route("**/api/v1/devices/*/latest", async (route) => {
    if (firstProbe) {
      firstProbe = false;
      await new Promise((resolve) => setTimeout(resolve, 800));
    }
    await route.continue();
  });

  await login(page);

  const card = page.getByTestId("card-telemetry");
  await expect(page.getByTestId("device-select")).toBeVisible();
  await expect(card.getByRole("status")).toBeVisible();
  await expect(card.getByTestId("telemetry-value")).toBeVisible({
    timeout: 30_000,
  });
});

test("reloading during an in-flight probe never leaves the telemetry skeleton stuck", async ({
  page,
}) => {
  await page.route("**/api/v1/devices/*/latest", async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 1500));
    await route.fulfill({
      json: {
        items: [
          {
            point_code: "T01",
            point_name: "温度",
            unit: "°C",
            value: 42.5,
            quality: 0,
            device_ts: "2026-11-23T00:00:00Z",
            received_ts: "2026-11-23T00:00:00Z",
          },
        ],
      },
    });
  });

  await login(page);

  const card = page.getByTestId("card-telemetry");
  const select = page.getByTestId("device-select");
  await expect(select).toBeVisible();

  // Pick a device while the initial probes are still in flight, then force a
  // full reload before they settle. The new run reuses the explicit choice and
  // the old probe's `finally` is skipped.
  await select.click();
  const options = page.locator(".el-select-dropdown:visible [role=option]");
  const optionCount = await options.count();
  await options.nth(optionCount > 1 ? 1 : 0).click();
  await page.getByRole("button", { name: "刷新" }).click();

  await expect(card.getByTestId("telemetry-value")).toContainText("42.5", {
    timeout: 10_000,
  });
  await expect(card.getByRole("status")).toHaveCount(0);
});

test("non-numeric latest readings render with an explicit hint", async ({ page }) => {
  await page.route("**/api/v1/devices/*/latest", async (route) => {
    await route.fulfill({
      json: {
        items: [
          {
            point_code: "MODE",
            point_name: "运行模式",
            unit: null,
            value: "自动",
            quality: 0,
            device_ts: "2026-11-23T00:00:00Z",
            received_ts: "2026-11-23T00:00:00Z",
          },
        ],
      },
    });
  });

  await login(page);

  const card = page.getByTestId("card-telemetry");
  await expect(card.getByTestId("telemetry-value")).toContainText("自动");
  await expect(card).toContainText("运行模式");
  await expect(card.getByTestId("telemetry-non-numeric")).toHaveText("非数值");
  await expect(card).not.toContainText("暂无读数");
});

test("alerts card distinguishes no active alarms from active alarms", async ({
  page,
}) => {
  let mode: "empty" | "active" = "empty";
  await page.route("**/api/v1/alarms**", async (route) => {
    if (mode === "empty") {
      await route.fulfill({
        json: { items: [], total: 0, page: 1, limit: 5 },
      });
      return;
    }
    await route.fulfill({
      json: {
        items: [
          {
            id: 880001,
            rule_id: 1,
            device_id: 1,
            asset_id: null,
            asset_name: null,
            severity: "critical",
            status: "active",
            message: "入口温度超限",
            labels: {},
            first_triggered_at: "2026-11-23T00:00:00Z",
            last_triggered_at: "2026-11-23T00:00:00Z",
            count: 1,
            acknowledged_by: null,
            acknowledged_at: null,
            silenced_until: null,
            resolved_at: null,
            created_at: "2026-11-23T00:00:00Z",
          },
        ],
        total: 1,
        page: 1,
        limit: 5,
      },
    });
  });

  await login(page);

  const alerts = page.getByTestId("card-alerts");
  await expect(alerts).toContainText("暂无活动告警");

  mode = "active";
  await page.reload();
  await expect(alerts).toContainText("入口温度超限");
  await expect(alerts).not.toContainText("暂无活动告警");
});

test("status pills carry text for online, offline, disabled and driver states", async ({
  page,
}) => {
  await page.route("**/api/v1/devices", async (route) => {
    const response = await route.fetch();
    const body = (await response.json()) as { items: DeviceRow[] };
    const disabled: DeviceRow = {
      id: 999001,
      code: "E2E-DISABLED",
      name: "停用演示设备",
      site_id: null,
      lifecycle_status: "disabled",
      connectivity_status: "offline",
    };
    const online: DeviceRow = {
      id: 999002,
      code: "E2E-ONLINE",
      name: "在线演示设备",
      site_id: null,
      lifecycle_status: "active",
      connectivity_status: "online",
    };
    await route.fulfill({
      response,
      json: { ...body, items: [disabled, online] },
    });
  });

  await page.route("**/api/v1/driver-instances", async (route) => {
    await route.fulfill({
      json: {
        items: [
          {
            id: 99001,
            driver_id: 1,
            site_id: null,
            name: "演示运行驱动",
            config: {},
            status: "active",
            created_at: "2026-11-23T00:00:00Z",
          },
          {
            id: 99002,
            driver_id: 1,
            site_id: null,
            name: "演示异常驱动",
            config: {},
            status: "active",
            created_at: "2026-11-23T00:00:00Z",
          },
        ],
      },
    });
  });

  await page.route("**/api/v1/driver-instances/99001/health", async (route) => {
    await route.fulfill({
      json: {
        id: 1,
        driver_instance_id: 99001,
        status: "running",
        last_error: null,
        metrics: { interval: 5 },
        updated_at: "2026-11-23T00:00:00Z",
      },
    });
  });

  await page.route("**/api/v1/driver-instances/99002/health", async (route) => {
    await route.fulfill({
      json: {
        id: 2,
        driver_instance_id: 99002,
        status: "error",
        last_error: "连接超时",
        metrics: {},
        updated_at: "2026-11-23T00:00:00Z",
      },
    });
  });

  await page.route("**/api/v1/alarms**", async (route) => {
    await route.fulfill({
      json: {
        items: [
          {
            id: 880001,
            rule_id: 1,
            device_id: 1,
            asset_id: null,
            asset_name: null,
            severity: "critical",
            status: "active",
            message: "严重演示告警",
            labels: {},
            first_triggered_at: "2026-11-23T00:00:00Z",
            last_triggered_at: "2026-11-23T00:00:00Z",
            count: 1,
            acknowledged_by: null,
            acknowledged_at: null,
            silenced_until: null,
            resolved_at: null,
            created_at: "2026-11-23T00:00:00Z",
          },
          {
            id: 880002,
            rule_id: 1,
            device_id: 1,
            asset_id: null,
            asset_name: null,
            severity: "warning",
            status: "active",
            message: "警告演示告警",
            labels: {},
            first_triggered_at: "2026-11-23T00:00:00Z",
            last_triggered_at: "2026-11-23T00:00:00Z",
            count: 1,
            acknowledged_by: null,
            acknowledged_at: null,
            silenced_until: null,
            resolved_at: null,
            created_at: "2026-11-23T00:00:00Z",
          },
        ],
        total: 2,
        page: 1,
        limit: 5,
      },
    });
  });

  await login(page);

  const alerts = page.getByTestId("card-alerts");
  await expect(alerts).toContainText("严重演示告警");
  await expect(alerts).toContainText("警告演示告警");

  const drivers = page.getByTestId("card-drivers");
  await expect(drivers).toContainText("运行中");
  await expect(drivers).toContainText("异常");
  await expect(drivers).toContainText("轮询间隔 5 秒");

  // Seed devices keep at least one online pill in the table.
  await expect(
    page.locator(".status-pill").filter({ hasText: "在线" }).first(),
  ).toBeVisible();

  const pills = page.locator(".status-pill");
  const count = await pills.count();
  expect(count).toBeGreaterThan(0);
  for (let index = 0; index < count; index += 1) {
    expect(
      (await pills.nth(index).innerText()).trim().length,
      `status pill ${index} has text`,
    ).toBeGreaterThan(0);
  }
});

test("workspace tabs pin the landing page and offer close others and close all", async ({
  page,
}) => {
  await login(page);

  const headings: Record<string, string> = {
    "/devices": "设备",
    "/products": "产品",
    "/alarms": "告警",
  };
  for (const [route, heading] of Object.entries(headings)) {
    await page.goto(route);
    // A full page load only syncs its tab once the view mounts.
    await expect(
      page.getByRole("heading", { name: heading, level: 1 }),
    ).toBeVisible();
  }
  const tabs = page.getByTestId("workspace-tabs");
  await expect(tabs).toContainText("总览");
  await expect(tabs).toContainText("设备");
  await expect(tabs).toContainText("产品");
  await expect(tabs).toContainText("告警");

  // The landing tab is pinned, so it has no close control at all.
  await expect(
    tabs.getByRole("button", { name: "关闭 总览" }),
  ).toHaveCount(0);

  await page.getByTestId("workspace-tabs-more").click();
  await page.getByRole("menuitem", { name: "关闭其他" }).click();
  await expect(tabs).toContainText("总览");
  await expect(tabs).toContainText("告警");
  await expect(tabs.getByRole("button", { name: "关闭 设备" })).toHaveCount(0);

  await page.getByTestId("workspace-tabs-more").click();
  await page.getByRole("menuitem", { name: "关闭全部" }).click();
  await expect(page).toHaveURL(/\/overview$/);
  await expect(tabs.getByRole("button", { name: "总览", exact: true })).toBeVisible();
  await expect(tabs.getByRole("button", { name: "关闭 告警" })).toHaveCount(0);
});

test("overview shows a getting-started checklist while the tenant is empty", async ({
  page,
}) => {
  const paths = [
    /\/api\/v1\/products$/,
    /\/api\/v1\/devices(\?.*)?$/,
    /\/api\/v1\/driver-instances$/,
    /\/api\/v1\/rules$/,
    /\/api\/v1\/dashboards$/,
  ];
  for (const path of paths) {
    await page.route(path, (route) =>
      route.fulfill({ json: { items: [], total: 0 } }),
    );
  }

  await login(page);

  const card = page.getByTestId("getting-started");
  await expect(card).toBeVisible();
  await expect(card).toContainText("已完成 0 / 5");
  await expect(card.getByRole("link", { name: "去创建" }).first()).toHaveAttribute(
    "href",
    "/products",
  );
  await expect(card.getByRole("link", { name: "去接入" })).toHaveAttribute(
    "href",
    "/collectors",
  );
});

test("overview hides the checklist once every step is done", async ({ page }) => {
  const paths = [
    /\/api\/v1\/products$/,
    /\/api\/v1\/devices(\?.*)?$/,
    /\/api\/v1\/driver-instances$/,
    /\/api\/v1\/rules$/,
    /\/api\/v1\/dashboards$/,
  ];
  for (const path of paths) {
    await page.route(path, (route) =>
      route.fulfill({ json: { items: [{ id: 1 }], total: 1 } }),
    );
  }

  await login(page);

  await expect(page.getByTestId("getting-started")).toHaveCount(0);

  // The header keeps an explicit entry so the checklist is still reachable.
  await page.getByRole("link", { name: "开始使用" }).click();
  await expect(page.getByTestId("getting-started")).toBeVisible();
  await expect(page).toHaveURL(/guide=1/);
});
