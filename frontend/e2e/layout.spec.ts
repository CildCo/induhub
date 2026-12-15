import { expect, test, type Page } from "@playwright/test";

const ROUTES = [
  "/overview",
  "/alarms",
  "/alarm-ops",
  "/rules",
  "/rules/new",
  "/reports",
  "/approvals",
  "/dashboards",
  "/devices",
  "/products",
  "/sites",
  "/assets",
  "/groups",
  "/collectors",
  "/node-packages",
  "/connections",
  "/edge",
  "/ota",
  "/admin",
  "/admin/users",
  "/admin/roles",
  "/admin/api-keys",
  "/admin/sso",
  "/admin/channels",
  "/admin/retention",
  "/admin/audit",
  "/admin/health",
  "/admin/quota",
  "/admin/packages",
];

const WIDTHS = [1440, 1280, 1184, 1024, 768];

async function login(page: Page): Promise<void> {
  await page.goto("/login");
  await page.getByPlaceholder("用户名").fill("admin");
  await page.getByPlaceholder("密码").fill("admin123");
  await page.getByRole("button", { name: "登录" }).click();
  await expect(page.getByTestId("rail")).toBeVisible();
}

interface GeometryIssue {
  route: string;
  width: number;
  issue: string;
}

async function pageIssues(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const visible = (element: Element): boolean => {
      const style = getComputedStyle(element);
      const rect = element.getBoundingClientRect();
      return (
        style.display !== "none" &&
        style.visibility !== "hidden" &&
        rect.width > 0 &&
        rect.height > 0
      );
    };
    const issues: string[] = [];
    const root = document.documentElement;
    if (root.scrollWidth > root.clientWidth + 2) {
      issues.push(`page overflow ${root.scrollWidth}/${root.clientWidth}`);
    }
    document.querySelectorAll(".row-actions").forEach((group) => {
      const cell = group.closest("td");
      if (!cell) return;
      const buttons = [...group.children].filter(visible);
      for (let i = 0; i < buttons.length; i += 1) {
        for (let j = i + 1; j < buttons.length; j += 1) {
          const a = buttons[i].getBoundingClientRect();
          const b = buttons[j].getBoundingClientRect();
          if (
            a.left < b.right - 1 &&
            b.left < a.right - 1 &&
            a.top < b.bottom - 1 &&
            b.top < a.bottom - 1
          ) {
            issues.push(
              `button overlap ${buttons[i].textContent?.trim()} / ${buttons[j].textContent?.trim()}`,
            );
          }
        }
      }
      if (buttons.length > 1) {
        const lines = new Set(
          buttons.map((button) => Math.round(button.getBoundingClientRect().top)),
        );
        if (lines.size > 1) {
          issues.push(`action buttons wrapped into ${lines.size} lines`);
        }
      }
      const groupRect = group.getBoundingClientRect();
      const cellRect = cell.getBoundingClientRect();
      if (
        groupRect.right > cellRect.right + 1 ||
        groupRect.left < cellRect.left - 1
      ) {
        issues.push("action group exceeds table cell");
      }
      if (
        groupRect.bottom > cellRect.bottom + 1 ||
        groupRect.top < cellRect.top - 1
      ) {
        issues.push(
          `action group overflows its row by ${Math.round(groupRect.bottom - cellRect.bottom)}px`,
        );
      }
    });
    document.querySelectorAll("button").forEach((button) => {
      if (visible(button) && button.getBoundingClientRect().width < 8) {
        issues.push(`zero width button ${button.textContent?.trim()}`);
      }
    });
    // Element Plus draws the field border on its inner wrapper. A page-level
    // border on the component root would render a second frame around it.
    document
      .querySelectorAll(".el-select, .el-input, .el-input-number, .el-date-editor")
      .forEach((root) => {
        const rect = root.getBoundingClientRect();
        if (rect.width < 8 || rect.height < 8) return;
        const rootStyle = getComputedStyle(root);
        if (
          parseFloat(rootStyle.borderTopWidth) <= 0 ||
          rootStyle.borderTopStyle === "none"
        ) {
          return;
        }
        const inner = root.querySelector(
          ".el-select__wrapper, .el-input__wrapper, .el-textarea__inner",
        );
        if (!inner) return;
        const innerStyle = getComputedStyle(inner);
        const innerBorder =
          parseFloat(innerStyle.borderTopWidth) > 0 &&
          innerStyle.borderTopStyle !== "none";
        const innerShadow =
          innerStyle.boxShadow !== "none" && innerStyle.boxShadow !== "";
        if (innerBorder || innerShadow) {
          issues.push(
            `double border on ${String(root.className).split(" ")[0]}`,
          );
        }
      });
    return [...new Set(issues)];
  });
}

