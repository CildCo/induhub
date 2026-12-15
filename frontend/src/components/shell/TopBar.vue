<template>
  <header class="app-topbar">
    <button type="button" class="menu-btn" aria-label="打开导航" data-testid="sidebar-toggle" @click="$emit('toggle-sidebar')">
      <span class="menu-lines" aria-hidden="true"><i></i><i></i><i></i></span>
    </button>
    <nav class="crumb" aria-label="面包屑">
      <ol>
        <li><RouterLink :to="rootTo">{{ rootLabel }}</RouterLink></li>
        <li v-for="(item, index) in crumbs" :key="`${item.label}-${index}`">
          <RouterLink
            v-if="item.to && index < crumbs.length - 1"
            :to="item.to"
          >
            {{ item.label }}
          </RouterLink>
          <span v-else aria-current="page">{{ item.label }}</span>
        </li>
      </ol>
    </nav>

    <div class="topbar-actions">
      <button
        type="button"
        class="search-trigger"
        aria-label="搜索"
        @click="$emit('open-search')"
      >
        <IndustrialIcon name="search" :size="16" />
        <span class="search-text">搜索</span>
        <span class="kbd" aria-hidden="true">{{ shortcutLabel }}</span>
      </button>

      <div ref="appearanceRef" class="appearance">
        <button
          type="button"
          class="icon-btn"
          data-testid="appearance-toggle"
          aria-label="外观"
          :aria-expanded="appearanceOpen"
          aria-controls="appearance-popover"
          @click="appearanceOpen = !appearanceOpen"
        >
          <IndustrialIcon name="system" :size="18" />
        </button>
        <div
          v-if="appearanceOpen"
          id="appearance-popover"
          class="appearance-popover"
          role="dialog"
          aria-label="外观设置"
        >
          <strong>外观</strong>
          <span class="appearance-label">主题</span>
          <div class="appearance-options">
            <button
              v-for="option in THEME_OPTIONS"
              :key="option.value"
              type="button"
              class="appearance-option"
              :class="{ 'is-active': theme === option.value }"
              :data-testid="`appearance-theme-${option.value}`"
              :aria-pressed="theme === option.value"
              @click="setTheme(option.value)"
            >
              {{ option.label }}
            </button>
          </div>
          <span class="appearance-label">密度</span>
          <div class="appearance-options">
            <button
              v-for="option in DENSITY_OPTIONS"
              :key="option.value"
              type="button"
              class="appearance-option"
              :class="{ 'is-active': density === option.value }"
              :data-testid="`appearance-density-${option.value}`"
              :aria-pressed="density === option.value"
              @click="setDensity(option.value)"
            >
              {{ option.label }}
            </button>
          </div>
        </div>
      </div>

      <div v-if="canReadAlarms && !isAdminShell" ref="notifRef" class="notif">
        <button
          type="button"
          class="icon-btn"
          :aria-label="bellLabel"
          :aria-expanded="notifOpen"
          aria-controls="notif-popover"
          @click="notifOpen = !notifOpen"
        >
          <IndustrialIcon name="bell" :size="18" />
          <span
            v-if="alarmStore.activeCount > 0"
            class="bell-badge"
            data-testid="topbar-alarm-badge"
            aria-hidden="true"
          >
            {{ alarmStore.activeCount > 99 ? "99+" : alarmStore.activeCount }}
          </span>
        </button>
        <div
          v-if="notifOpen"
          id="notif-popover"
          class="notif-popover"
          role="dialog"
          aria-labelledby="notif-popover-title"
        >
          <strong id="notif-popover-title">通知</strong>
          <span v-if="alarmStore.activeCount > 0">
            {{ alarmStore.activeCount }} 条活动告警
          </span>
          <span v-else>暂无通知</span>
          <RouterLink
            class="notif-link"
            to="/alarms"
            data-testid="topbar-alarm-link"
            @click="notifOpen = false"
          >
            查看告警
          </RouterLink>
        </div>
      </div>

      <RouterLink
        v-if="!isAdminShell && auth.canEnterAdmin"
        class="shell-switch"
        to="/admin"
        data-testid="topbar-admin-link"
      >
        管理后台
      </RouterLink>
      <RouterLink
        v-if="isAdminShell && !auth.isPlatformAdmin"
        class="shell-switch"
        :to="auth.landingPath"
        data-testid="topbar-workspace-link"
      >
        业务工作台
      </RouterLink>

      <div class="user" data-testid="user-area">
        <template v-if="auth.restored">
          <span class="avatar" aria-hidden="true">{{ initials }}</span>
          <span class="user-name">{{ auth.user?.username ?? "未登录" }}</span>
          <span v-if="tenantTag" class="tenant-tag" data-testid="tenant-tag">
            {{ tenantTag }}
          </span>
          <button type="button" class="logout" @click="logout">退出</button>
        </template>
        <template v-else>
          <span
            class="avatar avatar-pending"
            aria-hidden="true"
            data-testid="user-pending"
          ></span>
          <span class="user-pending" aria-hidden="true"></span>
          <span class="sr-only" role="status">正在恢复会话</span>
        </template>
      </div>
    </div>
  </header>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import IndustrialIcon from "../icons/IndustrialIcon.vue";
