<template>
  <Teleport to="body">
    <div v-if="open" class="palette-overlay" @mousedown.self="close">
      <div
        ref="dialogRef"
        class="palette"
        role="dialog"
        aria-modal="true"
        aria-labelledby="palette-title"
        @keydown="onDialogKeydown"
      >
        <h2 id="palette-title" class="sr-only">命令面板</h2>

        <div class="palette-input">
          <IndustrialIcon name="search" :size="18" class="palette-search-icon" />
          <input
            ref="inputRef"
            v-model="query"
            type="text"
            role="combobox"
            aria-label="搜索命令、设备或产品"
            aria-autocomplete="list"
            :aria-expanded="true"
            aria-controls="palette-listbox"
            :aria-activedescendant="activeId"
            placeholder="搜索页面、设备或产品…"
            @keydown="onInputKeydown"
          />
          <span class="kbd" aria-hidden="true">ESC</span>
          <button
            type="button"
            class="palette-close"
            aria-label="关闭"
            @click="close"
          >
            <IndustrialIcon name="close" :size="16" />
          </button>
        </div>

        <div
          id="palette-listbox"
          class="palette-list"
          role="listbox"
          aria-label="搜索结果"
        >
          <div
            v-for="group in groups"
            :key="group.name"
            v-show="group.items.length"
            class="palette-group"
            role="group"
            :aria-label="group.name"
          >
            <div class="palette-group-label" aria-hidden="true">
              {{ group.name }}
            </div>
            <div
              v-for="item in group.items"
              :id="item.id"
              :key="item.id"
              class="palette-item"
              :class="{ 'is-active': item.id === activeId }"
              role="option"
              :aria-selected="item.id === activeId"
              @mouseenter="setActive(item)"
              @click="chooseById(item)"
            >
              <span class="palette-item-icon">
                <IndustrialIcon :name="item.icon" :size="18" />
              </span>
              <span class="palette-item-text">
                <span class="palette-item-label">{{ item.label }}</span>
                <span v-if="item.sub" class="palette-item-sub mono">
                  {{ item.sub }}
                </span>
              </span>
              <span class="palette-item-group">{{ item.group }}</span>
            </div>
          </div>
        </div>

        <div v-if="loading" class="palette-note" role="status">搜索中…</div>
        <div v-if="showEmpty" class="palette-note" role="status">无匹配结果</div>
        <div
          v-if="deviceError || productError"
          class="palette-note is-error"
          role="status"
        >
          {{ searchErrorText }}
        </div>

        <div class="palette-foot">
          <span><span class="kbd">↑</span><span class="kbd">↓</span> 选择</span>
          <span><span class="kbd">Enter</span> 打开</span>
          <span><span class="kbd">Esc</span> 关闭</span>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from "vue";
import { useRouter } from "vue-router";
import { api } from "../../api/client";
import IndustrialIcon from "../icons/IndustrialIcon.vue";
import type { IconName } from "../icons/icons";
import { useAuthStore } from "../../stores/auth";
import { useAppearance } from "../../composables/useAppearance";
import { ADMIN_PERMISSIONS } from "../../navigation";

interface CommandItem {
  id: string;
  label: string;
  sub?: string;
  group: "动作" | "页面" | "设备" | "产品";
  icon: IconName;
  to?: string;
  keywords?: string;
  run?: () => void;
}

const open = defineModel<boolean>("open", { default: false });

const router = useRouter();
const auth = useAuthStore();
const query = ref("");
const activeIndex = ref(0);
const inputRef = ref<HTMLInputElement | null>(null);
const dialogRef = ref<HTMLElement | null>(null);

const deviceResults = ref<CommandItem[]>([]);
const productResults = ref<CommandItem[]>([]);
const loading = ref(false);
const deviceError = ref(false);
const productError = ref(false);

let debounceTimer: ReturnType<typeof setTimeout> | undefined;
let activeController: AbortController | null = null;
let requestSeq = 0;
let lastFocused: HTMLElement | null = null;

