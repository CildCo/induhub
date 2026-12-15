import {
  expect,
  test,
  type APIRequestContext,
  type Page,
} from "@playwright/test";

const PLATFORM_USERNAME = process.env.INDUHUB_PLATFORM_ADMIN_USERNAME ?? "";
const PLATFORM_PASSWORD = process.env.INDUHUB_PLATFORM_ADMIN_PASSWORD ?? "";
/**
 * The platform fixture is either fully configured or absent. A configured pair
 * that the server rejects is a test failure, never a silent skip.
 */
const PLATFORM_CONFIGURED =
  PLATFORM_USERNAME !== "" && PLATFORM_PASSWORD !== "";

async function loginAs(
  page: Page,
  username: string,
  password: string,
): Promise<void> {
  await page.goto("/login");
  await page.getByPlaceholder("用户名").fill(username);
  await page.getByPlaceholder("密码").fill(password);
  await page.getByRole("button", { name: "登录" }).click();
  // The landing page depends on the role (overview, system or tenants), so
  // wait for the authenticated shell instead of one fixed path.
  await expect(page.getByTestId("rail")).toBeVisible();
}

async function login(page: Page): Promise<void> {
  await loginAs(page, "admin", "admin123");
}

async function adminToken(request: APIRequestContext): Promise<string> {
  const response = await request.post("/api/v1/auth/login", {
    data: { username: "admin", password: "admin123" },
  });
  expect(response.ok()).toBeTruthy();
  return (await response.json()).access_token as string;
}

/**
 * Log in with the configured platform administrator fixture. Callers must gate
 * on `PLATFORM_CONFIGURED` at test declaration; an unset pair skips, while a
 * configured pair that fails here throws and fails the test. The password is
 * never logged or included in an assertion message.
 */
async function platformLoginToken(
  request: APIRequestContext,
): Promise<string> {
  if (!PLATFORM_CONFIGURED) {
    throw new Error(
      "platformLoginToken called without INDUHUB_PLATFORM_ADMIN_USERNAME/PASSWORD",
    );
  }
  const response = await request.post("/api/v1/auth/login", {
    data: { username: PLATFORM_USERNAME, password: PLATFORM_PASSWORD },
  });
  if (!response.ok()) {
    throw new Error(
      `Configured platform administrator login failed with HTTP ${response.status()}`,
    );
  }
  const body = (await response.json()) as { access_token?: unknown };
  if (typeof body.access_token !== "string" || !body.access_token) {
    throw new Error("Configured platform administrator login returned no token");
  }
  return body.access_token;
}

interface ApiAsset {
  id: number;
  parent_id: number | null;
  code: string;
  name: string;
  children?: ApiAsset[];
}

interface ProductRow {
  id: number;
  code: string;
  name: string;
}

interface GroupRow {
  id: number;
  code: string;
  name: string;
  description: string | null;
  created_at: string;
}

function flatten(nodes: ApiAsset[]): ApiAsset[] {
  const result: ApiAsset[] = [];
  const walk = (items: ApiAsset[]): void => {
    for (const item of items) {
      result.push(item);
      if (item.children?.length) walk(item.children);
    }
  };
  walk(nodes);
  return result;
}

async function confirmMessageBox(page: Page, label: string): Promise<void> {
  const box = page.locator(".el-message-box");
  await expect(box).toBeVisible();
  await box.getByRole("button", { name: label, exact: true }).click();
  await expect(box).toBeHidden();
}

async function confirmDelete(page: Page): Promise<void> {
  await confirmMessageBox(page, "删除");
}

/**
 * Wait until a page's heading is rendered and every data-backed card has
 * settled, so layout measurements see the real table widths rather than the
 * loading skeleton.
 */
async function waitForPageReady(
  page: Page,
  heading: string,
): Promise<void> {
  await expect(
    page.getByRole("heading", { name: heading, level: 1 }),
  ).toBeVisible();
  await expect(page.locator(".card-skeleton")).toHaveCount(0);
}

/** Fail with the page and width in the message when horizontal overflow exists. */
async function expectNoHorizontalOverflow(
  page: Page,
  label: string,
): Promise<void> {
  const metrics = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    innerWidth: window.innerWidth,
  }));
  expect(
    metrics.scrollWidth,
    `${label}: scrollWidth ${metrics.scrollWidth} exceeds viewport ${metrics.innerWidth}`,
  ).toBeLessThanOrEqual(metrics.innerWidth + 1);
}