import { useAuthStore } from "../../stores/auth";
import { useAlarmStore } from "../../stores/alarms";
import {
  useAppearance,
  type AppearanceDensity,
  type AppearanceTheme,
} from "../../composables/useAppearance";

defineEmits<{ (event: "open-search"): void; (event: "toggle-sidebar"): void }>();

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();
const alarmStore = useAlarmStore();
const { theme, density, setTheme, setDensity } = useAppearance();

const THEME_OPTIONS: { value: AppearanceTheme; label: string }[] = [
  { value: "light", label: "浅色" },
  { value: "dark", label: "深色" },
  { value: "control", label: "控制室" },
];

const DENSITY_OPTIONS: { value: AppearanceDensity; label: string }[] = [
  { value: "comfortable", label: "舒适" },
  { value: "compact", label: "紧凑" },
];

const bellLabel = computed(() =>
  alarmStore.activeCount > 0
    ? `通知，${alarmStore.activeCount} 条活动告警`
    : "通知",
);

const canReadAlarms = computed(
  () => !auth.isPlatformAdmin && auth.can("alarm.alarm.read"),
);

const isAdminShell = computed(() => route.meta.shell === "admin");
const rootLabel = computed(() => (isAdminShell.value ? "管理后台" : "工作台"));
const rootTo = computed(() => {
  if (!isAdminShell.value) return "/overview";
  return auth.isPlatformAdmin ? "/admin/tenants" : "/admin";
});

const tenantTag = computed(() => {
  if (!auth.restored || !auth.user) return "";
  if (auth.isPlatformAdmin) return "平台";
  return auth.tenantCode ?? "";
});

const crumbs = computed(() => {
  const meta = route.meta as { title?: string; section?: string; sectionTo?: string };
  const items: { label: string; to?: string }[] = [];
  if (meta.section) items.push({ label: meta.section, to: meta.sectionTo });
  if (meta.title) items.push({ label: meta.title });
  return items;
});

const shortcutLabel = computed(() =>
  /Mac|iPhone|iPad/i.test(navigator.platform) ? "⌘K" : "Ctrl K",
);

const initials = computed(() => (auth.user?.username ?? "OI").slice(0, 2).toUpperCase());

const notifOpen = ref(false);
const notifRef = ref<HTMLElement | null>(null);
const appearanceOpen = ref(false);
const appearanceRef = ref<HTMLElement | null>(null);

function onDocumentClick(event: MouseEvent) {
  const target = event.target as Node;
  if (
    notifOpen.value &&
    notifRef.value &&
    !notifRef.value.contains(target)
  ) {
    notifOpen.value = false;
  }
  if (
    appearanceOpen.value &&
    appearanceRef.value &&
    !appearanceRef.value.contains(target)
  ) {
    appearanceOpen.value = false;
  }
}

function onDocumentKeydown(event: KeyboardEvent) {
  if (event.key === "Escape") {
    notifOpen.value = false;
    appearanceOpen.value = false;
  }
}

onMounted(() => {
  document.addEventListener("click", onDocumentClick);
  document.addEventListener("keydown", onDocumentKeydown);
});

onUnmounted(() => {
  document.removeEventListener("click", onDocumentClick);
  document.removeEventListener("keydown", onDocumentKeydown);
});

function logout() {
  auth.logout();
  router.push("/login");
}
</script>

<style scoped>
.app-topbar {
  position: sticky;
  top: 0;
  z-index: 10;
  display: flex;
  height: 52px;
  flex: none;
  align-items: center;
  gap: 12px;
  padding: 0 20px;
  border-bottom: 1px solid var(--line);
  background: var(--card);
}

.menu-btn {
  display: none;
  width: 30px;
  height: 30px;
  place-items: center;
  border: 0;
  border-radius: var(--radius-sm);
  background: transparent;
}

.menu-btn:hover {
  background: var(--surface-muted);
}

.menu-lines {
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.menu-lines i {
  display: block;
  width: 15px;
  height: 1.5px;
  background: var(--ink);
}

.crumb {
  min-width: 0;
  overflow: hidden;
}

.crumb ol {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0;
  padding: 0;
  list-style: none;
  color: var(--muted);
  font-size: 12px;
  white-space: nowrap;
}

.crumb li {
  display: flex;
  align-items: center;
  gap: 8px;
}

.crumb li + li::before {
  color: var(--line);
  content: "/";
}

.crumb a:hover {
  color: var(--ink);
}

.crumb [aria-current="page"] {
  color: var(--ink);
  font-weight: 600;
}

.topbar-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-left: auto;
}

