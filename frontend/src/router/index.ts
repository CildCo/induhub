import { createRouter, createWebHistory } from "vue-router";
import LoginView from "../views/LoginView.vue";
import OverviewView from "../views/OverviewView.vue";
import MainLayout from "../layouts/MainLayout.vue";
import AdminLayout from "../layouts/AdminLayout.vue";
import { ADMIN_PERMISSIONS } from "../navigation";
import { useAuthStore } from "../stores/auth";

declare module "vue-router" {
  interface RouteMeta {
    title?: string;
    section?: string;
    sectionTo?: string;
    icon?: string;
    /** Product shell: daily business workspace or system administration. */
    shell?: "workspace" | "admin";
    /** Exact permission code required to enter the route. */
    permission?: string;
    /** Any one of these permission codes grants entry. */
    permissionAny?: string[];
    /** Platform administrators only; tenant users are sent to /forbidden. */
    platformOnly?: boolean;
    /** Set false for immersive pages that must not appear in workspace tabs. */
    workspace?: boolean;
  }
}

/*
 * `/` and unknown routes are resolved by the guard into the first destination
 * the account may see, so they cannot use a static redirect (a redirect would
 * resolve before `beforeEach` and hide the original intent).
 */
const EmptyView = { render: () => null };

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: "/login", component: LoginView, meta: { title: "登录", workspace: false } },
    {
      path: "/",
      component: MainLayout,
      children: [
        { path: "", name: "home", component: EmptyView },
        {
          path: "overview",
          component: OverviewView,
          meta: { title: "总览", permission: "overview.overview.read" },
        },
        {
          path: "dashboards",
          component: () => import("../views/dashboards/DashboardListView.vue"),
          meta: {
            title: "看板",
            icon: "dashboard",
            permission: "dashboard.dashboard.read",
          },
        },
        {
          path: "dashboards/:id",
          component: () => import("../views/dashboards/DashboardView.vue"),
          meta: {
            title: "看板预览",
            section: "看板",
            sectionTo: "/dashboards",
            icon: "dashboard",
            permission: "dashboard.dashboard.read",
          },
        },
        {
          path: "dashboards/:id/edit",
          component: () =>
            import("../views/dashboards/DashboardEditorView.vue"),
          meta: {
            title: "编辑看板",
            section: "看板",
            sectionTo: "/dashboards",
            icon: "dashboard",
            permission: "dashboard.dashboard.write",
            workspace: false,
          },
        },
        {
          path: "alarms",
          component: () => import("../views/alarms/AlarmsView.vue"),
          meta: {
            title: "告警",
            icon: "alert",
            permission: "alarm.alarm.read",
          },
        },
        {
          path: "alarm-ops",
          component: () => import("../views/alarms/AlarmOpsView.vue"),
          meta: {
            title: "告警运维",
            icon: "alert",
            permission: "alarm.alarm.read",
          },
        },
        {
          path: "rules",
          component: () => import("../views/rules/RulesView.vue"),
          meta: {
            title: "规则",
            icon: "command",
            permission: "rule.rule.read",
          },
        },
        {
          path: "rules/new",
          component: () => import("../views/rules/RuleEditorView.vue"),
          meta: {
            title: "新建规则",
            section: "规则",
            sectionTo: "/rules",
            icon: "command",
            permission: "rule.rule.write",
            workspace: false,
          },
        },
        {
          path: "rules/:id/edit",
          component: () => import("../views/rules/RuleEditorView.vue"),
          meta: {
            title: "编辑规则",
            section: "规则",
            sectionTo: "/rules",
            icon: "command",
            permission: "rule.rule.write",
            workspace: false,
          },
        },
        {
          path: "reports",
          component: () => import("../views/reports/ReportsView.vue"),
          meta: {
            title: "报表",
            icon: "dashboard",
            permission: "report.report.read",
          },
        },
        {
          path: "approvals",
          component: () => import("../views/system/ApprovalCenterView.vue"),
          meta: {
            title: "审批",
            icon: "system",
            permission: "operation.approval.read",
          },
        },
        {
          path: "sites",
          component: () => import("../views/sites/SiteListView.vue"),
          meta: {
            title: "站点",
            icon: "group",
            permission: "site.site.read",
          },
        },
        {
          path: "products",
          component: () => import("../views/products/ProductListView.vue"),
          meta: {
            title: "产品",
            icon: "product",
            permission: "product.product.read",
          },
        },
        {
          path: "products/:id",
          component: () => import("../views/products/ProductDetailView.vue"),
          meta: {
            title: "产品详情",
            section: "产品",
            sectionTo: "/products",
            icon: "product",
            permission: "product.product.read",
          },
        },
        {
          path: "devices",
          component: () => import("../views/devices/DeviceListView.vue"),
          meta: {
            title: "设备",
            icon: "device",
            permission: "device.device.read",
          },
        },
        {
          path: "devices/:id",
          component: () => import("../views/devices/DeviceDetailView.vue"),
          meta: {
            title: "设备详情",
            section: "设备",
            sectionTo: "/devices",
            icon: "device",
            permission: "device.device.read",
          },
        },
        {
          path: "assets",
          component: () => import("../views/assets/AssetListView.vue"),
          meta: {
            title: "资产",
            icon: "asset",
            permission: "site.asset.read",
          },
        },
        {
          path: "design",
          component: () => import("../views/design/DesignSystemView.vue"),
          meta: {
            title: "组件与原型",
            icon: "dashboard",
          },
        },
        {
          path: "groups",
          component: () => import("../views/groups/DeviceGroupView.vue"),
          meta: {
            title: "设备分组",
            icon: "group",
            permission: "device.group.read",
          },
        },
        {
          path: "connections",
          component: () => import("../views/connections/ConnectionsView.vue"),
          meta: {
            title: "连接",
            icon: "driver",
            permission: "driver.driver.read",
          },
        },
        {
          path: "collectors",
          component: () => import("../views/collectors/CollectorsView.vue"),
          meta: {
            title: "数据采集",
            icon: "driver",
            permission: "driver.driver.read",
          },
        },
        {
          path: "collectors/:id",
          component: () => import("../views/collectors/CollectorsView.vue"),
          meta: {
            title: "数据采集",
            icon: "driver",
            permission: "driver.driver.read",
          },
        },
        {
          path: "node-packages",
          component: () => import("../views/system/NodePackagesView.vue"),
          meta: {
            title: "节点包",
            icon: "product",
            permission: "driver.driver.read",
          },
        },
        {
          path: "edge",
          component: () => import("../views/edge/EdgeView.vue"),
          meta: {
            title: "边缘",
            icon: "edge",
            permission: "edge.node.read",
          },
        },
        {
          path: "edge/:id",
          component: () => import("../views/edge/EdgeNodeDetailView.vue"),
          meta: {
            title: "边缘节点",
            section: "边缘",
            sectionTo: "/edge",
            icon: "edge",
            permission: "edge.node.read",
          },
        },
        {
          path: "ota",
          component: () => import("../views/system/OtaView.vue"),
          meta: {
            title: "OTA 升级",
            icon: "edge",
            permission: "device.ota.read",
          },
        },
        {
          path: "forbidden",
          name: "forbidden",
          component: () => import("../views/ForbiddenView.vue"),
          meta: { title: "无权限", workspace: false },
        },
      ],
    },
    {
      path: "/admin",
      component: AdminLayout,
      children: [
        {
          path: "",
          name: "admin-home",
          component: () => import("../views/system/AdminHomeView.vue"),
          meta: {
            title: "管理后台",
            icon: "system",
            shell: "admin",
            workspace: false,
            permissionAny: ADMIN_PERMISSIONS,
          },
        },
        {
          path: "users",
          component: () => import("../views/system/UsersView.vue"),
          meta: {
            title: "用户管理",
            section: "管理后台",
            sectionTo: "/admin",
            icon: "system",
            shell: "admin",
            workspace: false,
            permission: "iam.user.read",
          },
        },
        {
          path: "roles",
          component: () => import("../views/system/RolesView.vue"),
          meta: {
            title: "角色管理",
            section: "管理后台",
            sectionTo: "/admin",
            icon: "system",
            shell: "admin",
            workspace: false,
            permission: "iam.role.read",
          },
        },
        {
          path: "audit",
          component: () => import("../views/system/AuditView.vue"),
          meta: {
            title: "审计日志",
            section: "管理后台",
            sectionTo: "/admin",
            icon: "audit",
            shell: "admin",
            workspace: false,
            permission: "audit.event.read",
          },
        },
        {
          path: "health",
          component: () => import("../views/system/SystemHealthView.vue"),
          meta: {
            title: "平台健康",
            section: "管理后台",
            sectionTo: "/admin",
            icon: "system",
            shell: "admin",
            workspace: false,
            permission: "system.settings.read",
          },
        },
        {
          path: "retention",
          component: () => import("../views/system/SystemRetentionView.vue"),
          meta: {
            title: "数据保留",
            section: "管理后台",
            sectionTo: "/admin",
            icon: "system",
            shell: "admin",
            workspace: false,
            permission: "system.settings.read",
          },
        },
        {
          path: "tenants",
          component: () => import("../views/system/TenantsView.vue"),
          meta: {
            title: "租户管理",
            section: "管理后台",
            sectionTo: "/admin",
            icon: "system",
            shell: "admin",
            workspace: false,
            platformOnly: true,
          },
        },
        {
          path: "quota",
          component: () => import("../views/system/QuotaView.vue"),
          meta: {
            title: "配额与用量",
            section: "管理后台",
            sectionTo: "/admin",
            icon: "system",
            shell: "admin",
            workspace: false,
            permission: "quota.quota.read",
          },
        },
        {
          path: "api-keys",
          component: () => import("../views/system/ApiKeysView.vue"),
          meta: {
            title: "API Key",
            section: "管理后台",
            sectionTo: "/admin",
            icon: "tag",
            shell: "admin",
            workspace: false,
            permission: "iam.api_key.read",
          },
        },
        {
          path: "packages",
          component: () => import("../views/system/DevicePackagesView.vue"),
          meta: {
            title: "设备包",
            section: "管理后台",
            sectionTo: "/admin",
            icon: "product",
            shell: "admin",
            workspace: false,
            permission: "device.device.read",
          },
        },
        {
          path: "packages/new",
          component: () => import("../views/system/PackageEditorView.vue"),
          meta: {
            title: "新建设备包",
            section: "设备包",
            sectionTo: "/admin/packages",
            icon: "product",
            shell: "admin",
            workspace: false,
            permission: "device.device.write",
          },
        },
        {
          path: "sso",
          component: () => import("../views/system/SsoView.vue"),
          meta: {
            title: "单点登录",
            section: "管理后台",
            sectionTo: "/admin",
            icon: "system",
            shell: "admin",
            workspace: false,
            permission: "iam.user.write",
          },
        },
        {
          path: "channels",
          component: () => import("../views/system/channels/ChannelsView.vue"),
          meta: {
            title: "通知渠道",
            section: "管理后台",
            sectionTo: "/admin",
            icon: "bell",
            shell: "admin",
            workspace: false,
            permission: "notification.channel.read",
          },
        },
      ],
    },
    // Old `/system` bookmarks keep working; rules and OTA moved to the
    // business workspace, everything else to the admin console.
    { path: "/system", redirect: "/admin" },
    { path: "/system/users", redirect: "/admin/users" },
    { path: "/system/roles", redirect: "/admin/roles" },
    { path: "/system/audit", redirect: "/admin/audit" },
    { path: "/system/health", redirect: "/admin/health" },
    { path: "/system/retention", redirect: "/admin/retention" },
    { path: "/system/tenants", redirect: "/admin/tenants" },
    { path: "/system/quota", redirect: "/admin/quota" },
    { path: "/system/api-keys", redirect: "/admin/api-keys" },
    { path: "/system/packages", redirect: "/admin/packages" },
    { path: "/system/packages/new", redirect: "/admin/packages/new" },
    { path: "/system/sso", redirect: "/admin/sso" },
    { path: "/system/channels", redirect: "/admin/channels" },
    { path: "/system/rules", redirect: "/rules" },
    { path: "/system/rules/new", redirect: "/rules/new" },
    {
      path: "/system/rules/:id/edit",
      redirect: (to) => `/rules/${to.params.id}/edit`,
    },
    { path: "/system/ota", redirect: "/ota" },
    {
      path: "/share/dashboards/:token",
      component: () =>
        import("../views/dashboards/PublicDashboardView.vue"),
      meta: { title: "分享看板", workspace: false },
    },
    {
      // The OIDC callback lands here with the token in the URL fragment, so it
      // must render without an existing session or the app shell.
      path: "/sso/callback",
      component: () => import("../views/SsoCallbackView.vue"),
      meta: { title: "单点登录", workspace: false },
    },
    {
      path: "/:pathMatch(.*)*",
      name: "not-found",
      component: EmptyView,
    },
  ],
});