test("sites, asset tree and asset types work through the admin UI", async ({
  page,
  request,
}) => {
  const suffix = Date.now();
  const siteCode = `E2E-ASSET-SITE-${suffix}`;
  const siteName = `E2E 资产站点 ${suffix}`;
  const typeCode = `E2E-TYPE-${suffix}`;
  const typeName = `E2E 类型 ${suffix}`;
  const rootCode = `E2E-ASSET-ROOT-${suffix}`;
  const rootName = `E2E 根资产 ${suffix}`;
  const child1Code = `E2E-ASSET-CHILD1-${suffix}`;
  const child1Name = `E2E 子资产一 ${suffix}`;
  const child1Renamed = `E2E 子资产一改 ${suffix}`;
  const child2Code = `E2E-ASSET-CHILD2-${suffix}`;
  const child2Name = `E2E 子资产二 ${suffix}`;

  await login(page);

  // P0-adjacent: create a site through the UI and open its assets.
  await page
    .getByTestId("rail")
    .getByRole("link", { name: "站点", exact: true })
    .click();
  await page.getByRole("button", { name: "新建站点" }).click();
  const siteDialog = page.getByRole("dialog");
  await siteDialog.getByPlaceholder("编码").fill(siteCode);
  await siteDialog.getByPlaceholder("名称").fill(siteName);
  await siteDialog.getByRole("button", { name: "保存" }).click();
  await expect(page.getByText(siteName)).toBeVisible();

  const siteRow = page.getByTestId("site-row").filter({ hasText: siteName });
  await siteRow.getByRole("button", { name: "查看资产" }).click();
  await expect(page).toHaveURL(/\/assets\?site_id=\d+/);
  await expect(page.getByRole("heading", { name: "资产树" })).toBeVisible();

  // Create an asset type, then use it on an asset.
  await page.getByRole("button", { name: "资产类型" }).click();
  const typeDialog = page.getByRole("dialog");
  await typeDialog.getByPlaceholder("编码").fill(typeCode);
  await typeDialog.getByPlaceholder("名称").fill(typeName);
  await typeDialog.getByRole("button", { name: "保存", exact: true }).click();
  await expect(typeDialog.getByText(typeName)).toBeVisible();

  // Editing then reopening starts a fresh create form.
  const createdTypeRow = typeDialog
    .locator(".type-row")
    .filter({ hasText: typeName });
  await createdTypeRow.getByRole("button", { name: "编辑" }).click();
  await expect(
    typeDialog.getByRole("button", { name: "保存修改" }),
  ).toBeVisible();
  await expect(typeDialog.getByPlaceholder("编码")).toHaveValue(typeCode);
  await expect(typeDialog.getByPlaceholder("名称")).toHaveValue(typeName);
  await typeDialog.getByRole("button", { name: "关闭" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);

  await page.getByRole("button", { name: "资产类型" }).click();
  let typeDialogReopened = page.getByRole("dialog");
  await expect(
    typeDialogReopened.getByRole("button", { name: "保存", exact: true }),
  ).toBeVisible();
  await expect(typeDialogReopened.getByPlaceholder("编码")).toHaveValue("");
  await expect(typeDialogReopened.getByPlaceholder("名称")).toHaveValue("");
  await typeDialogReopened.getByRole("button", { name: "关闭" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);

  // Add a root asset and pick the new type.
  await page.getByRole("button", { name: "添加根资产" }).click();
  let dialog = page.getByRole("dialog");
  await dialog.getByPlaceholder("编码").fill(rootCode);
  await dialog.getByPlaceholder("名称").fill(rootName);
  await dialog.locator(".el-select").click();
  await page.getByRole("option", { name: typeName }).click();
  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);

  const rootItem = page
    .getByRole("treeitem")
    .filter({ hasText: rootName })
    .last();
  await expect(rootItem).toBeVisible();

  // A referenced asset type cannot be deleted; the 409 must be surfaced.
  await page.getByRole("button", { name: "资产类型" }).click();
  const typeDialogAgain = page.getByRole("dialog");
  const typeRow = typeDialogAgain
    .locator(".type-row")
    .filter({ hasText: typeName });
  await typeRow.getByRole("button", { name: "删除" }).click();
  await confirmDelete(page);
  await expect(
    typeDialogAgain.getByText(/资产类型已被资产引用/),
  ).toBeVisible();
  await typeDialogAgain.getByRole("button", { name: "关闭" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);

  // Reopening after the 409 no longer shows the stale error or edit state.
  await page.getByRole("button", { name: "资产类型" }).click();
  typeDialogReopened = page.getByRole("dialog");
  await expect(
    typeDialogReopened.getByText(/资产类型已被资产引用/),
  ).toHaveCount(0);
  await expect(typeDialogReopened.getByPlaceholder("编码")).toHaveValue("");
  await expect(typeDialogReopened.getByPlaceholder("名称")).toHaveValue("");
  await expect(
    typeDialogReopened.getByRole("button", { name: "保存", exact: true }),
  ).toBeVisible();
  await typeDialogReopened.getByRole("button", { name: "关闭" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);

  // Deleting a type removes its row inside the still-open dialog; focus must
  // fall back into that dialog, not to the page behind it.
  const trashCode = `E2E-TYPE-TRASH-${suffix}`;
  const trashName = `E2E 临时类型 ${suffix}`;
  await page.getByRole("button", { name: "资产类型" }).click();
  const trashDialog = page.getByRole("dialog");
  await trashDialog.getByPlaceholder("编码").fill(trashCode);
  await trashDialog.getByPlaceholder("名称").fill(trashName);
  await trashDialog.getByRole("button", { name: "保存", exact: true }).click();
  const trashRow = trashDialog
    .locator(".type-row")
    .filter({ hasText: trashName });
  await expect(trashRow).toBeVisible();
  await trashRow.getByRole("button", { name: "删除" }).click();
  await confirmDelete(page);
  await expect(trashRow).toHaveCount(0);
  await expect(trashDialog).toBeVisible();
  await expect
    .poll(() =>
      trashDialog.evaluate((element) =>
        element.contains(document.activeElement),
      ),
    )
    .toBe(true);
  await trashDialog.getByRole("button", { name: "关闭" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);

  // Keyboard: focus the root, Tab to its action menu and open it.
  await rootItem.focus();
  await expect(rootItem).toBeFocused();
  await page.keyboard.press("Tab");
  const addChildAction = page.getByRole("button", {
    name: `更多操作：${rootName}`,
  });
  await expect(addChildAction).toBeFocused();
  await page.keyboard.press("Enter");
  await page.getByRole("menuitem", { name: "添加子资产" }).click();

  dialog = page.getByRole("dialog");
  await expect(dialog.getByText(`父资产`)).toBeVisible();
  await dialog.getByPlaceholder("编码").fill(child1Code);
  await dialog.getByPlaceholder("名称").fill(child1Name);
  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);

  await expect(
    page.getByRole("treeitem").filter({ hasText: child1Name }).last(),
  ).toBeVisible();

  // Keyboard again: the root now has an expander and an action button.
  await rootItem.focus();
  await expect(rootItem).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(addChildAction).toHaveAttribute("tabindex", "0");
  await page.keyboard.press("Tab");
  await page.keyboard.press("Tab");
  await expect(addChildAction).toBeFocused();
  await page.keyboard.press("Enter");
  await page.getByRole("menuitem", { name: "添加子资产" }).click();

  dialog = page.getByRole("dialog");
  await dialog.getByPlaceholder("编码").fill(child2Code);
  await dialog.getByPlaceholder("名称").fill(child2Name);
  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);

  const child1Item = page
    .getByRole("treeitem")
    .filter({ hasText: child1Name })
    .last();
  const child2Item = page
    .getByRole("treeitem")
    .filter({ hasText: child2Name })
    .last();
  await expect(child1Item).toBeVisible();
  await expect(child2Item).toBeVisible();
  await expect(child1Item).toHaveAttribute("aria-level", "2");

  // Rename a child from the detail panel.
  await child1Item.click();
  // The asset id is visible so it can be used as a role/scope binding target.
  await expect(page.getByTestId("asset-id")).toHaveText(/#\d+/);
  await page.getByRole("button", { name: "重命名", exact: true }).click();
  dialog = page.getByRole("dialog");
  await dialog.getByPlaceholder("名称").fill(child1Renamed);
  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);

  const renamedItem = page
    .getByRole("treeitem")
    .filter({ hasText: child1Renamed })
    .last();
  await expect(renamedItem).toBeVisible();

  // Successful move through the UI: child one under child two.
  await renamedItem.click();
  await page.getByRole("button", { name: "移动", exact: true }).click();
  dialog = page.getByRole("dialog");
  await dialog.locator(".el-select").click();
  await page
    .getByRole("option", { name: new RegExp(child2Name) })
    .click();
  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(renamedItem).toHaveAttribute("aria-level", "3");

  // The moving node's subtree is not offered (client-side exclusion).
  await child2Item.click();
  await page.getByRole("button", { name: "移动", exact: true }).click();
  dialog = page.getByRole("dialog");
  await dialog.locator(".el-select").click();
  await expect(page.getByRole("option").first()).toBeVisible();
  await expect(
    page.getByRole("option", { name: new RegExp(child1Renamed) }),
  ).toHaveCount(0);
  await page.keyboard.press("Escape");
  await dialog.getByRole("button", { name: "取消" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);

  // Fetch ids, then put the children back as siblings through the API and
  // reload so the stale-dialog scenario starts from the loaded tree.
  const token = await adminToken(request);
  const headers = { Authorization: `Bearer ${token}` };
  const siteId = Number(new URL(page.url()).searchParams.get("site_id"));
  const treeResponse = await request.get(
    `/api/v1/assets/tree?site_id=${siteId}`,
    { headers },
  );
  expect(treeResponse.ok()).toBeTruthy();
  const flat = flatten((await treeResponse.json()) as ApiAsset[]);
  const rootAsset = flat.find((asset) => asset.code === rootCode);
  const child1Asset = flat.find((asset) => asset.code === child1Code);
  const child2Asset = flat.find((asset) => asset.code === child2Code);
  expect(rootAsset).toBeTruthy();
  expect(child1Asset).toBeTruthy();
  expect(child2Asset).toBeTruthy();

  const moveBack = await request.put(`/api/v1/assets/${child1Asset!.id}`, {
    headers,
    data: { parent_id: rootAsset!.id },
  });
  expect(moveBack.ok()).toBeTruthy();
  await page.reload();
  await expect(page.getByRole("heading", { name: "资产树" })).toBeVisible();
  await page.getByRole("button", { name: `展开 ${rootName}` }).click();
  await expect(renamedItem).toHaveAttribute("aria-level", "2");
  await expect(child2Item).toHaveAttribute("aria-level", "2");

  // Stale move dialog: another actor moves the sibling under the node while
  // the dialog stays open; submitting the stale target must surface the
  // backend cycle error inside the dialog.
  await child2Item.click();
  await page.getByRole("button", { name: "移动", exact: true }).click();
  dialog = page.getByRole("dialog");
  await dialog.locator(".el-select").click();
  await expect(
    page.getByRole("option", { name: new RegExp(child1Renamed) }),
  ).toBeVisible();
  const concurrentMove = await request.put(
    `/api/v1/assets/${child1Asset!.id}`,
    { headers, data: { parent_id: child2Asset!.id } },
  );
  expect(concurrentMove.ok()).toBeTruthy();
  await page
    .getByRole("option", { name: new RegExp(child1Renamed) })
    .click();
  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  await expect(dialog.getByText(/资产层级不能成环/)).toBeVisible();
  await dialog.getByRole("button", { name: "取消" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);

  // Reload so the tree reflects the concurrent move (child two -> child one).
  await page.reload();
  await expect(page.getByRole("heading", { name: "资产树" })).toBeVisible();
  await page.getByRole("button", { name: `展开 ${rootName}` }).click();
  await page.getByRole("button", { name: `展开 ${child2Name}` }).click();
  await expect(renamedItem).toHaveAttribute("aria-level", "3");
  await expect(child2Item).toHaveAttribute("aria-level", "2");

  // Deleting a parent through the UI surfaces the children guard banner.
  await rootItem.click();
  await page.getByRole("button", { name: "删除", exact: true }).click();
  await confirmDelete(page);
  await expect(page.getByText("资产存在子资产")).toBeVisible();

  // Delete the leaves, then the root; the site is empty again.
  await renamedItem.click();
  await page.getByRole("button", { name: "删除", exact: true }).click();
  await confirmDelete(page);
  await expect(renamedItem).toHaveCount(0);

  await child2Item.click();
  await page.getByRole("button", { name: "删除", exact: true }).click();
  await confirmDelete(page);
  await expect(child2Item).toHaveCount(0);

  await rootItem.click();
  await page.getByRole("button", { name: "删除", exact: true }).click();
  await confirmDelete(page);
  await expect(page.getByText("该站点暂无资产")).toBeVisible();
});

test("device groups list, create, edit and duplicate code work through the UI", async ({
  page,
  request,
}) => {
  const suffix = Date.now();
  const groupCode = `E2E-GROUP-${suffix}`;
  const groupName = `E2E 分组 ${suffix}`;
  const renamedName = `E2E 分组改名 ${suffix}`;
  const description = `E2E 分组描述 ${suffix}`;

  const token = await adminToken(request);
  const headers = { Authorization: `Bearer ${token}` };
  const initialResponse = await request.get("/api/v1/device-groups", {
    headers,
  });
  expect(initialResponse.ok()).toBeTruthy();
  const initial = (await initialResponse.json()) as { items: GroupRow[] };

  await login(page);
  await page.goto("/groups");
  await expect(page).toHaveURL(/\/groups$/);
  await expect(
    page.getByRole("heading", { name: "设备分组", level: 1 }),
  ).toBeVisible();

  if (initial.items.length === 0) {
    await expect(
      page.getByTestId("groups-card").getByText("暂无设备分组"),
    ).toBeVisible();
  }

  await page.getByRole("button", { name: "新建分组" }).click();
  let dialog = page.getByRole("dialog");
  await expect(dialog.getByText("新建分组", { exact: true })).toBeVisible();
  await dialog.getByPlaceholder("编码").fill(groupCode);
  await dialog.getByPlaceholder("名称").fill(groupName);
  await dialog.getByPlaceholder("描述（可选）").fill(description);
  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);

  const row = page.getByTestId("group-row").filter({ hasText: groupCode });
  await expect(row).toBeVisible();
  await expect(row).toContainText(groupName);
  await expect(row).toContainText(description);
  await expect(row.getByTestId("group-count")).toHaveText("0");

  // Edit sends the changed name and keeps the rest of the row intact.
  await row.getByRole("button", { name: "编辑" }).click();
  dialog = page.getByRole("dialog");
  await expect(dialog.getByText("编辑分组", { exact: true })).toBeVisible();
  await expect(dialog.getByPlaceholder("编码")).toHaveValue(groupCode);
  await dialog.getByPlaceholder("名称").fill(renamedName);
  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);

  await expect(row).toContainText(renamedName);
  await expect(row).not.toContainText(groupName);

  // A duplicate code comes back as 409 and lands on the code field.
  await page.getByRole("button", { name: "新建分组" }).click();
  dialog = page.getByRole("dialog");
  await dialog.getByPlaceholder("编码").fill(groupCode);
  await dialog.getByPlaceholder("名称").fill(`${groupName} 副本`);
  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  await expect(dialog.getByText("设备分组编码已存在")).toBeVisible();
  await expect(page.getByRole("dialog")).toBeVisible();
  await dialog.getByRole("button", { name: "取消" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);

  await row.getByRole("button", { name: "删除" }).click();
  await confirmMessageBox(page, "删除");
  await expect(
    page.getByTestId("group-row").filter({ hasText: groupCode }),
  ).toHaveCount(0);

  const finalResponse = await request.get("/api/v1/device-groups", {
    headers,
  });
  const final = (await finalResponse.json()) as { items: GroupRow[] };
  if (final.items.length === 0) {
    await expect(
      page.getByTestId("groups-card").getByText("暂无设备分组"),
    ).toBeVisible();
  }
});

test("device group members are added from the picker and removed with confirm", async ({
  page,
  request,
}) => {
  const suffix = Date.now();
  const groupCode = `E2E-GROUP-M-${suffix}`;
  const groupName = `E2E 分组成员 ${suffix}`;
  const deviceCode = `E2E-GROUP-DEV-${suffix}`;
  const deviceName = `E2E 分组设备 ${suffix}`;

  const token = await adminToken(request);
  const headers = { Authorization: `Bearer ${token}` };

  const productsResponse = await request.get("/api/v1/products", { headers });
  expect(productsResponse.ok()).toBeTruthy();
  const products = (await productsResponse.json()) as { items: ProductRow[] };
  let productId = products.items[0]?.id;
  if (productId === undefined) {
    const createdProduct = await request.post("/api/v1/products", {
      headers,
      data: {
        code: `E2E-GROUP-PROD-${suffix}`,
        name: `E2E 分组产品 ${suffix}`,
      },
    });
    expect(createdProduct.ok()).toBeTruthy();
    productId = ((await createdProduct.json()) as ProductRow).id;
  }

  const deviceResponse = await request.post("/api/v1/devices", {
    headers,
    data: { code: deviceCode, name: deviceName, product_id: productId },
  });
  expect(deviceResponse.ok()).toBeTruthy();

  const groupResponse = await request.post("/api/v1/device-groups", {
    headers,
    data: { code: groupCode, name: groupName, description: null },
  });
  expect(groupResponse.ok()).toBeTruthy();

  await login(page);
  await page.goto("/groups");

  const row = page.getByTestId("group-row").filter({ hasText: groupCode });
  await expect(row).toBeVisible();
  await expect(row.getByTestId("group-count")).toHaveText("0");

  await row.getByRole("button", { name: "查看成员" }).click();
  const membersCard = page.getByTestId("members-card");
  await expect(membersCard).toBeVisible();
  await expect(membersCard.getByText("该分组暂无设备")).toBeVisible();

  await membersCard.getByRole("button", { name: "添加成员" }).click();
  const addDialog = page.getByRole("dialog");
  await expect(
    addDialog.getByText("添加分组成员", { exact: true }),
  ).toBeVisible();
  await expect(addDialog.locator(".el-select")).not.toHaveClass(
    /is-disabled/,
  );
  await addDialog.locator(".el-select").click();
  await page.getByRole("option", { name: new RegExp(deviceName) }).click();
  await addDialog.getByRole("button", { name: "添加", exact: true }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);

  const memberRow = membersCard
    .getByTestId("member-row")
    .filter({ hasText: deviceCode });
  await expect(memberRow).toBeVisible();
  await expect(memberRow).toContainText(deviceName);
  await expect(memberRow.locator(".status-pill")).toHaveCount(1);
  await expect(memberRow.locator(".status-text")).toContainText("离线");
  await expect(row.getByTestId("group-count")).toHaveText("1");
  await expect(membersCard.getByText("该分组暂无设备")).toHaveCount(0);

  await memberRow.getByRole("button", { name: "移除" }).click();
  await confirmMessageBox(page, "移除");
  await expect(membersCard.getByText("该分组暂无设备")).toBeVisible();
  await expect(row.getByTestId("group-count")).toHaveText("0");

  await row.getByRole("button", { name: "删除" }).click();
  await confirmMessageBox(page, "删除");
  await expect(
    page.getByTestId("group-row").filter({ hasText: groupCode }),
  ).toHaveCount(0);
});

test("drivers and driver instances register, start, stop and show health through the UI", async ({
  page,
}) => {
  const suffix = Date.now();
  const driverCode = `e2e-driver-${suffix}`;
  const driverName = `E2E 驱动 ${suffix}`;
  const checksum = `sha256:${suffix.toString(16).padStart(16, "0")}`;
  const instanceName = `E2E 实例 ${suffix}`;

  const manifest = {
    code: driverCode,
    name: driverName,
    version: "1.0.0",
    protocol: "http",
    config_schema: { type: "object", properties: {} },
    capabilities: ["poll"],
    resources: { cpu: "100m", memory: "128Mi" },
  };

  await login(page);
  await page.goto("/connections");
  await expect(
    page.getByRole("heading", { name: "连接", level: 1 }),
  ).toBeVisible();

  // Invalid JSON blocks submission without creating a row.
  await page.getByRole("button", { name: "注册驱动" }).click();
  let dialog = page.getByRole("dialog");
  await expect(dialog.getByText("注册驱动", { exact: true })).toBeVisible();
  await dialog.getByTestId("driver-advanced").click();
  await dialog.locator("textarea").fill("{ not valid json");
  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  await expect(dialog).toBeVisible();
  await expect(dialog.getByText(/JSON 语法/)).toBeVisible();
  await expect(
    page.getByTestId("driver-row").filter({ hasText: driverCode }),
  ).toHaveCount(0);

  // An invalid code is blocked client-side with a readable message.
  await dialog
    .locator("textarea")
    .fill(JSON.stringify({ ...manifest, code: "Bad_Code" }, null, 2));
  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  await expect(dialog.getByText(/清单 code/)).toBeVisible();
  await expect(
    page.getByTestId("driver-row").filter({ hasText: driverCode }),
  ).toHaveCount(0);

  // A manifest the client accepts but the server rejects maps details.field.
  await dialog
    .locator("textarea")
    .fill(JSON.stringify({ ...manifest, name: "N".repeat(140) }, null, 2));
  await dialog.getByTestId("driver-checksum").fill(checksum);
  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  await expect(dialog.getByText(/清单 name.*128/)).toBeVisible();

  // Register the synthetic driver.
  await dialog.locator("textarea").fill(JSON.stringify(manifest, null, 2));
  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);

  await page.getByRole("tab", { name: "驱动包" }).click();
  const driverRow = page
    .getByTestId("driver-row")
    .filter({ hasText: driverCode });
  await expect(driverRow).toBeVisible();
  await expect(driverRow).toContainText(driverName);
  await expect(driverRow).toContainText("1.0.0");
  await expect(driverRow).toContainText("http");

  // Create an instance with an empty object config.
  await page.getByRole("tab", { name: "驱动实例" }).click();
  await page.getByRole("button", { name: "高级：手动创建实例" }).click();
  dialog = page.getByRole("dialog");
  await expect(
    dialog.getByText("新建驱动实例", { exact: true }),
  ).toBeVisible();
  await dialog.locator(".el-select").first().click();
  await page.getByRole("option", { name: new RegExp(driverName) }).click();
  await dialog.getByPlaceholder("实例名称").fill(instanceName);
  await expect(dialog.locator("textarea")).toHaveValue("{}");
  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);

  const instanceRow = page
    .getByTestId("instance-row")
    .filter({ hasText: instanceName });
  await expect(instanceRow).toBeVisible();
  await expect(instanceRow.getByText(driverName)).toBeVisible();
  await expect(
    instanceRow.locator(".status-pill").filter({ hasText: "已停止" }),
  ).toBeVisible();

  // Health before the first start is an honest empty state.
  await instanceRow.getByRole("button", { name: "查看健康" }).click();
  const healthCard = page.getByTestId("health-card");
  await expect(healthCard).toContainText("暂无健康数据");
  await healthCard.getByRole("button", { name: "关闭" }).click();
  await expect(page.getByTestId("health-card")).toHaveCount(0);

  // Start: the row takes the authoritative response status.
  await instanceRow.getByRole("button", { name: "启动" }).click();
  await confirmMessageBox(page, "启动");
  await expect(
    instanceRow.locator(".status-pill").filter({ hasText: "运行中" }),
  ).toBeVisible();
  await expect(
    instanceRow.getByRole("button", { name: "启动" }),
  ).toBeDisabled();
  await expect(
    instanceRow.getByRole("button", { name: "停止" }),
  ).toBeEnabled();

  // Health now carries real data from the backend.
  await instanceRow.getByRole("button", { name: "查看健康" }).click();
  await expect(healthCard).toContainText("运行中");
  await expect(healthCard.getByTestId("health-metrics")).toContainText("{");
  await healthCard.getByRole("button", { name: "关闭" }).click();

  // Stop.
  await instanceRow.getByRole("button", { name: "停止" }).click();
  await confirmMessageBox(page, "停止");
  await expect(
    instanceRow.locator(".status-pill").filter({ hasText: "已停止" }),
  ).toBeVisible();
  await expect(
    instanceRow.getByRole("button", { name: "启动" }),
  ).toBeEnabled();
});

test("roles create through the permission picker and render permission chips", async ({
  page,
}) => {
  const suffix = Date.now();
  const code = `E2E-ROLE-${suffix}`;
  const name = `E2E 角色 ${suffix}`;

  await login(page);
  await page.goto("/system/roles");
  await expect(
    page.getByRole("heading", { name: "角色管理", level: 1 }),
  ).toBeVisible();

  await page.getByRole("button", { name: "新建角色" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText("新建角色", { exact: true })).toBeVisible();

  await dialog.getByPlaceholder("编码").fill(code);
  await dialog.getByPlaceholder("名称").fill(name);
  await dialog
    .getByRole("checkbox", { name: "product.product.read" })
    .check();
  await dialog.getByRole("checkbox", { name: "site.site.read" }).check();
  await dialog.getByRole("checkbox", { name: "device.device.read" }).check();
  await dialog.getByRole("checkbox", { name: "audit.event.read" }).check();
  await dialog.getByRole("checkbox", { name: "overview.overview.read" }).check();
  await expect(dialog.getByTestId("permission-count")).toContainText(
    "已选 5 项",
  );

  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByText(`已创建角色 ${name}`)).toBeVisible();

  const row = page.getByTestId("role-row").filter({ hasText: code });
  await expect(row).toBeVisible();
  await expect(row).toContainText(name);
  await expect(
    row
      .getByTestId("role-permissions")
      .locator(".perm-chip")
      .filter({ hasText: "product.product.read" }),
  ).toBeVisible();

  // The +N summary is a keyboard tab stop with the hidden permissions in its
  // accessible name, matching the API-key scope chips.
  const moreChip = row.getByTestId("role-permissions").locator(".perm-more");
  await expect(moreChip).toHaveText("+1");
  await expect(moreChip).toHaveAttribute("tabindex", "0");
  await expect(moreChip).toHaveAttribute(
    "aria-label",
    "另有 1 项权限：overview.overview.read",
  );
  await moreChip.focus();
  await expect(moreChip).toBeFocused();

  await expect(page.locator(".pagination-bar .summary")).toContainText(
    /共 \d+ 个角色/,
  );
});

test("users create, duplicate username 409 and assign a role with tenant scope", async ({
  page,
  request,
}) => {
  const suffix = Date.now();
  const username = `e2e-user-${suffix}`;
  const password = "Passw0rd-e2e";
  const email = `e2e-${suffix}@example.com`;
  const roleCode = `E2E-ASSIGN-${suffix}`;
  const roleName = `E2E 待分配角色 ${suffix}`;

  const token = await adminToken(request);
  const headers = { Authorization: `Bearer ${token}` };
  const roleResponse = await request.post("/api/v1/roles", {
    headers,
    data: {
      code: roleCode,
      name: roleName,
      permissions: ["product.product.read"],
    },
  });
  expect(roleResponse.status()).toBe(201);

  await login(page);
  await page.goto("/system/users");
  await expect(
    page.getByRole("heading", { name: "用户管理", level: 1 }),
  ).toBeVisible();

  // Create a user through the dialog.
  await page.getByRole("button", { name: "新建用户" }).click();
  let dialog = page.getByRole("dialog");
  await expect(dialog.getByText("新建用户", { exact: true })).toBeVisible();
  await dialog.getByPlaceholder("用户名").fill(username);
  await dialog.getByPlaceholder("密码").fill(password);
  await dialog.getByPlaceholder("邮箱（可选）").fill(email);
  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);

  const row = page.getByTestId("user-row").filter({ hasText: username });
  await expect(row).toBeVisible();
  await expect(row).toContainText(email);

  // A duplicate username is a field-level 409, not a generic failure.
  await page.getByRole("button", { name: "新建用户" }).click();
  dialog = page.getByRole("dialog");
  await dialog.getByPlaceholder("用户名").fill(username);
  await dialog.getByPlaceholder("密码").fill(password);
  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  await expect(dialog.getByText("用户名已存在")).toBeVisible();
  await expect(page.getByRole("dialog")).toBeVisible();
  await dialog.getByRole("button", { name: "取消" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);

  // Assign the role with the default tenant scope.
  await row.getByRole("button", { name: "分配角色" }).click();
  dialog = page.getByRole("dialog");
  await expect(dialog.locator(".dialog-hint")).toContainText(username);
  await expect(dialog.locator(".el-select")).toBeVisible();
  await expect(
    dialog.locator('select[aria-label="授权范围类型"]'),
  ).toHaveValue("tenant");
  await dialog.locator(".el-select").click();
  await page.getByRole("option", { name: new RegExp(roleName) }).click();
  await dialog
    .getByRole("button", { name: "分配角色", exact: true })
    .click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(
    page.getByText(`已为用户 ${username} 分配角色 ${roleName}`),
  ).toBeVisible();
});

test("API keys show their secret once, never in the list, and revoke through confirm", async ({
  page,
}) => {
  const suffix = Date.now();
  const keyName = `E2E API Key ${suffix}`;
  const emptyScopeName = `E2E 无权限 Key ${suffix}`;

  await login(page);
  await page.goto("/system/api-keys");
  await expect(
    page.getByRole("heading", { name: "API Key", level: 1 }),
  ).toBeVisible();

  const createButton = page.getByRole("button", { name: "新建 API Key" });

  // An empty name blocks submission in the dialog.
  await createButton.click();
  let dialog = page.getByRole("dialog");
  await expect(dialog.getByText("新建 API Key", { exact: true })).toBeVisible();
  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  await expect(dialog.getByText("请输入名称")).toBeVisible();
  await expect(page.getByRole("dialog")).toBeVisible();

  // Empty scopes are accepted by the backend, but the dialog warns that the
  // key will have no permissions rather than inventing a default scope.
  await dialog.getByTestId("api-key-name").fill(emptyScopeName);
  await expect(dialog.getByTestId("api-key-empty-scope-hint")).toBeVisible();
  await dialog.getByTestId("api-key-save").click();

  let secretDialog = page
    .getByRole("dialog")
    .filter({ hasText: "API Key 已创建" });
  await expect(secretDialog).toBeVisible();
  await expect(
    secretDialog.getByText("API Key 仅显示一次，请立即保存"),
  ).toBeVisible();
  const emptyScopeSecret = (
    await secretDialog.getByTestId("one-time-secret").inputValue()
  ).trim();
  expect(emptyScopeSecret.length).toBeGreaterThan(0);
  await secretDialog.getByRole("button", { name: "关闭" }).click();
  await expect(secretDialog).toBeHidden();

  const emptyRow = page
    .getByTestId("api-key-row")
    .filter({ hasText: emptyScopeName });
  await expect(emptyRow).toBeVisible();
  await expect(emptyRow).toContainText("无权限");
  await expect(emptyRow.getByTestId("api-key-status")).toContainText("有效");
  await expect(emptyRow.getByRole("button", { name: "撤销" })).toBeVisible();

  // Create the key under test with an exact product scope.
  await createButton.click();
  dialog = page.getByRole("dialog");
  await dialog.getByTestId("api-key-name").fill(keyName);
  await dialog
    .getByRole("checkbox", { name: "product.product.read" })
    .check();
  await expect(dialog.getByTestId("api-key-empty-scope-hint")).toHaveCount(0);
  await dialog.getByTestId("api-key-save").click();

  secretDialog = page
    .getByRole("dialog")
    .filter({ hasText: "API Key 已创建" });
  await expect(secretDialog).toBeVisible();
  await expect(
    secretDialog.getByText("API Key 仅显示一次，请立即保存"),
  ).toBeVisible();
  const keyText = (
    await secretDialog.getByTestId("one-time-secret").inputValue()
  ).trim();
  expect(keyText.length).toBeGreaterThan(0);
  const prefix = (
    await secretDialog.locator(".secret-prefix code").innerText()
  ).trim();
  expect(prefix.length).toBeGreaterThan(0);

  // The list is already loaded behind the modal and must never contain the
  // plaintext key. The key is only ever used as an `evaluate` argument.
  const listContainsSecret = await page
    .getByTestId("api-key-row")
    .evaluateAll(
      (rows, secret) =>
        rows.some((row) => (row.textContent ?? "").includes(secret)),
      keyText,
    );
  expect(listContainsSecret).toBe(false);

  await secretDialog.getByRole("button", { name: "关闭" }).click();
  await expect(secretDialog).toBeHidden();
  // Closing destroys the dialog content (including the input that held the
  // key) and hands focus back to the stable create trigger.
  await expect(page.getByTestId("one-time-secret")).toHaveCount(0);
  await expect(createButton).toBeFocused();
  // Closing drops the secret from the component and the DOM.
  const domContainsSecret = await page.evaluate(
    (secret) => document.body.innerText.includes(secret),
    keyText,
  );
  expect(domContainsSecret).toBe(false);
  const fieldContainsSecret = await page.evaluate(
    (secret) =>
      Array.from(
        document.querySelectorAll<HTMLInputElement | HTMLTextAreaElement>(
          "input, textarea",
        ),
      ).some((field) => field.value === secret),
    keyText,
  );
  expect(fieldContainsSecret).toBe(false);

  const row = page.getByTestId("api-key-row").filter({ hasText: keyName });
  await expect(row).toBeVisible();
  await expect(row.getByTestId("api-key-prefix")).toHaveText(prefix);
  await expect(row.getByTestId("api-key-scopes")).toContainText(
    "product.product.read",
  );
  const rowContainsSecret = await row.evaluate(
    (element, value) => (element.textContent ?? "").includes(value),
    keyText,
  );
  expect(rowContainsSecret).toBe(false);

  // Revoking goes through the shared destructive confirmation and refreshes
  // the row to the authoritative 已撤销 state.
  await row.getByRole("button", { name: "撤销" }).click();
  await confirmMessageBox(page, "撤销");
  await expect(row.getByTestId("api-key-status")).toContainText("已撤销");
  await expect(row.getByRole("button", { name: "撤销" })).toHaveCount(0);

  // The empty-scope probe key is revoked too so the test leaves no usable
  // credentials behind.
  await emptyRow.getByRole("button", { name: "撤销" }).click();
  await confirmMessageBox(page, "撤销");
  await expect(emptyRow.getByTestId("api-key-status")).toContainText("已撤销");
  await expect(emptyRow.getByRole("button", { name: "撤销" })).toHaveCount(0);
});

test("an in-flight API key issuance cannot be cancelled into a stale secret", async ({
  page,
}) => {
  const suffix = Date.now();
  const keyName = `E2E API Key Cancel ${suffix}`;

  await login(page);
  await page.goto("/system/api-keys");
  const createButton = page.getByRole("button", { name: "新建 API Key" });
  await createButton.click();

  let dialog = page.getByRole("dialog");
  await dialog.getByTestId("api-key-name").fill(keyName);
  await dialog
    .getByRole("checkbox", { name: "product.product.read" })
    .check();

  // Hold the POST open long enough to try every close path while saving.
  const createPattern = /\/api\/v1\/api-keys$/;
  await page.route(createPattern, async (route) => {
    if (route.request().method() !== "POST") return route.continue();
    await new Promise((resolve) => setTimeout(resolve, 1500));
    try {
      await route.continue();
    } catch {
      // The test may have torn down the page while the request was held.
    }
  });

  await dialog.getByTestId("api-key-save").click();
  await expect(dialog.getByTestId("api-key-save")).toHaveClass(/is-loading/);

  // Cancel is disabled, Esc is ignored by before-close, and the header X
  // cannot close the dialog while the issuance is in flight.
  const cancelButton = dialog.getByRole("button", { name: "取消" });
  await expect(cancelButton).toBeDisabled();
  await cancelButton.evaluate((element) =>
    (element as HTMLButtonElement).click(),
  );
  await page.keyboard.press("Escape");
  await expect(dialog).toBeVisible();
  const headerClose = dialog.locator(".el-dialog__headerbtn");
  if ((await headerClose.count()) > 0) {
    await headerClose.click();
    await expect(dialog).toBeVisible();
  }

  // The request resolves with the dialog still open, so the key is shown
  // once in the one-time surface.
  const secretDialog = page
    .getByRole("dialog")
    .filter({ hasText: "API Key 已创建" });
  await expect(secretDialog).toBeVisible({ timeout: 5000 });
  await expect(secretDialog).toHaveCount(1);
  await expect(page.getByTestId("one-time-secret")).toHaveCount(1);
  const keyText = (
    await secretDialog.getByTestId("one-time-secret").inputValue()
  ).trim();
  expect(keyText.length).toBeGreaterThan(0);

  await secretDialog.getByRole("button", { name: "关闭" }).click();
  await expect(secretDialog).toBeHidden();
  await expect(page.getByTestId("one-time-secret")).toHaveCount(0);
  await expect(createButton).toBeFocused();
  const fieldContainsSecret = await page.evaluate(
    (secret) =>
      Array.from(
        document.querySelectorAll<HTMLInputElement | HTMLTextAreaElement>(
          "input, textarea",
        ),
      ).some((field) => field.value === secret),
    keyText,
  );
  expect(fieldContainsSecret).toBe(false);

  await page.unroute(createPattern);

  // A later create dialog open/close must not reveal the consumed key.
  await createButton.click();
  dialog = page.getByRole("dialog");
  await expect(dialog.getByTestId("api-key-name")).toHaveValue("");
  await dialog.getByRole("button", { name: "取消" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(
    page.getByRole("dialog").filter({ hasText: "API Key 已创建" }),
  ).toHaveCount(0);
  await expect(page.getByTestId("one-time-secret")).toHaveCount(0);

  // Revoke the key issued by this test so no usable credential is left.
  const row = page.getByTestId("api-key-row").filter({ hasText: keyName });
  await expect(row).toBeVisible();
  await row.getByRole("button", { name: "撤销" }).click();
  await confirmMessageBox(page, "撤销");
  await expect(row.getByTestId("api-key-status")).toContainText("已撤销");
});

test("users pagination summary and controls match the server bounds", async ({
  page,
}) => {
  await login(page);
  await page.goto("/system/users");

  const summary = page.locator(".pagination-bar .summary");
  await expect(summary).toContainText(/共 \d+ 个用户/);
  const text = await summary.innerText();
  const total = Number(text.match(/共 (\d+) 个用户/)?.[1] ?? 0);
  expect(total).toBeGreaterThanOrEqual(1);

  const previous = page.getByRole("button", { name: "上一页" });
  const next = page.getByRole("button", { name: "下一页" });
  if (total <= 20) {
    // A single page has no pager controls at all.
    await expect(previous).toHaveCount(0);
    await expect(next).toHaveCount(0);
    return;
  }

  const totalPages = Math.ceil(total / 20);
  await expect(previous).toBeDisabled();
  await expect(next).toBeEnabled();
  await next.click();
  await expect(summary).toContainText(
    new RegExp(`第 2 / ${totalPages} 页 · 共 \d+ 个用户`),
  );
  await expect(previous).toBeEnabled();
  if (totalPages === 2) {
    await expect(next).toBeDisabled();
  } else {
    await expect(next).toBeEnabled();
  }
});

test("tenant administrators are redirected away from the platform tenant page", async ({
  page,
}) => {
  await login(page);
  await page.goto("/system/tenants");

  // The route guard owns this boundary now: a tenant account never renders
  // the tenant table or its platform notice.
  await expect(page).toHaveURL(/\/forbidden$/);
  await expect(page.getByTestId("forbidden-page")).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "无权限访问", level: 1 }),
  ).toBeVisible();
  await expect(page.getByTestId("tenant-row")).toHaveCount(0);
  await expect(page.getByText("暂无租户")).toHaveCount(0);
});