.search-trigger {
  display: flex;
  min-width: 220px;
  height: 32px;
  align-items: center;
  gap: 8px;
  padding: 0 10px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--card);
  color: var(--muted);
}

.search-trigger:hover {
  color: var(--ink);
  border-color: color-mix(in srgb, var(--blue) 24%, var(--line));
}

.search-text {
  font-size: var(--text-sm);
}

.kbd {
  margin-left: auto;
  padding: 2px 6px;
  border-radius: 5px;
  background: var(--surface-muted);
  color: var(--chip-ink);
  font-family: var(--font-mono);
  font-size: 12px;
}

.icon-btn {
  display: grid;
  width: 30px;
  height: 30px;
  place-items: center;
  border: 0;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--muted);
}

.icon-btn:hover {
  color: var(--ink);
}

.notif {
  position: relative;
}

.appearance {
  position: relative;
}

.appearance-popover {
  position: absolute;
  top: 46px;
  right: 0;
  display: grid;
  min-width: 208px;
  gap: 6px;
  padding: 14px 16px;
  border: 1px solid var(--line);
  border-radius: 14px;
  background: var(--card);
  box-shadow: var(--shadow-2);
}

.appearance-popover strong {
  font-size: 12px;
}

.appearance-label {
  margin-top: 2px;
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.04em;
  text-transform: uppercase;
}

.appearance-options {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 5px;
}

.appearance-options:last-child {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

.appearance-option {
  padding: 6px 8px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--surface-subtle);
  color: var(--muted);
  font-size: 12px;
  white-space: nowrap;
}

.appearance-option:hover {
  border-color: color-mix(in srgb, var(--blue) 30%, var(--line));
  color: var(--ink);
}

.appearance-option.is-active {
  border-color: var(--blue);
  background: color-mix(in srgb, var(--blue) 12%, var(--card));
  color: var(--blue);
  font-weight: 600;
}

.bell-badge {
  position: absolute;
  top: -3px;
  right: -4px;
  min-width: 15px;
  padding: 0 4px;
  border-radius: 999px;
  background: var(--red);
  color: var(--bg);
  font-family: var(--font-mono);
  font-size: 9px;
  font-weight: 700;
  line-height: 1.5;
  text-align: center;
}

.notif-link {
  margin-top: 2px;
  color: var(--blue);
  font-size: 12px;
  font-weight: 600;
}

.notif-popover {
  position: absolute;
  top: 46px;
  right: 0;
  display: grid;
  min-width: 200px;
  gap: 4px;
  padding: 14px 16px;
  border: 1px solid var(--line);
  border-radius: 14px;
  background: var(--card);
  box-shadow: var(--shadow-2);
  font-size: 12px;
}

.notif-popover strong {
  font-size: 12px;
}

.notif-popover span {
  color: var(--muted);
}

.shell-switch {
  padding: 6px 10px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  color: var(--muted);
  font-size: var(--text-sm);
}
.shell-switch:hover {
  border-color: var(--blue);
  color: var(--blue);
}
.user {
  display: flex;
  align-items: center;
  gap: 8px;
}

.avatar {
  display: grid;
  width: 32px;
  height: 32px;
  place-items: center;
  border-radius: 50%;
  background: color-mix(in srgb, var(--blue) 10%, var(--card));
  color: var(--blue);
  font-size: 12px;
  font-weight: 700;
}

.avatar-pending {
  background: var(--surface-muted);
}

.user-pending {
  width: 52px;
  height: 10px;
  border-radius: 999px;
  background: var(--surface-muted);
}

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

.user-name {
  max-width: 120px;
  overflow: hidden;
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.tenant-tag {
  max-width: 120px;
  overflow: hidden;
  padding: 2px 8px;
  border: 1px solid var(--line);
  border-radius: 999px;
  background: var(--surface-subtle);
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.logout {
  padding: 4px 2px;
  border: 0;
  background: transparent;
  color: var(--muted);
  font-size: 12px;
}

.logout:hover {
  color: var(--ink);
}

@media (max-width: 1100px) {
  .app-topbar {
    padding: 0 20px;
  }

  .search-trigger {
    min-width: 190px;
  }
}

@media (max-width: 1100px) {
  .menu-btn {
    display: grid;
  }
}

@media (max-width: 760px) {
  .app-topbar {
    gap: 8px;
    padding: 0 16px;
  }

  .search-trigger {
    width: 40px;
    min-width: 0;
    justify-content: center;
    padding: 0;
  }

  .search-text,
  .search-trigger .kbd,
  .user-name,
  .tenant-tag {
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
}
</style>