const routeCommands: {
  label: string;
  to: string;
  icon: IconName;
  keywords: string;
  permissions: string[];
}[] = [
  {
    label: "总览",
    to: "/overview",
    icon: "overview",
    keywords: "overview 总览 首页",
    permissions: ["overview.overview.read"],
  },
  {
    label: "看板",
    to: "/dashboards",
    icon: "dashboard",
    keywords: "dashboard 看板 仪表盘 大屏",
    permissions: ["dashboard.dashboard.read"],
  },
  {
    label: "告警",
    to: "/alarms",
    icon: "alert",
    keywords: "alarm 告警 报警",
    permissions: ["alarm.alarm.read"],
  },
  {
    label: "设备",
    to: "/devices",
    icon: "device",
    keywords: "device 设备",
    permissions: ["device.device.read"],
  },
  {
    label: "产品",
    to: "/products",
    icon: "product",
    keywords: "product 产品 物模型",
    permissions: ["product.product.read"],
  },
  {
    label: "站点",
    to: "/sites",
    icon: "group",
    keywords: "site 站点 厂区",
    permissions: ["site.site.read"],
  },
  {
    label: "连接",
    to: "/connections",
    icon: "driver",
    keywords: "driver 驱动 连接",
    permissions: ["driver.driver.read"],
  },
  {
    label: "采集",
    to: "/collectors",
    icon: "driver",
    keywords: "collector 采集 PLC S7 标签 数据源",
    permissions: ["driver.driver.read"],
  },
  {
    label: "边缘",
    to: "/edge",
    icon: "edge",
    keywords: "edge 边缘 节点 网关",
    permissions: ["edge.node.read"],
  },
  {
    label: "资产",
    to: "/assets",
    icon: "asset",
    keywords: "asset 资产",
    permissions: ["site.asset.read"],
  },
  {
    label: "分组",
    to: "/groups",
    icon: "group",
    keywords: "group 分组 设备分组",
    permissions: ["device.group.read"],
  },
  {
    label: "管理后台",
    to: "/admin",
    icon: "system",
    keywords: "admin 管理后台 系统 设置",
    permissions: ADMIN_PERMISSIONS,
  },
  {
    label: "用户管理",
    to: "/admin/users",
    icon: "system",
    keywords: "user 用户",
    permissions: ["iam.user.read"],
  },
  {
    label: "角色管理",
    to: "/admin/roles",
    icon: "system",
    keywords: "role 角色 权限",
    permissions: ["iam.role.read"],
  },
  {
    label: "审计日志",
    to: "/admin/audit",
    icon: "audit",
    keywords: "audit 审计 日志",
    permissions: ["audit.event.read"],
  },
  {
    label: "租户",
    to: "/admin/tenants",
    icon: "system",
    keywords: "tenant 租户",
    permissions: [],
  },
  {
    label: "配额与用量",
    to: "/admin/quota",
    icon: "system",
    keywords: "quota 配额 用量 限额 usage",
    permissions: ["quota.quota.read"],
  },
  {
    label: "API Key",
    to: "/admin/api-keys",
    icon: "tag",
    keywords: "api key 密钥",
    permissions: ["iam.api_key.read"],
  },
  {
    label: "规则",
    to: "/rules",
    icon: "command",
    keywords: "rule 规则 自动化",
    permissions: ["rule.rule.read"],
  },
  {
    label: "设备包",
    to: "/admin/packages",
    icon: "product",
    keywords: "package 设备包 打包 安装",
    permissions: ["device.device.read"],
  },
  {
    label: "通知渠道",
    to: "/admin/channels",
    icon: "bell",
    keywords: "notification channel 通知 渠道",
    permissions: ["notification.channel.read"],
  },
];

const actionCommands: {
  label: string;
  to: string;
  icon: IconName;
  keywords: string;
  permissions: string[];
}[] = [
  {
    label: "新建规则",
    to: "/rules/new",
    icon: "command",
    keywords: "new rule 新建 规则",
    permissions: ["rule.rule.write"],
  },
  {
    label: "新建采集器",
    to: "/collectors?create=1",
    icon: "driver",
    keywords: "new collector 新建 采集 数据源",
    permissions: ["driver.driver.write"],
  },
  {
    label: "新建设备",
    to: "/devices?create=1",
    icon: "device",
    keywords: "new device 新建 设备",
    permissions: ["device.device.write"],
  },
  {
    label: "新建资产",
    to: "/assets?create=1",
    icon: "asset",
    keywords: "new asset 新建 资产",
    permissions: ["site.asset.write"],
  },
  {
    label: "组件与原型",
    to: "/design",
    icon: "dashboard",
    keywords: "design ui components 组件 原型 样式",
    permissions: [],
  },
];

const canSearchDevices = computed(
  () => !auth.isPlatformAdmin && auth.can("device.device.read"),
);
const canSearchProducts = computed(
  () => !auth.isPlatformAdmin && auth.can("product.product.read"),
);

const { theme, density, setTheme, setDensity } = useAppearance();

