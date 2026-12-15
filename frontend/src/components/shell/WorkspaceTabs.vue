<template>
  <div v-if="store.tabs.length" class="workspace-bar">
    <div
      class="workspace-tabs"
      role="tablist"
      aria-label="已打开的页面"
      data-testid="workspace-tabs"
    >
      <div
        v-for="tab in store.tabs"
        :key="tab.path"
        class="workspace-tab"
        :class="{ 'is-active': tab.path === route.path, 'is-pinned': tab.pinned }"
        role="tab"
        :aria-selected="tab.path === route.path"
        @contextmenu.prevent="openMenu($event, tab.path)"
      >
        <button
          type="button"
          class="tab-label"
          :title="tab.title"
          @click="activate(tab.path)"
        >
          {{ tab.title }}
        </button>
        <span v-if="tab.pinned" class="tab-pin" aria-hidden="true">·</span>
        <button
          v-else
          type="button"
          class="tab-close"
          :aria-label="`关闭 ${tab.title}`"
          @click.stop="close(tab.path)"
        >
          ×
        </button>
      </div>
    </div>

    <el-dropdown trigger="click" :persistent="false" @command="onCommand">
      <button
        type="button"
        class="tabs-more"
        aria-label="全部标签页"
        data-testid="workspace-tabs-more"
      >
        ⋯
      </button>
      <template #dropdown>
        <el-dropdown-menu>
          <el-dropdown-item
            v-for="tab in store.tabs"
            :key="`go-${tab.path}`"
            :command="`go:${tab.path}`"
          >
            {{ tab.title }}
          </el-dropdown-item>
          <el-dropdown-item divided command="others">关闭其他</el-dropdown-item>
          <el-dropdown-item command="all">关闭全部</el-dropdown-item>
        </el-dropdown-menu>
      </template>
    </el-dropdown>

    <div
      v-if="menu"
      ref="menuEl"
      class="tab-menu"
      role="menu"
      :style="{ left: `${menu.x}px`, top: `${menu.y}px` }"
    >
      <button
        type="button"
        role="menuitem"
        :disabled="isPinned(menu.path)"
        @click="runMenu('close')"
      >
        关闭
      </button>
      <button type="button" role="menuitem" @click="runMenu('others')">
        关闭其他
      </button>
      <button type="button" role="menuitem" @click="runMenu('all')">
        关闭全部
      </button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { useAuthStore } from "../../stores/auth";
import { useWorkspaceStore } from "../../stores/workspace";

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();
const store = useWorkspaceStore();

const menu = ref<{ x: number; y: number; path: string } | null>(null);
const menuEl = ref<HTMLElement | null>(null);

function isPinned(path: string): boolean {
  return store.tabs.some((tab) => tab.path === path && tab.pinned);
}

function activate(path: string) {
  if (path !== route.path) void router.push(path);
}

async function close(path: string) {
  const next = store.close(path);
  if (next) {
    await router.push(next);
  } else if (!store.tabs.length) {
    await router.push(auth.landingPath);
  }
}

async function closeOthers(path: string) {
  const next = store.closeOthers(path);
  if (next && next !== route.path) await router.push(next);
}

async function closeAll() {
  const next = store.closeAll();
  await router.push(next ?? auth.landingPath);
}

function openMenu(event: MouseEvent, path: string) {
  const width = 132;
  const height = 104;
  menu.value = {
    x: Math.min(event.clientX, window.innerWidth - width - 8),
    y: Math.min(event.clientY, window.innerHeight - height - 8),
    path,
  };
}

function runMenu(action: "close" | "others" | "all") {
  const path = menu.value?.path;
  menu.value = null;
  if (!path) return;
  if (action === "close") void close(path);
  else if (action === "others") void closeOthers(path);
  else void closeAll();
}

function onCommand(command: string) {
  if (command.startsWith("go:")) {
    void router.push(command.slice(3));
  } else if (command === "others") {
    void closeOthers(route.path);
  } else if (command === "all") {
    void closeAll();
  }
}

function dismiss(event: MouseEvent) {
  if (!menu.value) return;
  if (menuEl.value?.contains(event.target as Node)) return;
  menu.value = null;
}

function onKeydown(event: KeyboardEvent) {
  if (event.key === "Escape") menu.value = null;
}

onMounted(() => {
  document.addEventListener("click", dismiss);
  document.addEventListener("keydown", onKeydown);
});

onBeforeUnmount(() => {
  document.removeEventListener("click", dismiss);
  document.removeEventListener("keydown", onKeydown);
});
</script>

<style scoped>
.workspace-bar {
  display: flex;
  height: 40px;
  flex: none;
  align-items: flex-end;
  border-bottom: 1px solid var(--line);
  background: var(--surface-muted);
}

.workspace-tabs {
  display: flex;
  flex: 1;
  align-items: flex-end;
  gap: 2px;
  overflow-x: auto;
  overflow-y: hidden;
  padding: 0 4px 0 12px;
}

.workspace-tab {
  display: flex;
  height: 32px;
  flex: none;
  align-items: center;
  border: 1px solid transparent;
  border-bottom: 0;
  border-radius: var(--radius-sm) var(--radius-sm) 0 0;
  color: var(--muted);
}

.workspace-tab:hover {
  color: var(--ink);
}

.workspace-tab.is-active {
  border-color: var(--line);
  background: var(--card);
  color: var(--ink);
}

.tab-label {
  max-width: 180px;
  overflow: hidden;
  padding: 0 4px 0 12px;
  border: 0;
  background: transparent;
  color: inherit;
  font-size: var(--text-sm);
  font-weight: inherit;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.workspace-tab.is-active .tab-label {
  font-weight: 600;
}

.tab-pin {
  padding: 0 10px 0 2px;
  color: var(--faint);
}

.tab-close {
  display: grid;
  width: 22px;
  height: 22px;
  margin: 0 4px 0 0;
  place-items: center;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: var(--faint);
  font-size: 12px;
  line-height: 1;
}

.tab-close:hover {
  background: var(--surface-muted);
  color: var(--ink);
}

.tabs-more {
  flex: none;
  width: 32px;
  height: 32px;
  margin: 0 8px 4px 0;
  border: 0;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--muted);
  font-size: 16px;
  line-height: 1;
}

.tabs-more:hover {
  background: var(--card);
  color: var(--ink);
}

.tab-menu {
  position: fixed;
  z-index: 1200;
  display: flex;
  width: 132px;
  flex-direction: column;
  padding: 4px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--card);
  box-shadow: 0 8px 24px color-mix(in srgb, var(--ink) 14%, transparent);
}

.tab-menu button {
  padding: 7px 10px;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: var(--ink);
  font-size: var(--text-sm);
  text-align: left;
}

.tab-menu button:hover:not(:disabled) {
  background: var(--surface-muted);
}

.tab-menu button:disabled {
  color: var(--faint);
}
</style>
