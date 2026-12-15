<template>
  <aside class="app-sidebar" :class="{ 'is-open': open }" data-testid="rail">
    <RouterLink class="sidebar-brand" :to="homePath" aria-label="InduHub 首页" @click="$emit('close')">
      <span class="brand-tile"><IndustrialIcon name="gateway" :size="18" /></span>
      <span class="brand-text">
        <strong>InduHub</strong>
        <small>工业物联网平台</small>
      </span>
    </RouterLink>

    <nav class="sidebar-nav" aria-label="主导航">
      <template v-for="group in groups" :key="group.name">
        <p class="nav-group">{{ group.name }}</p>
        <RouterLink
          v-for="item in group.items"
          :key="item.to"
          :to="item.to"
          class="nav-item"
          :class="{ 'is-active': isActive(item.to) }"
          :aria-current="isActive(item.to) ? 'page' : undefined"
          :aria-label="item.to === '/alarms' && canReadAlarms ? alarmLabel : undefined"
          @click="$emit('close')"
        >
          <IndustrialIcon :name="item.icon" :size="18" />
          <span class="nav-label">{{ item.label }}</span>
          <span
            v-if="item.to === '/alarms' && canReadAlarms && alarmStore.activeCount > 0"
            class="nav-badge"
            data-testid="rail-alarm-badge"
            aria-hidden="true"
          >
            {{ alarmStore.activeCount > 99 ? "99+" : alarmStore.activeCount }}
          </span>
        </RouterLink>
      </template>
    </nav>

    <div class="sidebar-foot">
      <span class="env-dot" aria-hidden="true"></span>
      <span>{{ admin ? "管理后台" : "生产环境" }}</span>
      <span class="env-version mono">v0.1</span>
    </div>
  </aside>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { useRoute } from "vue-router";
import IndustrialIcon from "../icons/IndustrialIcon.vue";
import { useAlarmStore } from "../../stores/alarms";
import { useAuthStore } from "../../stores/auth";
import {
  ADMIN_NAV_ITEMS,
  PLATFORM_NAV_ITEMS,
  TENANT_NAV_ITEMS,
  type NavItem,
} from "../../navigation";

const props = defineProps<{ open?: boolean; admin?: boolean }>();
defineEmits<{ (event: "close"): void }>();

const route = useRoute();
const alarmStore = useAlarmStore();
const auth = useAuthStore();

const canReadAlarms = computed(() => auth.can("alarm.alarm.read"));

const alarmLabel = computed(() =>
  canReadAlarms.value && alarmStore.activeCount > 0
    ? `告警，${alarmStore.activeCount} 条活动告警`
    : undefined,
);

const items = computed<NavItem[]>(() => {
  if (props.admin) {
    if (auth.isPlatformAdmin) return PLATFORM_NAV_ITEMS;
    return ADMIN_NAV_ITEMS.filter((item) => auth.canAny(item.permissions));
  }
  return TENANT_NAV_ITEMS.filter((item) => auth.canAny(item.permissions));
});

const homePath = computed(() => {
  if (!props.admin) return auth.landingPath;
  return auth.isPlatformAdmin ? "/admin/tenants" : "/admin";
});

const groups = computed(() => {
  const result: { name: string; items: NavItem[] }[] = [];
  for (const item of items.value) {
    const name = item.group ?? "其他";
    let group = result.find((entry) => entry.name === name);
    if (!group) {
      group = { name, items: [] };
      result.push(group);
    }
    group.items.push(item);
  }
  return result;
});

function isActive(path: string) {
  if (path === "/admin") return route.path === "/admin";
  return route.path === path || route.path.startsWith(`${path}/`);
}
</script>

<style scoped>
.app-sidebar {
  position: sticky;
  top: 0;
  z-index: 40;
  display: flex;
  width: 220px;
  height: 100vh;
  flex: none;
  flex-direction: column;
  background: var(--surface-muted);
  border-right: 1px solid var(--line);
}

.sidebar-brand {
  display: flex;
  align-items: center;
  gap: 10px;
  height: 56px;
  padding: 0 16px;
  border-bottom: 1px solid var(--line);
  color: var(--ink);
}

.brand-tile {
  display: grid;
  width: 28px;
  height: 28px;
  flex: none;
  place-items: center;
  border-radius: 7px;
  background: var(--primary-action-bg);
  color: var(--primary-action-ink);
}

.brand-text {
  display: flex;
  min-width: 0;
  flex-direction: column;
  line-height: 1.2;
}

.brand-text strong {
  font-size: var(--text-md);
  font-weight: 650;
  letter-spacing: -0.01em;
}

.brand-text small {
  margin-top: 2px;
  color: var(--faint);
  font-size: 12px;
}

.sidebar-nav {
  flex: 1;
  overflow-y: auto;
  padding: 8px 10px 16px;
}

.nav-group {
  margin: 14px 8px 5px;
  color: var(--faint);
  font-size: 12px;
  font-weight: 650;
  letter-spacing: 0.06em;
}

.nav-group:first-child {
  margin-top: 6px;
}

.nav-item {
  position: relative;
  display: flex;
  align-items: center;
  gap: 9px;
  height: 36px;
  padding: 0 9px;
  border-radius: var(--radius-sm);
  color: var(--muted);
  font-size: var(--text-sm);
}

.nav-item:hover {
  background: color-mix(in srgb, var(--ink) 4%, transparent);
  color: var(--ink);
}

.nav-item.is-active {
  background: var(--blue-soft);
  color: var(--blue);
  font-weight: 600;
}

.nav-label {
  min-width: 0;
  flex: 1;
}

.nav-badge {
  min-width: 18px;
  padding: 1px 5px;
  border-radius: 9px;
  background: var(--red);
  color: #fff;
  font-family: var(--font-mono);
  font-size: 12px;
  font-weight: 700;
  line-height: 1.4;
  text-align: center;
}

.sidebar-foot {
  display: flex;
  align-items: center;
  gap: 7px;
  height: 40px;
  padding: 0 16px;
  border-top: 1px solid var(--line);
  color: var(--muted);
  font-size: var(--text-xs);
}

.env-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--green);
}

.env-version {
  margin-left: auto;
  color: var(--faint);
  font-size: 12px;
}

@media (max-width: 1100px) {
  .app-sidebar {
    position: fixed;
    left: 0;
    transform: translateX(-100%);
    transition: transform 160ms ease;
    box-shadow: var(--shadow-2);
  }

  .app-sidebar.is-open {
    transform: none;
  }
}
</style>
