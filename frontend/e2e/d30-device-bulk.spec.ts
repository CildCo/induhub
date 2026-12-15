import { expect, test, type Page } from "@playwright/test";

const DEVICES = [901, 902, 903].map((id, index) => ({
  id,
  code: `BULK-${id}`,
  name: `批量设备 ${index + 1}`,
  product_id: 1,
  site_id: null,
  asset_id: null,
  lifecycle_status: "pre_registered",
  connectivity_status: "offline",
  model_version_id: null,
}));

async function login(page: Page) {
  await page.goto("/login");
  await page.getByPlaceholder("用户名").fill("admin");
  await page.getByPlaceholder("密码").fill("admin123");
  await page.getByRole("button", { name: "登录" }).click();
  await expect(page).toHaveURL(/\/overview/);
}

test("bulk lifecycle keeps selection across filters and retries failed rows", async ({
  page,
}) => {
  await login(page);

  await page.route(/\/api\/v1\/devices(\?.*)?$/, (route) => {
    if (route.request().method() !== "GET") return route.continue();
    const query = (
      new URL(route.request().url()).searchParams.get("q") ?? ""
    ).toLowerCase();
    const items = query
      ? DEVICES.filter((device) =>
          `${device.name} ${device.code}`.toLowerCase().includes(query),
        )
      : DEVICES;
    return route.fulfill({
      json: { items, total: items.length, page: 1, limit: 100 },
    });
  });

  const calls: number[] = [];
  let failOnce = true;
  await page.route("**/api/v1/devices/*/activate", (route) => {
    const id = Number(new URL(route.request().url()).pathname.split("/")[4]);
    calls.push(id);
    if (id === 902 && failOnce) {
      failOnce = false;
      return route.fulfill({
        status: 500,
        json: { detail: "设备暂时不可用" },
      });
    }
    return route.fulfill({ json: DEVICES.find((row) => row.id === id) });
  });

  await page.goto("/devices");
  await expect(page.getByTestId("device-row")).toHaveCount(3);

  await page.getByLabel("全选设备").click();
  const bar = page.getByTestId("device-bulk-bar");
  await expect(bar).toContainText("已选 3 台");

  // Narrowing the visible rows must not drop the hidden selection.
  await page.getByTestId("device-search").fill("批量设备 1");
  await expect(page.getByTestId("device-row")).toHaveCount(1);
  await expect(bar).toContainText("已选 3 台");

  await bar.getByRole("button", { name: "批量启用" }).click();
  const box = page.locator(".el-message-box");
  await box.getByRole("button", { name: "启用" }).click();

  await expect(page.getByTestId("device-bulk-message")).toContainText(
    "2 台成功",
  );
  await expect(page.getByTestId("device-bulk-message")).toContainText(
    "1 台失败",
  );
  await expect(bar).toContainText("已选 1 台");
  expect(calls.sort()).toEqual([901, 902, 903]);

  await page.getByTestId("device-bulk-retry").click();
  await expect(page.getByTestId("device-bulk-bar")).toBeHidden();
  expect(calls).toEqual([901, 902, 903, 902]);
});