test("platform admin creates a tenant, maps duplicate code and toggles status with confirmations", async ({
  page,
  request,
}) => {
  test.skip(
    !PLATFORM_CONFIGURED,
    "INDUHUB_PLATFORM_ADMIN_USERNAME/PASSWORD not set",
  );
  // A configured but rejected fixture fails here instead of skipping.
  const platformToken = await platformLoginToken(request);

  const suffix = Date.now();
  const code = `e2e-tenant-${suffix}`;
  const name = `E2E 租户 ${suffix}`;
  const renamed = `E2E 租户改名 ${suffix}`;
  const adminUsername = `e2e-admin-${suffix}`;
  // A throwaway dev password for the created tenant admin; never logged.
  const adminPassword = `E2e-${suffix}-${Math.random()
    .toString(36)
    .slice(2, 10)}`;

  await loginAs(page, PLATFORM_USERNAME, PLATFORM_PASSWORD);
  await page.goto("/system/tenants");
  await expect(
    page.getByRole("heading", { name: "租户", level: 1 }),
  ).toBeVisible();
  await expect(page.getByTestId("tenants-forbidden")).toHaveCount(0);

  await page.getByRole("button", { name: "新建租户" }).click();
  let dialog = page.getByRole("dialog");
  await expect(dialog.getByText("新建租户", { exact: true })).toBeVisible();
  await expect(dialog.getByTestId("tenant-admin-warning")).toContainText(
    "将同时创建该租户的管理员账号",
  );
  await dialog.getByPlaceholder("编码").fill(code);
  await dialog.getByPlaceholder("名称").fill(name);
  await dialog.getByPlaceholder("管理员用户名").fill(adminUsername);
  await dialog.getByPlaceholder("管理员密码").fill(adminPassword);
  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);

  const row = page.getByTestId("tenant-row").filter({ hasText: code });
  await expect(row).toBeVisible();
  await expect(row).toContainText(name);
  await expect(row.locator(".status-pill")).toHaveText("启用");

  // The tenant ID is visible in the table so platform-audit filtering is
  // operable without guessing.
  const tenantListResponse = await request.get("/api/v1/tenants", {
    headers: { Authorization: `Bearer ${platformToken}` },
  });
  expect(tenantListResponse.ok()).toBeTruthy();
  const tenantItems = (await tenantListResponse.json()) as {
    items: { id: number; code: string }[];
  };
  const createdTenant = tenantItems.items.find((item) => item.code === code);
  expect(createdTenant).toBeTruthy();
  if (createdTenant) {
    await expect(row.getByTestId("tenant-id")).toHaveText(
      `#${createdTenant.id}`,
    );
  }

  // A duplicate code is a field-level 409, not a generic failure.
  await page.getByRole("button", { name: "新建租户" }).click();
  dialog = page.getByRole("dialog");
  await dialog.getByPlaceholder("编码").fill(code);
  await dialog.getByPlaceholder("名称").fill(`${name} 副本`);
  await dialog.getByPlaceholder("管理员用户名").fill(`${adminUsername}-2`);
  await dialog.getByPlaceholder("管理员密码").fill(adminPassword);
  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  await expect(dialog.getByText("租户编码已存在")).toBeVisible();
  await dialog.getByRole("button", { name: "取消" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);

  // Rename and disable; the status change goes through the shared
  // destructive confirmation, whose default focus is 取消.
  await row.getByRole("button", { name: "编辑" }).click();
  dialog = page.getByRole("dialog");
  await expect(dialog.getByText("编辑租户", { exact: true })).toBeVisible();
  await expect(dialog.getByPlaceholder("名称")).toHaveValue(name);
  await dialog.getByPlaceholder("名称").fill(renamed);
  await dialog.getByLabel("租户状态").click();
  await page
    .locator(".el-select-dropdown:visible")
    .getByRole("option", { name: "停用", exact: true })
    .click();
  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  await confirmMessageBox(page, "停用");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(row).toContainText(renamed);
  await expect(row.locator(".status-pill")).toHaveText("停用");

  // Re-enable with its own confirmation.
  await row.getByRole("button", { name: "编辑" }).click();
  dialog = page.getByRole("dialog");
  await dialog.getByLabel("租户状态").click();
  await page
    .locator(".el-select-dropdown:visible")
    .getByRole("option", { name: "启用", exact: true })
    .click();
  await dialog.getByRole("button", { name: "保存", exact: true }).click();
  await confirmMessageBox(page, "启用");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(row.locator(".status-pill")).toHaveText("启用");

  // The backend has no tenant delete endpoint, so the UI exposes no control.
  await expect(page.getByRole("button", { name: "删除" })).toHaveCount(0);
});

