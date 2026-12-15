import type { Page } from "@playwright/test";

const GROUP_BY_TAB: Record<string, string> = {
  overview: "overview",
  telemetry: "data",
  events: "data",
  timeline: "data",
  commands: "control",
  shadow: "control",
  credentials: "identity",
  certificates: "identity",
  tags: "identity",
  ota: "maintenance",
  commissioning: "maintenance",
};

const KEY_BY_LABEL: Record<string, string> = {
  概览: "overview",
  遥测: "telemetry",
  事件: "events",
  数据流: "timeline",
  命令: "commands",
  影子: "shadow",
  凭证: "credentials",
  证书: "certificates",
  标签: "tags",
  OTA: "ota",
  接入: "commissioning",
};

/** Select a device-detail sub-tab, opening its primary group first. */
export async function openDeviceTab(page: Page, label: string): Promise<void> {
  const key = KEY_BY_LABEL[label];
  if (!key) throw new Error(`unknown device tab: ${label}`);
  await page.getByTestId(`tab-group-${GROUP_BY_TAB[key]}`).click();
  await page.getByTestId(`tab-${key}`).click();
}