const instantActions = computed<CommandItem[]>(() => {
  const next: CommandItem[] = [
    {
      id: "run-refresh",
      label: "刷新当前页面",
      group: "动作",
      icon: "overview",
      keywords: "refresh reload 刷新 重载 重新加载",
      run: () => window.location.reload(),
    },
  ];
  for (const option of [
    { value: "light", label: "浅色" },
    { value: "dark", label: "深色" },
    { value: "control", label: "控制室" },
  ] as const) {
    if (option.value === theme.value) continue;
    next.push({
      id: `run-theme-${option.value}`,
      label: `切换到${option.label}主题`,
      group: "动作",
      icon: "dashboard",
      keywords: `theme appearance 主题 外观 皮肤 ${option.label}`,
      run: () => setTheme(option.value),
    });
  }
  for (const option of [
    { value: "comfortable", label: "标准" },
    { value: "compact", label: "紧凑" },
  ] as const) {
    if (option.value === density.value) continue;
    next.push({
      id: `run-density-${option.value}`,
      label: `切换到${option.label}密度`,
      group: "动作",
      icon: "group",
      keywords: `density 密度 表格 行高 ${option.label}`,
      run: () => setDensity(option.value),
    });
  }
  const needle = query.value.trim().toLowerCase();
  return next.filter(
    (item) =>
      !needle ||
      `${item.label} ${item.keywords ?? ""}`.toLowerCase().includes(needle),
  );
});

const visibleRouteCommands = computed(() => {
  if (auth.isPlatformAdmin) {
    // Platform administrators have exactly one business surface.
    return routeCommands.filter(
      (command) => command.to === "/admin/tenants",
    );
  }
  return routeCommands.filter((command) =>
    auth.canAny(command.permissions),
  );
});

const actionMatches = computed<CommandItem[]>(() => {
  if (auth.isPlatformAdmin) return [];
  const needle = query.value.trim().toLowerCase();
  return actionCommands
    .filter((command) => auth.canAny(command.permissions))
    .filter(
      (command) =>
        !needle ||
        `${command.label} ${command.keywords}`.toLowerCase().includes(needle),
    )
    .map((command) => ({
      id: `action-${command.to.replace(/\W+/g, "-")}`,
      label: command.label,
      group: "动作" as const,
      icon: command.icon,
      to: command.to,
    }));
});

const routeMatches = computed<CommandItem[]>(() => {
  const needle = query.value.trim().toLowerCase();
  return visibleRouteCommands.value
    .filter(
      (command) =>
        !needle ||
        `${command.label} ${command.keywords}`.toLowerCase().includes(needle),
    )
    .map((command) => ({
      id: `route-${command.to.replace(/\//g, "-")}`,
      label: command.label,
      group: "页面" as const,
      icon: command.icon,
      to: command.to,
    }));
});

const groups = computed(() => {
  const result: { name: string; items: CommandItem[] }[] = [];
  const actions = [...instantActions.value, ...actionMatches.value];
  if (actions.length > 0) {
    result.push({ name: "动作", items: actions });
  }
  result.push({ name: "页面", items: routeMatches.value });
  if (canSearchDevices.value) {
    result.push({ name: "设备", items: deviceResults.value });
  }
  if (canSearchProducts.value) {
    result.push({ name: "产品", items: productResults.value });
  }
  return result;
});

const items = computed<CommandItem[]>(() =>
  groups.value.flatMap((group) => group.items),
);

const activeId = computed(() => items.value[activeIndex.value]?.id);

const hasQuery = computed(() => query.value.trim().length > 0);

const showEmpty = computed(
  () =>
    hasQuery.value &&
    !loading.value &&
    items.value.length === 0 &&
    !deviceError.value &&
    !productError.value,
);

const searchErrorText = computed(() => {
  if (deviceError.value && productError.value) return "搜索失败，请稍后重试";
  if (deviceError.value) return "设备搜索失败，请稍后重试";
  if (productError.value) return "产品搜索失败，请稍后重试";
  return "";
});

function toItems(
  raw: unknown,
  kind: "device" | "product",
  group: "设备" | "产品",
  needle: string,
): CommandItem[] {
  if (!Array.isArray(raw)) return [];
  const term = needle.toLowerCase();
  return (raw as Record<string, unknown>[])
    .filter((entry) => {
      const text = `${String(entry.code ?? "")} ${String(entry.name ?? "")}`.toLowerCase();
      return text.includes(term);
    })
    .slice(0, 5)
    .map((entry) => ({
      id: `${kind}-${String(entry.id)}`,
      label: String(entry.name || entry.code || `#${entry.id}`),
      sub: entry.code ? String(entry.code) : undefined,
      group,
      icon: kind === "device" ? ("device" as const) : ("product" as const),
      to:
        kind === "device" ? `/devices/${String(entry.id)}` : `/products/${String(entry.id)}`,
    }));
}

