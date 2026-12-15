import { expect, test, type Page } from "@playwright/test";

/**
 * Rule builder authoring helpers with a mocked control plane.
 *
 * The test exercises the local builder: templates, undo/redo, the JSON/YAML
 * document view, condition duplication and the note persisted in the payload.
 * It also expands one execution row to assert the server summary is rendered
 * as formatted JSON without raw telemetry.
 */

const ADMIN_ME = {
  id: 1,
  username: "admin",
  email: "admin@example.com",
  status: "active",
  tenant_id: 1,
  tenant_code: "acme",
  tenant_name: "Acme",
  is_platform_admin: false,
  permissions: [
    "rule.rule.read",
    "rule.rule.write",
    "overview.overview.read",
  ],
  scope: {
    site_ids: null,
    asset_ids: null,
    device_ids: null,
    group_ids: null,
  },
};

interface MockRule {
  id: number;
  name: string;
  note: string | null;
  enabled: boolean;
  severity: string;
  trigger: Record<string, unknown>;
  condition: Record<string, unknown>;
  actions: unknown[];
  created_at: string;
  created_by: number | null;
  updated_at: string;
}

interface CapturedRequest {
  method: string;
  path: string;
  body: unknown;
}

async function mockRuleConsole(
  page: Page,
): Promise<{ rules: MockRule[]; requests: CapturedRequest[] }> {
  const rules: MockRule[] = [
    {
      id: 1,
      name: "现有高温规则",
      note: null,
      enabled: true,
      severity: "warning",
      trigger: { type: "telemetry", device_ids: [], point_code: "T01" },
      condition: {
        logic: "all",
        conditions: [{ field: "value", op: "gt", value: 80 }],
        labels: {},
      },
      actions: [{ type: "alarm", severity: "warning", message: "高温 {value}" }],
      created_at: "2026-11-26T08:00:00Z",
      created_by: 1,
      updated_at: "2026-11-26T08:00:00Z",
    },
  ];
  const requests: CapturedRequest[] = [];

  await page.addInitScript(() => {
    localStorage.setItem("induhub_token", "e2e-mock-token");
  });

  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const method = request.method();
    const path = new URL(request.url()).pathname;
    let body: unknown = null;
    if (method === "POST" || method === "PUT") {
      try {
        body = request.postDataJSON();
      } catch {
        body = null;
      }
    }
    if (!path.endsWith("/api/v1/me")) {
      requests.push({ method, path, body });
    }

    const json = (status: number, payload: unknown) =>
      route.fulfill({
        status,
        contentType: "application/json",
        body: JSON.stringify(payload),
      });
    const pageOf = <T>(items: T[]) => ({
      items,
      total: items.length,
      page: 1,
      page_size: 20,
      limit: 20,
    });

    if (path.endsWith("/api/v1/me")) {
      return json(200, ADMIN_ME);
    }
    if (path === "/api/v1/rules/simulate" && method === "POST") {
      return json(200, {
        matched: true,
        trigger_matched: true,
        message: "高温 90",
        note: null,
        conditions: [
          {
            field: "value",
            op: "gt",
            matched: true,
            expected: 80,
            actual: 90,
          },
        ],
        actions: [{ type: "alarm", summary: "critical: 高温 90" }],
        would_create_alarm: true,
        side_effects: false,
        summary: "当 点位 T01 满足 value > 80 时, 生成严重告警「高温 {value}」。",
        affected_devices: [
          { id: 1, code: "DEV-1", name: "演示设备" },
        ],
      });
    }
    if (path === "/api/v1/rules" && method === "GET") {
      return json(200, pageOf(rules));
    }
    if (path === "/api/v1/rules" && method === "POST") {
      const payload = (body ?? {}) as Record<string, unknown>;
      const created: MockRule = {
        id: rules.length + 1,
        name: String(payload.name ?? ""),
        note: (payload.note as string | null | undefined) ?? null,
        enabled: payload.enabled !== false,
        severity: String(payload.severity ?? "warning"),
        trigger: (payload.trigger as Record<string, unknown>) ?? {},
        condition: (payload.condition as Record<string, unknown>) ?? {},
        actions: (payload.actions as unknown[]) ?? [],
        created_at: "2026-11-26T09:00:00Z",
        created_by: 1,
        updated_at: "2026-11-26T09:00:00Z",
      };
      rules.unshift(created);
      return json(201, created);
    }
    if (/^\/api\/v1\/rules\/\d+\/executions$/.test(path) && method === "GET") {
      return json(
        200,
        pageOf([
          {
            device_id: 7,
            matched: true,
            error: null,
            created_at: "2026-11-26T09:30:00Z",
            summary: {
              matched_conditions: [{ field: "value", op: "gt", matched: true }],
              actions: [{ type: "alarm", status: "skipped" }],
              duration_ms: 12,
            },
          },
        ]),
      );
    }
    if (path === "/api/v1/notification-channels") {
      return json(200, pageOf([]));
    }
    if (path === "/api/v1/device-groups") {
      return json(200, pageOf([]));
    }

    return json(200, pageOf([]));
  });

  return { rules, requests };
}

