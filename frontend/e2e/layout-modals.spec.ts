import { expect, test, type Page } from "@playwright/test";

const CASES: Array<{
  name: string;
  path: string;
  selector: string;
  prepare?: (page: Page) => Promise<void>;
}> = [
  {
    name: "collector create",
    path: "/collectors",
    selector: '[data-testid="collector-create-open"]',
  },
  {
    name: "collector tag create",
    path: "/collectors",
    selector: '[data-testid="tag-add-open"]',
    prepare: async (page) => {
      await page.getByTestId("collector-row").first().click();
      await page.waitForURL(/\/collectors\/\d+/);
      await page.waitForTimeout(300);
    },
  },
  {
    name: "collector tag import",
    path: "/collectors",
    selector: '[data-testid="tag-import-open"]',
    prepare: async (page) => {
      await page.getByTestId("collector-row").first().click();
      await page.waitForURL(/\/collectors\/\d+/);
      await page.waitForTimeout(300);
    },
  },
  {
    name: "collector history",
    path: "/collectors",
    selector: '[data-testid="collector-history-open"]',
    prepare: async (page) => {
      await page.getByTestId("collector-row").first().click();
      await page.waitForURL(/\/collectors\/\d+/);
      await page.waitForTimeout(300);
    },
  },
  {
    name: "collector retention",
    path: "/collectors",
    selector: '[data-testid="collector-retention-open"]',
    prepare: async (page) => {
      await page.getByTestId("collector-row").first().click();
      await page.waitForURL(/\/collectors\/\d+/);
      await page.waitForTimeout(300);
    },
  },
  {
    name: "tag scan",
    path: "/collectors",
    selector: '[data-testid="tag-scan-open"]',
    prepare: async (page) => {
      const rows = page.getByTestId("collector-row");
      const buttons = page.getByTestId("collector-tags");
      await rows
        .first()
        .waitFor({ state: "visible", timeout: 8000 })
        .catch(() => undefined);
      const count = await rows.count();
      let opened = false;
      for (let index = 0; index < count; index += 1) {
        const text = await rows.nth(index).innerText();
        if (/S7|Modbus|OPC|HTTP|MQTT/i.test(text)) {
          await buttons.nth(index).click();
          opened = true;
          break;
        }
      }
      if (!opened && count > 0) await buttons.first().click();
      await page.waitForURL(/\/collectors\/\d+/);
      await page.waitForTimeout(300);
    },
  },
  {
    name: "alarm detail drawer",
    path: "/alarms",
    selector: '[data-testid="alarm-detail"]',
    prepare: async (page) => {
      await page.waitForTimeout(400);
    },
  },
  {
    name: "connection create",
    path: "/connections",
    selector: '[data-testid="channel-open-create"]',
    prepare: async (page) => {
      await page.getByRole("tab", { name: "连接通道" }).click();
      await page.waitForTimeout(200);
    },
  },
  { name: "driver gallery", path: "/connections", selector: '[data-testid="driver-gallery-open"]' },
  { name: "dashboard create", path: "/dashboards", selector: '[data-testid="dashboard-create-open"]' },
  { name: "device import", path: "/devices", selector: '[data-testid="device-import-open"]' },
  { name: "device onboarding", path: "/devices", selector: '[data-testid="device-onboarding-open"]' },
  { name: "asset create", path: "/assets", selector: 'button:has-text("添加根资产")' },
  { name: "user create", path: "/admin/users", selector: 'button:has-text("新建用户")' },
  { name: "role create", path: "/admin/roles", selector: 'button:has-text("新建角色")' },
  { name: "api key create", path: "/admin/api-keys", selector: '[data-testid="open-create-api-key"]' },
  { name: "channel create", path: "/admin/channels", selector: '[data-testid="channel-open-create"]' },
  { name: "sso create", path: "/admin/sso", selector: 'button:has-text("新建提供方")' },
  { name: "report create", path: "/reports", selector: 'button:has-text("新增报表")' },
  { name: "maintenance window", path: "/alarm-ops", selector: 'button:has-text("新增维护窗口")' },
  {
    name: "escalation policy",
    path: "/alarm-ops",
    selector: 'button:has-text("新增升级策略")',
    prepare: async (page) => {
      await page.locator(".tab-button", { hasText: "升级策略" }).click();
      await page.waitForTimeout(200);
    },
  },
  {
    name: "on-call schedule",
    path: "/alarm-ops",
    selector: 'button:has-text("新增值班表")',
    prepare: async (page) => {
      await page.locator(".tab-button", { hasText: "值班表" }).click();
      await page.waitForTimeout(200);
    },
  },
  { name: "edge create", path: "/edge", selector: '[data-testid="edge-create-open"]' },
];

async function login(page: Page): Promise<void> {
  await page.goto("/login");
  await page.getByPlaceholder("用户名").fill("admin");
  await page.getByPlaceholder("密码").fill("admin123");
  await page.getByRole("button", { name: "登录" }).click();
  await expect(page.getByTestId("rail")).toBeVisible();
}

async function closeModal(page: Page): Promise<void> {
  await page.keyboard.press("Escape");
  await page.waitForTimeout(200);
  const confirm = page.locator(".el-message-box:visible");
  if (await confirm.count()) {
    await confirm.locator(".el-button--primary").click();
    await page.waitForTimeout(200);
  }
}

