<template>
  <div class="app-shell">
    <a class="skip-link" href="#main-content" :inert="paletteOpen || undefined">
      跳到主要内容
    </a>
    <RailNav :open="sidebarOpen" :admin="admin" :inert="paletteOpen || undefined" @close="sidebarOpen = false" />
    <div v-if="sidebarOpen" class="sidebar-backdrop" aria-hidden="true" @click="sidebarOpen = false"></div>
    <div class="app-main" :inert="paletteOpen || undefined">
      <WorkspaceTabs v-if="showTabs" />
      <TopBar @open-search="paletteOpen = true" @toggle-sidebar="sidebarOpen = !sidebarOpen" />
      <main id="main-content" class="app-content" tabindex="-1">
        <slot />
      </main>
    </div>
    <CommandPalette v-model:open="paletteOpen" />
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { ElMessage } from "element-plus";
import RailNav from "./RailNav.vue";
import TopBar from "./TopBar.vue";
import WorkspaceTabs from "./WorkspaceTabs.vue";
import CommandPalette from "./CommandPalette.vue";
import { useAlarmStore } from "../../stores/alarms";
import { useAuthStore } from "../../stores/auth";
import { useWorkspaceStore } from "../../stores/workspace";

const props = withDefaults(defineProps<{ admin?: boolean }>(), { admin: false });
const paletteOpen = ref(false);
const sidebarOpen = ref(false);
const route = useRoute();
const alarmStore = useAlarmStore();
const auth = useAuthStore();
const workspace = useWorkspaceStore();

const showTabs = computed(() => {
  if (props.admin) return false;
  const meta = route.meta as { title?: string; workspace?: boolean };
  return Boolean(meta.title) && meta.workspace !== false;
});

function syncWorkspace() {
  const meta = route.meta as { title?: string; workspace?: boolean };
  if (showTabs.value && meta.title) {
    // The landing page is pinned: closing every other tab must not leave an
    // empty bar, and closing "all" keeps somewhere to land.
    workspace.sync(route.path, meta.title, route.path === auth.landingPath);
  }
}

watch(
  () => workspace.evicted,
  (title) => {
    if (title) {
      ElMessage.info(`标签页已达上限，已自动关闭「${title}」`);
      workspace.evicted = "";
    }
  },
);

onMounted(() => {
  void alarmStore.refresh();
  syncWorkspace();
});

watch(
  () => route.path,
  () => {
    void alarmStore.refresh();
    syncWorkspace();
    sidebarOpen.value = false;
  },
);

onBeforeUnmount(() => {
  alarmStore.dispose();
});
</script>

<style scoped>
.app-shell {
  display: grid;
  grid-template-columns: 220px minmax(0, 1fr);
  min-height: 100vh;
  background: var(--bg);
}

.skip-link {
  position: absolute;
  top: 8px;
  left: 8px;
  z-index: 1100;
  padding: 8px 14px;
  border-radius: var(--radius-sm);
  background: var(--primary-action-bg);
  color: var(--primary-action-ink);
  font-size: var(--text-sm);
  transform: translateY(-200%);
}

.skip-link:focus {
  transform: none;
}

.app-main {
  display: flex;
  min-width: 0;
  flex-direction: column;
}

.app-content {
  width: 100%;
  max-width: 1520px;
  min-width: 0;
  flex: 1;
  align-self: center;
  padding: 20px 24px 32px;
}

.sidebar-backdrop {
  display: none;
}

@media (max-width: 1100px) {
  .app-shell {
    grid-template-columns: minmax(0, 1fr);
  }

  .sidebar-backdrop {
    position: fixed;
    inset: 0;
    z-index: 35;
    display: block;
    background: rgba(16, 24, 40, 0.4);
  }
}

@media (max-width: 760px) {
  .app-content {
    padding: 14px 16px 28px;
  }
}
</style>