async function runSearch(term: string) {
  const controller = new AbortController();
  activeController = controller;
  const seq = ++requestSeq;
  loading.value = true;
  deviceError.value = false;
  productError.value = false;

  const searchDevices = canSearchDevices.value;
  const searchProducts = canSearchProducts.value;
  const [devices, products] = await Promise.allSettled([
    searchDevices
      ? api.get("/devices", {
          params: { search: term },
          signal: controller.signal,
        })
      : Promise.resolve({ data: { items: [] } }),
    searchProducts
      ? api.get("/products", {
          params: { search: term },
          signal: controller.signal,
        })
      : Promise.resolve({ data: { items: [] } }),
  ]);

  if (
    controller.signal.aborted ||
    seq !== requestSeq ||
    query.value.trim() !== term
  ) {
    return;
  }

  deviceResults.value =
    devices.status === "fulfilled"
      ? toItems(devices.value.data?.items, "device", "设备", term)
      : [];
  productResults.value =
    products.status === "fulfilled"
      ? toItems(products.value.data?.items, "product", "产品", term)
      : [];
  deviceError.value = searchDevices && devices.status === "rejected";
  productError.value = searchProducts && products.status === "rejected";
  activeController = null;
  loading.value = false;
}

watch(query, (value) => {
  activeIndex.value = 0;
  if (debounceTimer) clearTimeout(debounceTimer);
  activeController?.abort();
  activeController = null;
  requestSeq += 1;

  // Clear stale rows immediately so nothing from the previous query is
  // selectable while the next debounce timer is pending.
  deviceResults.value = [];
  productResults.value = [];
  deviceError.value = false;
  productError.value = false;

  const term = value.trim();
  if (
    !term ||
    (!canSearchDevices.value && !canSearchProducts.value)
  ) {
    loading.value = false;
    return;
  }

  loading.value = true;
  debounceTimer = setTimeout(() => runSearch(term), 250);
});

watch(open, (isOpen) => {
  if (isOpen) {
    lastFocused = document.activeElement as HTMLElement | null;
    query.value = "";
    activeIndex.value = 0;
    deviceResults.value = [];
    productResults.value = [];
    deviceError.value = false;
    productError.value = false;
    loading.value = false;
    nextTick(() => inputRef.value?.focus());
  } else {
    if (debounceTimer) clearTimeout(debounceTimer);
    activeController?.abort();
    activeController = null;
    requestSeq += 1;
    loading.value = false;
    // Remove the background `inert` flag before returning focus.
    nextTick(() => lastFocused?.focus?.());
  }
});

function close() {
  open.value = false;
}

function move(delta: number) {
  const total = items.value.length;
  if (!total) return;
  activeIndex.value = (activeIndex.value + delta + total) % total;
  scrollActive();
}

function scrollActive() {
  const id = items.value[activeIndex.value]?.id;
  if (!id) return;
  nextTick(() => document.getElementById(id)?.scrollIntoView({ block: "nearest" }));
}

function setActive(item: CommandItem) {
  const index = items.value.findIndex((entry) => entry.id === item.id);
  if (index >= 0) activeIndex.value = index;
}

function choose(index: number) {
  const item = items.value[index];
  if (!item) return;
  close();
  if (item.run) {
    item.run();
    return;
  }
  if (item.to) void router.push(item.to);
}

function chooseById(item: CommandItem) {
  const index = items.value.findIndex((entry) => entry.id === item.id);
  if (index >= 0) choose(index);
}

function onInputKeydown(event: KeyboardEvent) {
  if (event.key === "ArrowDown") {
    event.preventDefault();
    move(1);
  } else if (event.key === "ArrowUp") {
    event.preventDefault();
    move(-1);
  } else if (event.key === "Enter") {
    event.preventDefault();
    choose(activeIndex.value);
  } else if (event.key === "Escape") {
    event.preventDefault();
    close();
  }
}

/** Visible, enabled elements inside the dialog that can receive focus. */
function focusableElements(): HTMLElement[] {
  const root = dialogRef.value;
  if (!root) return [];
  return Array.from(
    root.querySelectorAll<HTMLElement>(
      'input, button, [href], [tabindex]:not([tabindex="-1"])',
    ),
  ).filter(
    (element) =>
      !element.hasAttribute("disabled") &&
      element.tabIndex >= 0 &&
      element.offsetParent !== null,
  );
}