async function inspectModal(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const issues: string[] = [];
    const modal = [
      ...document.querySelectorAll<HTMLElement>(".el-dialog, .el-drawer"),
    ].find((element) => {
      const style = getComputedStyle(element);
      const rect = element.getBoundingClientRect();
      return (
        style.display !== "none" &&
        style.visibility !== "hidden" &&
        rect.width > 0 &&
        rect.height > 0
      );
    });
    if (!modal) return ["no visible modal"];
    const rect = modal.getBoundingClientRect();
    const viewportWidth = document.documentElement.clientWidth;
    const viewportHeight = window.innerHeight;
    if (rect.left < -1 || rect.right > viewportWidth + 1) {
      issues.push(`modal width ${rect.left}/${rect.right}/${viewportWidth}`);
    }
    if (rect.top < -1 || rect.bottom > viewportHeight + 1) {
      issues.push(`modal height ${rect.top}/${rect.bottom}/${viewportHeight}`);
    }
    const body = modal.querySelector<HTMLElement>(
      ".el-dialog__body, .el-drawer__body",
    );
    if (body) {
      if (body.scrollHeight > body.clientHeight + 2) {
        const overflow = getComputedStyle(body).overflowY;
        if (overflow !== "auto" && overflow !== "scroll") {
          issues.push(`modal body not scrollable (${overflow})`);
        }
      }
    }
    const footer = modal.querySelector<HTMLElement>(
      ".el-dialog__footer, .el-drawer__footer",
    );
    if (footer && footer.getBoundingClientRect().bottom > rect.bottom + 1) {
      issues.push("modal footer outside modal");
    }
    const scrolledOut = (element: HTMLElement) => {
      let parent = element.parentElement;
      while (parent) {
        const style = getComputedStyle(parent);
        if (
          (style.overflowY === "auto" || style.overflowY === "scroll") &&
          parent.scrollHeight > parent.clientHeight
        ) {
          const parentRect = parent.getBoundingClientRect();
          const rect = element.getBoundingClientRect();
          return rect.bottom < parentRect.top + 1 || rect.top > parentRect.bottom - 1;
        }
        parent = parent.parentElement;
      }
      return false;
    };
    const controls = [
      ...modal.querySelectorAll<HTMLElement>("input, textarea, button"),
    ].filter((element) => {
      const style = getComputedStyle(element);
      const r = element.getBoundingClientRect();
      if (
        style.display === "none" ||
        style.visibility === "hidden" ||
        style.opacity === "0" ||
        r.width < 8 ||
        r.height < 8 ||
        r.bottom < 0 ||
        r.top > window.innerHeight ||
        scrolledOut(element)
      ) {
        return false;
      }
      if (element.querySelector("input, textarea, button")) return false;
      if (
        element.tagName === "BUTTON" &&
        element.closest(".el-input, .el-select, .el-input-number, .el-checkbox, .el-switch")
      ) {
        return false;
      }
      return true;
    });
    for (const control of controls) {
      const r = control.getBoundingClientRect();
      if (r.right > rect.right + 1 || r.left < rect.left - 1) {
        issues.push(`control outside modal ${control.tagName}`);
        break;
      }
    }
    for (let i = 0; i < controls.length; i += 1) {
      for (let j = i + 1; j < controls.length; j += 1) {
        const a = controls[i].getBoundingClientRect();
        const b = controls[j].getBoundingClientRect();
        if (
          a.left < b.right - 1 &&
          b.left < a.right - 1 &&
          a.top < b.bottom - 1 &&
          b.top < a.bottom - 1
        ) {
          issues.push(`control overlap ${controls[i].tagName}/${controls[j].tagName}`);
        }
      }
    }
    return [...new Set(issues)];
  });
}

test.describe("modal layout audit", () => {
  test("all safe create dialogs stay usable at desktop and narrow widths", async ({
    page,
  }) => {
    test.setTimeout(420_000);
    await login(page);

    // Cases that need an existing collector are skipped on an empty tenant;
    // the create drawer opens from the header and still applies.
    await page.goto("/collectors", { waitUntil: "domcontentloaded" });
    await page.waitForTimeout(400);
    const hasCollector =
      (await page.getByTestId("collector-row").count()) > 0;
    await page.goto("/alarms", { waitUntil: "domcontentloaded" });
    await page.waitForTimeout(400);
    const hasAlarm = (await page.getByTestId("alarm-row").count()) > 0;
    const cases = CASES.filter((entry) => {
      if (!hasCollector && entry.path === "/collectors" && entry.name !== "collector create") {
        return false;
      }
      if (!hasAlarm && entry.name === "alarm detail drawer") return false;
      return true;
    });

    const failures: string[] = [];
    for (const width of [1440, 1024, 768]) {
      await page.setViewportSize({ width, height: 1000 });
      for (const entry of cases) {
        await page.goto(entry.path, { waitUntil: "domcontentloaded" });
        await page.waitForTimeout(250);
        if (entry.prepare) await entry.prepare(page);
        const trigger = page.locator(entry.selector).first();
        await trigger.waitFor({ state: "visible", timeout: 4000 }).catch(() => undefined);
        if (!(await trigger.isVisible().catch(() => false))) {
          failures.push(`${width} ${entry.name}: trigger missing`);
          continue;
        }
        await trigger.click();
        await page.waitForTimeout(350);
        const issues = await inspectModal(page);
        for (const issue of issues) {
          failures.push(`${width} ${entry.name}: ${issue}`);
        }
        await closeModal(page);
      }
    }
    expect(failures).toEqual([]);
  });
});