test("audit console shows tenant events, pagination, platform permission honesty and tenant filtering", async ({
  page,
  request,
}) => {
  const token = await adminToken(request);
  const headers = { Authorization: `Bearer ${token}` };
  const suffix = Date.now();

  // A write action guarantees at least one fresh audit event for this run.
  const productResponse = await request.post("/api/v1/products", {
    headers,
    data: {
      code: `E2E-AUDIT-${suffix}`,
      name: `E2E 审计产品 ${suffix}`,
    },
  });
  expect(productResponse.status()).toBe(201);

  await login(page);
  await page.goto("/system/audit");

  await expect(
    page.getByRole("heading", { name: "审计", level: 1 }),
  ).toBeVisible();
  const tenantTab = page.getByRole("tab", { name: "租户审计" });
  const platformTab = page.getByRole("tab", { name: "平台审计" });
  await expect(tenantTab).toHaveAttribute("aria-selected", "true");
  await expect(tenantTab).toHaveAttribute("tabindex", "0");
  await expect(platformTab).toHaveAttribute("tabindex", "-1");

  // The product POST performed above is recorded by the audit middleware.
  const tenantRows = page.getByTestId("tenant-audit-row");
  await expect(tenantRows.first()).toBeVisible();
  const creationRow = tenantRows
    .filter({ hasText: "POST /api/v1/products" })
    .first();
  await expect(creationRow).toBeVisible();
  await expect(creationRow.locator(".status-pill")).toHaveText(
    /成功|失败/,
  );

  // Pagination labels report the server's real page/total bounds.
  const tenantPanel = page.locator("#audit-panel-tenant");
  const summary = tenantPanel.locator(".pagination-bar .summary");
  await expect(summary).toContainText(/第 \d+ \/ \d+ 页 · 共 \d+ 条记录/);
  const summaryText = await summary.innerText();
  const match = summaryText.match(/第 (\d+) \/ (\d+) 页 · 共 (\d+) 条记录/);
  expect(match, "pagination summary shape").not.toBeNull();
  if (match !== null) {
    const current = Number(match[1]);
    const totalPages = Number(match[2]);
    const total = Number(match[3]);
    expect(current).toBe(1);
    expect(total).toBeGreaterThanOrEqual(1);
    if (totalPages > 1) {
      await page.getByRole("button", { name: "下一页" }).click();
      await expect(summary).toContainText(/第 2 \/ \d+ 页 · 共 \d+ 条记录/);
      const paged = (await summary.innerText()).match(/共 (\d+) 条记录/);
      // Other suites keep writing audit rows, so the total may grow between
      // the two reads; it must never shrink below what page one reported.
      expect(Number(paged?.[1] ?? 0)).toBeGreaterThanOrEqual(total);
      await page.getByRole("button", { name: "上一页" }).click();
      await expect(summary).toContainText(/第 1 \/ \d+ 页 · 共 \d+ 条记录/);
    } else {
      await expect(page.getByRole("button", { name: "下一页" })).toHaveCount(0);
    }
  }

  // The tab itself is keyboard reachable (WAI-ARIA arrow navigation).
  await tenantTab.focus();
  await page.keyboard.press("ArrowRight");
  await expect(platformTab).toHaveAttribute("aria-selected", "true");
  await expect(page).toHaveURL(/tab=platform/);

  // Platform audit is for platform admins only. A tenant administrator must
  // get a permission notice, never an empty list that pretends there is no data.
  const platformForbidden = page.getByTestId("platform-audit-forbidden");
  const platformRows = page.getByTestId("platform-audit-row");
  await expect
    .poll(async () => {
      return (
        (await platformForbidden.isVisible()) ||
        (await platformRows.first().isVisible())
      );
    })
    .toBe(true);

  const forbidden = await platformForbidden.isVisible();
  if (forbidden) {
    await expect(platformForbidden).toContainText("需要平台管理员权限");
    await expect(platformRows).toHaveCount(0);
    await expect(page.getByText("暂无审计事件")).toHaveCount(0);
  } else {
    await expect(platformRows.first()).toBeVisible();
    await expect(platformRows.first().locator(".status-pill")).toHaveText(
      /成功|失败/,
    );
  }

  // Apply a tenant filter with an id that cannot own events. Tenant admins
  // never see the filter because the platform tab only shows the permission
  // notice; platform admins get an honest empty result and can clear it.
  if (!forbidden) {
    const filterInput = page.getByLabel("租户 ID");
    await filterInput.fill("999999999");
    await page.getByRole("button", { name: "应用", exact: true }).click();
    await expect(
      page.getByText("该筛选条件下暂无审计事件", { exact: true }),
    ).toBeVisible();
    await expect(platformRows).toHaveCount(0);

    await page.getByRole("button", { name: "清除", exact: true }).click();
    await expect(platformRows.first()).toBeVisible();
  }

  // An unknown `?tab=` value falls back to the tenant tab and is normalised.
  await page.goto("/system/audit?tab=bogus");
  await expect(page.getByRole("tab", { name: "租户审计" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await expect(page).toHaveURL(/tab=tenant/);
});

test("platform administrator sees platform audit rows and filters by a visible tenant id", async ({
  page,
  request,
}) => {
  test.skip(
    !PLATFORM_CONFIGURED,
    "INDUHUB_PLATFORM_ADMIN_USERNAME/PASSWORD not set",
  );
  // A configured but rejected fixture fails here instead of skipping.
  const platformToken = await platformLoginToken(request);

  const token = await adminToken(request);
  const headers = { Authorization: `Bearer ${token}` };
  const suffix = Date.now();

  // A write action guarantees at least one fresh audit event for this run.
  const productResponse = await request.post("/api/v1/products", {
    headers,
    data: {
      code: `E2E-AUDIT-PLATFORM-${suffix}`,
      name: `E2E 平台审计产品 ${suffix}`,
    },
  });
  expect(productResponse.status()).toBe(201);

  const platformHeaders = { Authorization: `Bearer ${platformToken}` };
  const tenantList = await request.get("/api/v1/tenants", {
    headers: platformHeaders,
  });
  expect(tenantList.ok()).toBeTruthy();
  const tenantItems = (await tenantList.json()) as {
    items: { id: number; code: string }[];
  };
  const defaultTenant =
    tenantItems.items.find((item) => item.code === "default") ??
    tenantItems.items[0];
  expect(defaultTenant).toBeTruthy();
  if (defaultTenant === undefined) return;

  await loginAs(page, PLATFORM_USERNAME, PLATFORM_PASSWORD);
  await page.goto("/system/audit?tab=platform");
  await expect(page.getByRole("tab", { name: "平台审计" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await expect(page.getByTestId("platform-audit-forbidden")).toHaveCount(0);

  const platformAdminRows = page.getByTestId("platform-audit-row");
  await expect(platformAdminRows.first()).toBeVisible();
  const productRow = platformAdminRows
    .filter({ hasText: "POST /api/v1/products" })
    .first();
  await expect(productRow).toBeVisible();
  await expect(productRow.locator(".status-pill")).toHaveText(/成功|失败/);

  // The tenant of every platform row is visible in the table, so the filter
  // value is discoverable without guessing.
  await expect(
    productRow.getByTestId("platform-audit-tenant"),
  ).toHaveText(`#${defaultTenant.id}`);

  // The tenant filter applies server-side: the default tenant owns the product
  // event created above.
  await page.getByLabel("租户 ID").fill(String(defaultTenant.id));
  await page.getByRole("button", { name: "应用", exact: true }).click();
  await expect(page.getByText(`已筛选租户 #${defaultTenant.id}`)).toBeVisible();
  await expect(
    platformAdminRows.filter({ hasText: "POST /api/v1/products" }).first(),
  ).toBeVisible();

  // An impossible tenant id remains an honest, filter-specific empty result.
  await page.getByLabel("租户 ID").fill("999999999");
  await page.getByRole("button", { name: "应用", exact: true }).click();
  await expect(
    page.getByText("该筛选条件下暂无审计事件", { exact: true }),
  ).toBeVisible();
  await expect(platformAdminRows).toHaveCount(0);

  await page.getByRole("button", { name: "清除", exact: true }).click();
  await expect(platformAdminRows.first()).toBeVisible();
});

/*
 * Responsive matrix: every P1-D3 administration page must fit the viewport at
 * the three supported widths as a tenant admin. This test only reads: it logs
 * in, resizes the page and navigates; it never creates, edits or deletes data.
 * The platform-admin tenant page has its own test so an absent fixture skips
 * only that success path.
 */
const RESPONSIVE_PAGES: { path: string; heading: string }[] = [
  { path: "/sites", heading: "站点" },
  { path: "/assets", heading: "资产" },
  { path: "/groups", heading: "设备分组" },
  { path: "/connections", heading: "连接" },
  { path: "/admin", heading: "管理后台" },
  { path: "/admin/users", heading: "用户管理" },
  { path: "/admin/roles", heading: "角色管理" },
  { path: "/admin/api-keys", heading: "API Key" },
  { path: "/admin/audit", heading: "审计" },
];

const RESPONSIVE_WIDTHS = [1440, 1280, 760] as const;

test("responsive matrix keeps every administration page inside 1440/1280/760", async ({
  page,
}) => {
  await login(page);

  for (const width of RESPONSIVE_WIDTHS) {
    await page.setViewportSize({ width, height: 900 });
    for (const target of RESPONSIVE_PAGES) {
      await page.goto(target.path);
      await waitForPageReady(page, target.heading);

      if (target.path === "/admin/audit") {
        // The inactive tab's panel is not mounted, so it must not advertise a
        // dangling aria-controls target.
        await expect(
          page.getByRole("tab", { name: "租户审计" }),
        ).toHaveAttribute("aria-controls", "audit-panel-tenant");
        expect(
          await page
            .getByRole("tab", { name: "平台审计" })
            .getAttribute("aria-controls"),
        ).toBeNull();

        // Platform audit is platform-only; a tenant admin must see the honest
        // permission notice, never an empty result, at every width.
        await page.getByRole("tab", { name: "平台审计" }).click();
        await expect(
          page.getByTestId("platform-audit-forbidden"),
        ).toContainText("需要平台管理员权限");
        await expect(page.getByTestId("platform-audit-row")).toHaveCount(0);
        await expectNoHorizontalOverflow(
          page,
          `/system/audit?tab=platform (tenant admin) @ ${width}px`,
        );
      }

      await expectNoHorizontalOverflow(page, `${target.path} @ ${width}px`);
    }

    // Platform-only page as a tenant admin: the route guard lands on the
    // shared forbidden page, never an empty table that pretends there are no
    // tenants.
    await page.goto("/system/tenants");
    await expect(page).toHaveURL(/\/forbidden$/);
    await waitForPageReady(page, "无权限访问");
    await expect(page.getByTestId("forbidden-page")).toBeVisible();
    await expect(page.getByTestId("tenant-row")).toHaveCount(0);
    await expectNoHorizontalOverflow(
      page,
      `/forbidden (tenant admin) @ ${width}px`,
    );
  }
});

test("responsive matrix keeps the platform tenant page inside 1440/1280/760", async ({
  page,
  request,
}) => {
  test.skip(
    !PLATFORM_CONFIGURED,
    "INDUHUB_PLATFORM_ADMIN_USERNAME/PASSWORD not set",
  );
  // A configured but rejected fixture fails here instead of skipping.
  await platformLoginToken(request);

  await loginAs(page, PLATFORM_USERNAME, PLATFORM_PASSWORD);
  for (const width of RESPONSIVE_WIDTHS) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/system/tenants");
    await waitForPageReady(page, "租户");
    await expect(page.getByTestId("tenants-forbidden")).toHaveCount(0);
    await expect(page.getByTestId("tenant-row").first()).toBeVisible();
    await expectNoHorizontalOverflow(
      page,
      `/system/tenants (platform admin) @ ${width}px`,
    );
  }
});

/**
 * Keyboard-only pass across the newly added administration surfaces: the asset
 * tree's roving tabindex, dialog focus containment and return, the role/scope
 * pickers and pagination at its bounds. Fixtures are created through the API so
 * the test is independent of what earlier tests left behind.
 */
test("asset tree, pickers, dialogs and pagination are keyboard operable", async ({
  page,
  request,
}) => {
  const suffix = Date.now();
  const token = await adminToken(request);
  const headers = { Authorization: `Bearer ${token}` };

  const siteResponse = await request.post("/api/v1/sites", {
    headers,
    data: {
      code: `E2E-KB-SITE-${suffix}`,
      name: `E2E 键盘站点 ${suffix}`,
    },
  });
  expect(siteResponse.status()).toBe(201);
  const site = (await siteResponse.json()) as { id: number };

  const rootOneName = `E2E 键盘根一 ${suffix}`;
  const rootTwoName = `E2E 键盘根二 ${suffix}`;
  const childName = `E2E 键盘子资产 ${suffix}`;

  const rootOneResponse = await request.post("/api/v1/assets", {
    headers,
    data: {
      site_id: site.id,
      code: `E2E-KB-ROOT1-${suffix}`,
      name: rootOneName,
    },
  });
  expect(rootOneResponse.status()).toBe(201);
  const rootOne = (await rootOneResponse.json()) as { id: number };

  const rootTwoResponse = await request.post("/api/v1/assets", {
    headers,
    data: {
      site_id: site.id,
      code: `E2E-KB-ROOT2-${suffix}`,
      name: rootTwoName,
    },
  });
  expect(rootTwoResponse.status()).toBe(201);

  const childResponse = await request.post("/api/v1/assets", {
    headers,
    data: {
      site_id: site.id,
      parent_id: rootOne.id,
      code: `E2E-KB-CHILD-${suffix}`,
      name: childName,
    },
  });
  expect(childResponse.status()).toBe(201);

  // At least one role keeps the assign-role picker rendered and populated.
  const roleResponse = await request.post("/api/v1/roles", {
    headers,
    data: {
      code: `E2E-KB-ROLE-${suffix}`,
      name: `E2E 键盘角色 ${suffix}`,
      permissions: ["product.product.read"],
    },
  });
  expect(roleResponse.status()).toBe(201);

  await login(page);

  // --- Asset tree: roving focus, expand/collapse, action tab stop, dialog ---
  await page.goto(`/assets?site_id=${site.id}`);
  await waitForPageReady(page, "资产");

  const rootOneItem = page
    .getByRole("treeitem")
    .filter({ hasText: rootOneName })
    .last();
  const rootTwoItem = page
    .getByRole("treeitem")
    .filter({ hasText: rootTwoName })
    .last();
  const childItem = page
    .getByRole("treeitem")
    .filter({ hasText: childName })
    .last();
  await expect(rootOneItem).toBeVisible();

  await rootOneItem.focus();
  await expect(rootOneItem).toBeFocused();

  // ArrowRight expands, a second ArrowRight enters the first child, ArrowLeft
  // returns to the parent and collapses it.
  await page.keyboard.press("ArrowRight");
  await expect(rootOneItem).toHaveAttribute("aria-expanded", "true");
  await expect(rootOneItem).toBeFocused();
  await page.keyboard.press("ArrowRight");
  await expect(childItem).toBeFocused();
  await page.keyboard.press("ArrowLeft");
  await expect(rootOneItem).toBeFocused();
  await page.keyboard.press("ArrowLeft");
  await expect(rootOneItem).toHaveAttribute("aria-expanded", "false");

  // ArrowDown/ArrowUp move across visible siblings.
  await page.keyboard.press("ArrowDown");
  await expect(rootTwoItem).toBeFocused();
  await page.keyboard.press("ArrowUp");
  await expect(rootOneItem).toBeFocused();

  // Tab reaches the active node's action menu; the item opens the dialog.
  const addChildAction = page.getByRole("button", {
    name: `更多操作：${rootOneName}`,
  });
  let reachedAddChild = false;
  for (let attempt = 0; attempt < 6; attempt += 1) {
    await page.keyboard.press("Tab");
    reachedAddChild = await addChildAction.evaluate(
      (element) => element === document.activeElement,
    );
    if (reachedAddChild) break;
  }
  expect(
    reachedAddChild,
    "Tab reaches the active node's action menu",
  ).toBe(true);

  await page.keyboard.press("Enter");
  await page.getByRole("menuitem", { name: "添加子资产" }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await expect(page.getByRole("dialog").getByText("父资产")).toBeVisible();

  // Escape closes the dialog and focus returns into the tree row that opened it.
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect
    .poll(() =>
      rootOneItem.evaluate((element) =>
        element.contains(document.activeElement),
      ),
    )
    .toBe(true);

  // --- Users: assign-role dialog, scope picker and focus trap --------------
  await page.goto("/system/users");
  await waitForPageReady(page, "用户管理");

  const assignTrigger = page
    .getByRole("button", { name: /^为 .+ 分配角色$/ })
    .first();
  await assignTrigger.focus();
  await page.keyboard.press("Enter");

  const assignDialog = page
    .getByRole("dialog")
    .filter({ hasText: "分配角色" });
  await expect(assignDialog).toBeVisible();
  await expect
    .poll(() =>
      assignDialog.evaluate((element) =>
        element.contains(document.activeElement),
      ),
    )
    .toBe(true);

  const roleCombobox = assignDialog.getByRole("combobox", {
    name: "角色",
  });
  await expect(roleCombobox).toBeVisible();
  const scopeSelect = assignDialog.locator(
    'select[aria-label="授权范围类型"]',
  );

  // Tab from the role picker reaches the scope picker.
  await roleCombobox.focus();
  let reachedScope = false;
  for (let attempt = 0; attempt < 6; attempt += 1) {
    await page.keyboard.press("Tab");
    reachedScope = await scopeSelect.evaluate(
      (element) => element === document.activeElement,
    );
    if (reachedScope) break;
  }
  expect(reachedScope, "Tab reaches the scope picker").toBe(true);

  // Tenant scope hides the object id; selecting another scope shows it again.
  await expect(scopeSelect).toHaveValue("tenant");
  await expect(assignDialog.getByLabel("授权对象")).toHaveCount(0);
  await expect(assignDialog.getByLabel("资产 ID")).toHaveCount(0);
  await scopeSelect.selectOption("asset");
  await expect(assignDialog.getByLabel("资产 ID")).toBeVisible();
  await expect(
    assignDialog.getByText("必填，ID 见资产详情。", { exact: true }),
  ).toBeVisible();
  await scopeSelect.selectOption("tenant");
  await expect(assignDialog.getByLabel("资产 ID")).toHaveCount(0);

  // The dialog traps Tab focus instead of letting it escape to the page.
  let trapped = true;
  for (let attempt = 0; attempt < 20; attempt += 1) {
    await page.keyboard.press("Tab");
    const inside = await assignDialog.evaluate((element) =>
      element.contains(document.activeElement),
    );
    if (!inside) {
      trapped = false;
      break;
    }
  }
  expect(trapped, "the assign-role dialog traps Tab focus").toBe(true);

  // Escape closes it and returns focus to the row action that opened it.
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(assignTrigger).toBeFocused();

  // --- Permission picker: checkboxes and dialog close ----------------------
  await page.goto("/system/roles");
  await waitForPageReady(page, "角色管理");

  const createRoleButton = page.getByRole("button", { name: "新建角色" });
  await createRoleButton.focus();
  await page.keyboard.press("Enter");
  const roleDialog = page
    .getByRole("dialog")
    .filter({ hasText: "新建角色" });
  await expect(roleDialog).toBeVisible();

  // Tab from the name field reaches the permission checkboxes.
  await roleDialog.getByPlaceholder("名称").focus();
  let reachedCheckbox = false;
  for (let attempt = 0; attempt < 10; attempt += 1) {
    await page.keyboard.press("Tab");
    reachedCheckbox = await page.evaluate(() => {
      const active = document.activeElement;
      return active instanceof HTMLInputElement && active.type === "checkbox";
    });
    if (reachedCheckbox) break;
  }
  expect(reachedCheckbox, "Tab reaches permission checkboxes").toBe(true);

  const productRead = roleDialog.getByRole("checkbox", {
    name: "product.product.read",
  });
  await productRead.focus();
  await page.keyboard.press("Space");
  await expect(roleDialog.getByTestId("permission-count")).toContainText(
    "已选 1 项",
  );

  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(createRoleButton).toBeFocused();

  // --- API key create dialog: focus enters and returns ---------------------
  await page.goto("/system/api-keys");
  await waitForPageReady(page, "API Key");

  const createKeyButton = page.getByRole("button", {
    name: "新建 API Key",
  });
  await createKeyButton.focus();
  await page.keyboard.press("Enter");
  const keyDialog = page
    .getByRole("dialog")
    .filter({ hasText: "新建 API Key" });
  await expect(keyDialog).toBeVisible();
  await expect
    .poll(() =>
      keyDialog.evaluate((element) =>
        element.contains(document.activeElement),
      ),
    )
    .toBe(true);

  // (The one-time secret dialog's focus return is asserted in the dedicated
  // API-key test; this pass checks the create dialog it precedes.)
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(createKeyButton).toBeFocused();

  // --- Pagination: both buttons tabbable, bounds disabled, Enter activates -
  await page.goto("/system/audit");
  await waitForPageReady(page, "审计");
  await expect(page.getByTestId("tenant-audit-row").first()).toBeVisible();

  const summary = page.locator(
    "#audit-panel-tenant .pagination-bar .summary",
  );
  const previous = page.getByRole("button", { name: "上一页" });
  const next = page.getByRole("button", { name: "下一页" });

  const summaryText = await summary.innerText();
  const pageMatch = summaryText.match(/第 (\d+) \/ (\d+) 页/);
  if (pageMatch === null) {
    // A single page has no pager controls at all.
    await expect(previous).toHaveCount(0);
    await expect(next).toHaveCount(0);
  } else {
    await expect(previous).toBeDisabled();
    await expect(next).toBeEnabled();
    await next.focus();
    await page.keyboard.press("Enter");
    await expect(summary).toContainText("第 2 /");

    await expect(previous).toBeEnabled();
    await previous.focus();
    await page.keyboard.press("Tab");
    await expect(page.locator(".pagination-bar .page-number").first()).toBeFocused();
    await page.keyboard.press("Shift+Tab");
    await expect(previous).toBeFocused();

    await page.keyboard.press("Enter");
    await expect(summary).toContainText("第 1 /");
    await expect(previous).toBeDisabled();
  }
});

test("分组 and role administration are reachable from the rail and command palette", async ({
  page,
}) => {
  await login(page);

  // The rail exposes the device-groups page directly.
  await page
    .getByTestId("rail")
    .getByRole("link", { name: "分组", exact: true })
    .click();
  await expect(page).toHaveURL(/\/groups$/);
  await waitForPageReady(page, "设备分组");

  // The palette lists every administration route, including 分组 and
  // 角色管理, and navigating with the keyboard lands on the real page.
  await page.getByRole("button", { name: "搜索" }).click();
  const palette = page.getByRole("dialog", { name: "命令面板" });
  await expect(palette).toBeVisible();
  await expect(
    palette.getByRole("option", { name: /分组/ }),
  ).toBeVisible();
  await expect(
    palette.getByRole("option", { name: /角色管理/ }),
  ).toBeVisible();

  await page
    .getByRole("combobox", { name: "搜索命令、设备或产品" })
    .fill("角色");
  await expect(
    palette.getByRole("option", { name: /角色管理/ }),
  ).toBeVisible();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/admin\/roles$/);
  await waitForPageReady(page, "角色管理");
});

test("an API key cannot exceed the issuer's permissions", async ({
  page,
  request,
}) => {
  const suffix = Date.now();
  const token = await adminToken(request);
  const headers = { Authorization: `Bearer ${token}` };
  const roleCode = `E2E-ISSUER-${suffix}`;
  const username = `e2e-issuer-${suffix}`;
  // A throwaway login password for the created user; never logged.
  const password = `E2e-${suffix}-${Math.random()
    .toString(36)
    .slice(2, 10)}`;
  const keyName = `E2E 越权 Key ${suffix}`;

  const roleResponse = await request.post("/api/v1/roles", {
    headers,
    data: {
      code: roleCode,
      name: `E2E 签发者角色 ${suffix}`,
      permissions: ["iam.api_key.read", "iam.api_key.write"],
    },
  });
  expect(roleResponse.status()).toBe(201);
  const role = (await roleResponse.json()) as { id: number };

  const userResponse = await request.post("/api/v1/users", {
    headers,
    data: {
      username,
      password,
      email: `${username}@example.com`,
    },
  });
  expect(userResponse.status()).toBe(201);
  const user = (await userResponse.json()) as { id: number };

  const assignResponse = await request.post(
    `/api/v1/users/${user.id}/roles`,
    {
      headers,
      data: { role_id: role.id, scope_type: "tenant", scope_id: null },
    },
  );
  expect(assignResponse.ok()).toBeTruthy();

  await loginAs(page, username, password);
  await page.goto("/system/api-keys");
  await waitForPageReady(page, "API Key");

  const keyRows = page.getByTestId("api-key-row");

  await page.getByRole("button", { name: "新建 API Key" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByTestId("api-key-name").fill(keyName);
  await dialog
    .getByRole("checkbox", { name: "product.product.read" })
    .check();
  await dialog.getByTestId("api-key-save").click();

  // The server rejects the over-broad scope; the dialog stays open with the
  // honest explanation instead of creating a key.
  await expect(dialog.locator(".form-error")).toContainText(
    "不能签发超过自身权限的 Key",
  );
  await expect(dialog).toBeVisible();
  await expect(keyRows.filter({ hasText: keyName })).toHaveCount(0);
});