/**
 * Keep Tab / Shift+Tab inside the dialog while it is open. The app shell is
 * also marked `inert`, so background links are not reachable by any route.
 */
function onDialogKeydown(event: KeyboardEvent) {
  if (event.key !== "Tab") return;

  const focusables = focusableElements();
  if (!focusables.length) {
    event.preventDefault();
    return;
  }

  const first = focusables[0];
  const last = focusables[focusables.length - 1];
  const active = document.activeElement as HTMLElement | null;
  const inside = !!active && !!dialogRef.value?.contains(active);

  if (event.shiftKey) {
    if (!inside || active === first) {
      event.preventDefault();
      last.focus();
    }
  } else if (!inside || active === last) {
    event.preventDefault();
    first.focus();
  }
}

function onGlobalKeydown(event: KeyboardEvent) {
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
    event.preventDefault();
    open.value = !open.value;
    return;
  }
  if (event.key === "Escape" && open.value) {
    event.preventDefault();
    close();
  }
}

onMounted(() => window.addEventListener("keydown", onGlobalKeydown));

onUnmounted(() => {
  window.removeEventListener("keydown", onGlobalKeydown);
  if (debounceTimer) clearTimeout(debounceTimer);
});
</script>

<style scoped>
.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  white-space: nowrap;
  border: 0;
  clip: rect(0 0 0 0);
  clip-path: inset(50%);
}

.palette-overlay {
  position: fixed;
  inset: 0;
  z-index: 1000;
  display: flex;
  align-items: flex-start;
  justify-content: center;
  padding: 12vh 16px 16px;
  background: rgba(17, 28, 46, 0.24);
  backdrop-filter: blur(3px);
}

.palette {
  display: flex;
  width: 560px;
  max-width: min(92vw, 560px);
  max-height: 70vh;
  flex-direction: column;
  overflow: hidden;
  border: 1px solid var(--line);
  border-radius: 16px;
  background: var(--card);
  box-shadow: var(--shadow-2);
}

.palette-input {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 14px 16px;
  border-bottom: 1px solid var(--line);
}

.palette-search-icon {
  color: var(--muted);
}

.palette-input input {
  flex: 1;
  min-width: 0;
  border: 0;
  background: transparent;
  color: var(--ink);
  font-size: 12px;
}

.palette-close {
  display: grid;
  width: 28px;
  height: 28px;
  flex: none;
  place-items: center;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--card);
  color: var(--muted);
}

.palette-close:hover {
  color: var(--ink);
}

.kbd {
  flex: none;
  padding: 2px 6px;
  border-radius: 5px;
  background: var(--surface-muted);
  color: var(--chip-ink);
  font-family: var(--font-mono);
  font-size: 12px;
}

.palette-list {
  min-height: 0;
  flex: 1;
  overflow-y: auto;
  padding: 6px;
}

.palette-group-label {
  padding: 8px 10px 4px;
  color: var(--muted);
  font-size: 12px;
  letter-spacing: 0.08em;
}

.palette-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 10px;
  border-radius: 10px;
  cursor: pointer;
}

.palette-item.is-active {
  background: color-mix(in srgb, var(--blue) 9%, var(--card));
}

.palette-item-icon {
  display: grid;
  width: 30px;
  height: 30px;
  flex: none;
  place-items: center;
  border-radius: 9px;
  background: var(--surface-muted);
  color: var(--muted);
}

.palette-item.is-active .palette-item-icon {
  background: color-mix(in srgb, var(--blue) 12%, var(--card));
  color: var(--blue);
}

.palette-item-text {
  display: grid;
  min-width: 0;
  gap: 1px;
}

.palette-item-label {
  overflow: hidden;
  font-size: 13px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.palette-item-sub {
  overflow: hidden;
  color: var(--muted);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.palette-item-group {
  margin-left: auto;
  padding: 2px 8px;
  border: 1px solid var(--line);
  border-radius: 999px;
  color: var(--muted);
  font-size: 12px;
  white-space: nowrap;
}

.palette-note {
  padding: 12px 12px 14px;
  color: var(--muted);
  font-size: 12px;
}

.palette-note.is-error {
  color: var(--red);
}

.palette-foot {
  display: flex;
  gap: 16px;
  padding: 9px 16px;
  border-top: 1px solid var(--line);
  background: var(--surface-subtle);
  color: var(--muted);
  font-size: 12px;
}

.palette-foot .kbd {
  margin-right: 3px;
}
</style>