const PUBLIC_PREFIX = "/share/";

router.beforeEach(async (to) => {
  const isPublic = to.path === "/share" || to.path.startsWith(PUBLIC_PREFIX);
  if (
    to.path === "/login" ||
    to.path === "/sso/callback" ||
    isPublic
  ) {
    return true;
  }

  if (!localStorage.getItem("induhub_token")) return "/login";

  const auth = useAuthStore();
  await auth.restore();
  if (!auth.user) return "/login";

  if (auth.isPlatformAdmin) {
    if (to.path === "/forbidden") return true;
    if (to.path.startsWith("/admin")) {
      // Tenant-scoped admin pages need a tenant context; platform accounts
      // manage tenants from /admin/tenants instead of opening 403 pages.
      const allowed = [
        "/admin",
        "/admin/tenants",
        "/admin/audit",
        "/admin/health",
        "/admin/retention",
      ];
      return allowed.includes(to.path) ? true : "/admin/tenants";
    }
    return "/admin/tenants";
  }

  if (to.path === "/forbidden") return true;

  if (to.meta.shell === "admin" && !auth.canEnterAdmin) {
    return "/forbidden";
  }
  if (to.meta.platformOnly) return "/forbidden";
  if (to.meta.permission && !auth.can(to.meta.permission)) {
    return "/forbidden";
  }
  if (to.meta.permissionAny && !auth.canAny(to.meta.permissionAny)) {
    return "/forbidden";
  }

  if (to.path === "/" || to.name === "not-found") {
    return auth.landingPath;
  }

  return true;
});

export default router;
