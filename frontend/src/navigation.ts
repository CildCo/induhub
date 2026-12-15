import type { IconName } from "./components/icons/icons";

/**
 * One navigation vocabulary shared by the rail, the command palette and the
 * landing-page resolver. `permissions` is an any-of list: an item is visible
 * when the signed-in user holds at least one of the codes.
 */
export interface NavItem {
  label: string;
  to: string;
  icon: IconName;
  permissions: string[];
  group?: string;
}

/** Codes that make the admin console reachable. */
export const ADMIN_PERMISSIONS: string[] = [
  "iam.user.read",
  "iam.role.read",
  "iam.api_key.read",
  "iam.user.write",
  "audit.event.read",
  "tenant.admin",
  "notification.channel.read",
  "quota.quota.read",
  "system.settings.read",
];

/** Business workspace: the daily operating surface. */
export const TENANT_NAV_ITEMS: NavItem[] = [
  { label: "总览", to: "/overview", icon: "overview", permissions: ["overview.overview.read"], group: "运营" },
  { label: "告警", to: "/alarms", icon: "alert", permissions: ["alarm.alarm.read"], group: "运营" },
  { label: "告警运维", to: "/alarm-ops", icon: "alert", permissions: ["alarm.alarm.read"], group: "运营" },
  { label: "规则", to: "/rules", icon: "command", permissions: ["rule.rule.read"], group: "运营" },
  { label: "报表", to: "/reports", icon: "dashboard", permissions: ["report.report.read"], group: "运营" },
  { label: "审批", to: "/approvals", icon: "system", permissions: ["operation.approval.read"], group: "运营" },
  { label: "看板", to: "/dashboards", icon: "dashboard", permissions: ["dashboard.dashboard.read"], group: "运营" },
  { label: "产品", to: "/products", icon: "product", permissions: ["product.product.read"], group: "资产" },
  { label: "设备", to: "/devices", icon: "device", permissions: ["device.device.read"], group: "资产" },  { label: "站点", to: "/sites", icon: "group", permissions: ["site.site.read"], group: "资产" },
  { label: "资产", to: "/assets", icon: "asset", permissions: ["site.asset.read"], group: "资产" },
  { label: "分组", to: "/groups", icon: "group", permissions: ["device.group.read"], group: "资产" },
  { label: "数据采集", to: "/collectors", icon: "driver", permissions: ["driver.driver.read"], group: "接入" },
  { label: "节点包", to: "/node-packages", icon: "product", permissions: ["driver.driver.read"], group: "接入" },
  { label: "连接", to: "/connections", icon: "driver", permissions: ["driver.driver.read"], group: "接入" },
  { label: "边缘", to: "/edge", icon: "edge", permissions: ["edge.node.read"], group: "接入" },
  { label: "OTA", to: "/ota", icon: "edge", permissions: ["device.ota.read"], group: "接入" },
];

/** Tenant administration console. */
export const ADMIN_NAV_ITEMS: NavItem[] = [
  { label: "管理概览", to: "/admin", icon: "overview", permissions: ADMIN_PERMISSIONS, group: "管理后台" },
  { label: "用户管理", to: "/admin/users", icon: "system", permissions: ["iam.user.read"], group: "身份与访问" },
  { label: "角色管理", to: "/admin/roles", icon: "group", permissions: ["iam.role.read"], group: "身份与访问" },
  { label: "API Key", to: "/admin/api-keys", icon: "tag", permissions: ["iam.api_key.read"], group: "身份与访问" },
  { label: "单点登录", to: "/admin/sso", icon: "gateway", permissions: ["iam.user.write"], group: "身份与访问" },
  { label: "通知渠道", to: "/admin/channels", icon: "bell", permissions: ["notification.channel.read"], group: "通知与数据" },
  { label: "数据保留", to: "/admin/retention", icon: "system", permissions: ["system.settings.read"], group: "通知与数据" },
  { label: "审计日志", to: "/admin/audit", icon: "audit", permissions: ["audit.event.read"], group: "通知与数据" },
  { label: "平台健康", to: "/admin/health", icon: "system", permissions: ["system.settings.read"], group: "运行与模板" },
  { label: "配额与用量", to: "/admin/quota", icon: "system", permissions: ["quota.quota.read"], group: "运行与模板" },
  { label: "设备包", to: "/admin/packages", icon: "product", permissions: ["device.device.read"], group: "运行与模板" },
  { label: "租户管理", to: "/admin/tenants", icon: "system", permissions: [], group: "平台" },
];

/** Platform administrators see the platform slice of the admin console. */
export const PLATFORM_NAV_ITEMS: NavItem[] = [
  { label: "管理概览", to: "/admin", icon: "overview", permissions: [], group: "平台" },
  { label: "租户管理", to: "/admin/tenants", icon: "system", permissions: [], group: "平台" },
  { label: "平台审计", to: "/admin/audit?tab=platform", icon: "audit", permissions: [], group: "平台" },
];

export const PLATFORM_LANDING = "/admin/tenants";
export const TENANT_LANDING = "/overview";
export const ADMIN_LANDING = "/admin";