test("rule builder supports templates, history, documents and note payload", async ({
  page,
}) => {
  const mock = await mockRuleConsole(page);
  await page.goto("/system/rules");
  await expect(
    page.getByRole("heading", { name: "规则", level: 1 }),
  ).toBeVisible();

  // --- Open the builder and apply the high-temperature template -------------
  await page.getByTestId("rule-open-create").click();
  const builder = page.getByTestId("rule-builder-dialog");
  await expect(builder).toBeVisible();

  await builder.getByTestId("rule-templates").click();
  await page
    .locator(".el-dropdown-menu__item", { hasText: "高温告警" })
    .click();

  const nameInput = builder.getByTestId("rule-name");
  const noteInput = builder.getByTestId("rule-note");
  await expect(nameInput).toHaveValue("高温告警");
  await expect(noteInput).toHaveValue("遥测值大于 80 时触发严重告警。");
  await expect(builder.getByTestId("rule-severity")).toContainText("严重");

  // --- Edit the note, then undo and redo through the snapshot history -------
  await noteInput.fill("现场高温联锁");
  await builder.getByTestId("rule-undo").click();
  await expect(noteInput).toHaveValue("遥测值大于 80 时触发严重告警。");
  await builder.getByTestId("rule-redo").click();
  await expect(noteInput).toHaveValue("现场高温联锁");

  // Keyboard shortcuts drive the same history while focus is outside inputs.
  await page.keyboard.press("Control+z");
  await expect(noteInput).toHaveValue("遥测值大于 80 时触发严重告警。");
  await page.keyboard.press("Control+Shift+z");
  await expect(noteInput).toHaveValue("现场高温联锁");

  // --- Document dialog: JSON and YAML views of the same rule ---------------
  await builder.getByTestId("rule-document").click();
  const documentDialog = page.getByTestId("rule-document-dialog");
  await expect(documentDialog).toBeVisible();
  const documentText = documentDialog.getByTestId("rule-document-text");
  await expect(documentText).toHaveValue(/"name": "高温告警"/);
  await expect(documentText).toHaveValue(/"note": "现场高温联锁"/);

  await documentDialog.getByRole("tab", { name: "YAML" }).click();
  await expect(documentText).toHaveValue(/name: 高温告警/);
  await expect(documentText).toHaveValue(/note: 现场高温联锁/);
  await expect(documentText).not.toHaveValue(/^\s*\{/);

  await documentDialog.getByRole("tab", { name: "JSON" }).click();
  await expect(documentText).toHaveValue(/"name": "高温告警"/);
  const originalDocument = await documentText.inputValue();

  // Parse errors stay inside the dialog and never touch the builder.
  await documentText.fill("{not json");
  await documentDialog.getByTestId("rule-document-apply").click();
  await expect(
    documentDialog.getByTestId("rule-document-error"),
  ).toContainText("JSON 解析失败");
  await expect(documentDialog).toBeVisible();

  // Applying an edited document writes the form and is undoable.
  await documentText.fill(
    originalDocument.replace('"现场高温联锁"', '"文档编辑备注"'),
  );
  await documentDialog.getByTestId("rule-document-apply").click();
  await expect(documentDialog).toBeHidden();
  await expect(noteInput).toHaveValue("文档编辑备注");
  await builder.getByTestId("rule-undo").click();
  await expect(noteInput).toHaveValue("现场高温联锁");

  // --- Duplicate a condition row -------------------------------------------
  await expect(builder.getByTestId("rule-condition-row")).toHaveCount(1);
  await builder.getByTestId("rule-condition-duplicate-0").click();
  await expect(builder.getByTestId("rule-condition-row")).toHaveCount(2);

  // --- Save and assert the note and duplicated condition in the payload ----
  await builder.getByTestId("rule-save").click();
  await expect(builder).toBeHidden();
  await expect(
    page.getByTestId("rule-row").filter({ hasText: "高温告警" }),
  ).toBeVisible();

  const createRequest = mock.requests.find(
    (item) => item.method === "POST" && item.path === "/api/v1/rules",
  );
  expect(createRequest).toBeTruthy();
  expect(createRequest?.body).toMatchObject({
    name: "高温告警",
    note: "现场高温联锁",
    severity: "critical",
    enabled: true,
    trigger: { type: "telemetry" },
    condition: {
      logic: "all",
      conditions: [
        { field: "value", op: "gt", value: 80 },
        { field: "value", op: "gt", value: 80 },
      ],
    },
    actions: [
      {
        type: "alarm",
        severity: "critical",
        message: "温度过高：{value}",
      },
    ],
  });

  // --- Execution drawer expands the stored summary -------------------------
  const createdRow = page
    .getByTestId("rule-row")
    .filter({ hasText: "高温告警" });
  await createdRow.getByTestId("rule-more").click();
  await page.locator(".el-dropdown-menu:visible").getByTestId("rule-executions").click();
  const drawer = page.getByTestId("rule-executions-drawer");
  await expect(drawer).toBeVisible();
  await expect(drawer.getByTestId("rule-execution-row")).toHaveCount(1);

  const executionRow = drawer.getByTestId("rule-execution-row").first();
  await expect(
    drawer.getByTestId("rule-execution-detail-block"),
  ).toHaveCount(0);
  await executionRow.getByTestId("rule-execution-detail").click();
  const detail = drawer.getByTestId("rule-execution-detail-block");
  await expect(detail).toBeVisible();
  await expect(detail).toContainText("duration_ms");
  await expect(detail).toContainText("matched_conditions");
  await expect(detail).toContainText("不含原始遥测");
  await expect(detail).toContainText("#7");

  expect(mock.rules[0].name).toBe("高温告警");
});

test("rule builder summarizes and simulates an unsaved rule", async ({ page }) => {
  await mockRuleConsole(page);
  await page.goto("/system/rules");
  await page.getByTestId("rule-open-create").click();
  const builder = page.getByTestId("rule-builder-dialog");
  await builder.getByTestId("rule-templates").click();
  await page
    .locator(".el-dropdown-menu__item", { hasText: "高温告警" })
    .click();

  await expect(builder.getByTestId("rule-summary")).toContainText("当 ");
  await expect(builder.getByTestId("rule-summary")).toContainText("生成");

  await builder.getByTestId("rule-simulate").click();
  const drawer = page.getByTestId("rule-simulate-drawer");
  await expect(drawer).toBeVisible();
  await drawer.getByTestId("rule-simulate-run").click();
  await expect(drawer.getByTestId("rule-simulate-summary")).toContainText("当 ");
  await expect(drawer.getByTestId("rule-simulate-conditions")).toContainText(
    "实际 90",
  );
  await expect(drawer.getByTestId("rule-simulate-actions")).toContainText(
    "critical: 高温 90",
  );
  await expect(drawer.getByTestId("rule-simulate-devices")).toContainText(
    "演示设备",
  );
});