test.describe("layout audit", () => {
  test("all pages stay within the viewport and action buttons do not overlap", async ({
    page,
  }) => {
    test.setTimeout(300_000);
    await login(page);
    const issues: GeometryIssue[] = [];
    for (const width of WIDTHS) {
      await page.setViewportSize({ width, height: 1000 });
      for (const route of ROUTES) {
        await page.goto(route, { waitUntil: "domcontentloaded" });
        await page.waitForTimeout(200);
        for (const issue of await pageIssues(page)) {
          issues.push({ route, width, issue });
        }
      }
    }
    expect(issues).toEqual([]);
  });

  test("page tabs share one visual standard", async ({ page }) => {
    await login(page);
    const routes = [
      "/alarm-ops",
      "/collectors",
      "/connections",
      "/admin/audit",
      "/ota",
    ];
    const styles: Array<Record<string, string | number>> = [];
    for (const route of routes) {
      await page.goto(route, { waitUntil: "domcontentloaded" });
      const tab = page.locator(".detail-tabs .tab-button.is-active").first();
      await expect(tab, route).toBeVisible();
      styles.push(
        await tab.evaluate((element) => {
          const style = getComputedStyle(element);
          const strip = getComputedStyle(element.parentElement as HTMLElement);
          const rect = element.getBoundingClientRect();
          return {
            fontSize: style.fontSize,
            fontWeight: style.fontWeight,
            color: style.color,
            height: Math.round(rect.height),
            underline: style.borderBottomWidth,
            gap: strip.gap,
            rule: strip.borderBottomWidth,
          };
        }),
      );
    }
    for (const style of styles.slice(1)) {
      expect(style).toEqual(styles[0]);
    }
    expect(styles[0].fontSize).toBe("12px");
    expect(styles[0].fontWeight).toBe("600");
    expect(styles[0].height).toBe(40);
    expect(styles[0].underline).toBe("2px");
    expect(styles[0].gap).toBe("18px");
    expect(styles[0].rule).toBe("1px");
  });

  test("long form dialogs keep their footer inside the viewport", async ({
    page,
  }) => {
    await login(page);
    await page.setViewportSize({ width: 1366, height: 900 });
    await page.goto("/collectors", { waitUntil: "networkidle" });
    const first = page.getByTestId("collector-row").first();
    const rowCount = await page.getByTestId("collector-row").count();
    test.skip(
      rowCount === 0,
      "this environment has no collector to open the long tag form with",
    );
    await expect(first).toBeVisible();
    await first.click();
    await page.waitForURL(/\/collectors\/\d+/);
    await page.getByTestId("tag-add-open").click();
    const dialog = page.locator(".el-dialog").first();
    await expect(dialog).toBeVisible();
    const metrics = await dialog.evaluate((element) => {
      const body = element.querySelector(".el-dialog__body");
      const footer = element.querySelector(".el-dialog__footer");
      if (!body || !footer) throw new Error("dialog body or footer missing");
      return {
        bottom: element.getBoundingClientRect().bottom,
        footerBottom: footer.getBoundingClientRect().bottom,
        viewport: window.innerHeight,
        overflow: getComputedStyle(body).overflowY,
        scrollable: body.scrollHeight > body.clientHeight,
        bodyClient: body.clientHeight,
      };
    });
    expect(metrics.bottom).toBeLessThanOrEqual(metrics.viewport + 1);
    expect(metrics.footerBottom).toBeLessThanOrEqual(metrics.viewport + 1);
    expect(metrics.overflow).toBe("auto");
    expect(metrics.bodyClient).toBeGreaterThan(200);
    expect(metrics.scrollable).toBe(true);
  });
});
