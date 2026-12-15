<template>
  <div
    class="preview-page"
    :class="{ 'is-embed': embed, 'is-kiosk': kiosk }"
    data-testid="dashboard-preview"
  >
    <header
      v-if="!embed && !kiosk"
      class="preview-topbar"
      data-testid="preview-header"
    >
      <div class="topbar-left">
        <button
          type="button"
          class="top-button"
          data-testid="preview-back"
          @click="goBack"
        >
          返回
        </button>
        <div class="name-block">
          <span class="dash-code mono" data-testid="preview-code">{{
            dashboard?.code || "dashboard"
          }}</span>
          <h1 class="preview-name" data-testid="preview-name">
            {{ dashboard?.name || "看板预览" }}
          </h1>
        </div>
      </div>
      <div class="topbar-actions">
        <span
          v-if="dashboard"
          class="updated-note"
          data-testid="preview-updated"
        >
          更新 {{ formatTime(dashboard.updated_at) }}
        </span>
        <button
          v-if="auth.can('dashboard.dashboard.share')"
          type="button"
          class="top-button"
          data-testid="preview-share"
          :disabled="!dashboard"
          @click="shareOpen = true"
        >
          分享
        </button>
        <button
          v-if="auth.can('dashboard.dashboard.write')"
          type="button"
          class="top-button primary"
          data-testid="preview-edit"
          :disabled="!dashboard"
          @click="goEdit"
        >
          编辑
        </button>
      </div>
    </header>

    <p v-if="loading" class="preview-state" role="status">
      正在加载看板…
    </p>

    <div v-else-if="loadError" class="preview-error" role="alert">
      <p class="error-text" data-testid="preview-error">{{ loadError }}</p>
      <div class="error-actions">
        <button type="button" class="top-button" @click="goBack">
          返回列表
        </button>
        <button type="button" class="top-button primary" @click="load">
          重试
        </button>
      </div>
    </div>

    <DashboardStage
      v-else-if="dashboard"
      :widgets="dashboard.widgets"
      :variables="viewVariables"
      :layout="dashboard.layout"
      empty-text="此看板还没有组件，进入编辑器添加组件。"
    />

    <ShareDialog
      v-model="shareOpen"
      :dashboard-id="dashboardId"
      :dashboard-name="dashboard?.name ?? ''"
      :is-public="isPublic"
      @updated="onShareUpdated"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { dashboardsApi, type Dashboard, type ResolvedDashboardEntity } from "../../api/dashboards";
import { apiErrorStatus, errorMessage, isAbortError } from "../../api/errors";
import { useAuthStore } from "../../stores/auth";
import DashboardStage from "./components/DashboardStage.vue";
import ShareDialog from "./components/ShareDialog.vue";

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();

const dashboardId = computed(() => Number(route.params.id));
const embed = computed(() => route.query.embed === "1");
const kiosk = computed(() => route.query.kiosk === "1");

const dashboard = ref<Dashboard | null>(null);
const resolvedEntities = ref<ResolvedDashboardEntity[]>([]);
const isPublic = ref(false);
const loading = ref(true);
const loadError = ref("");
const shareOpen = ref(false);

let loadController: AbortController | null = null;

function formatTime(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

const viewVariables = computed(() => {
  const base = dashboard.value?.variables ?? [];
  const entityVariables = resolvedEntities.value.flatMap((entity) => {
    const first = entity.device_ids[0];
    if (!first) return [];
    return [
      {
        key: entity.key,
        type: "device" as const,
        default: first,
        label: entity.name || entity.key,
      },
    ];
  });
  return [...base, ...entityVariables];
});

async function load(): Promise<void> {
  if (!Number.isInteger(dashboardId.value) || dashboardId.value <= 0) {
    loading.value = false;
    loadError.value = "无效的看板 ID。";
    return;
  }
  loadController?.abort();
  const controller = new AbortController();
  loadController = controller;
  loading.value = true;
  loadError.value = "";
  try {
    const document = await dashboardsApi.get(
      dashboardId.value,
      controller.signal,
    );
    if (controller.signal.aborted) return;
    dashboard.value = document;
    isPublic.value = document.is_public;
    resolvedEntities.value = await dashboardsApi
      .entities(dashboardId.value, controller.signal)
      .catch(() => []);
  } catch (reason) {
    if (isAbortError(reason) || controller.signal.aborted) return;
    loadError.value =
      apiErrorStatus(reason) === 404
        ? "看板不存在，或已被删除。"
        : `看板加载失败：${errorMessage(reason)}`;
  } finally {
    if (loadController === controller) loading.value = false;
  }
}

function goBack(): void {
  void router.push("/dashboards");
}

function goEdit(): void {
  void router.push(`/dashboards/${dashboardId.value}/edit`);
}

function onShareUpdated(next: boolean): void {
  isPublic.value = next;
  if (dashboard.value) {
    dashboard.value = { ...dashboard.value, is_public: next };
  }
}

onMounted(() => {
  void load();
});

onBeforeUnmount(() => {
  loadController?.abort();
});

watch(
  () => route.params.id,
  (next, previous) => {
    if (next !== previous) void load();
  },
);
</script>

<style scoped>
.preview-page {
  display: grid;
  gap: 12px;
  min-width: 0;
}

.preview-page.is-embed {
  gap: 0;
  padding: 0;
}

.preview-page.is-kiosk {
  gap: 0;
}

.preview-topbar {
  position: sticky;
  top: 0;
  z-index: 20;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 9px 12px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: color-mix(in srgb, var(--card) 92%, transparent);
  box-shadow: var(--shadow-1);
  backdrop-filter: blur(8px);
}

.topbar-left {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 10px;
}

.name-block {
  display: grid;
  min-width: 0;
  gap: 1px;
}

.dash-code {
  color: var(--muted);
  font-size: 12px;
  letter-spacing: 0.06em;
  text-transform: uppercase;
}

.preview-name {
  margin: 0;
  overflow: hidden;
  color: var(--ink);
  font-size: 16px;
  font-weight: 650;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.topbar-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 7px;
}

.updated-note {
  color: var(--muted);
  font-size: 12px;
}

.top-button {
  padding: 5px 12px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--card);
  color: var(--ink);
  font-size: 12px;
}

.top-button:hover:not(:disabled) {
  border-color: color-mix(in srgb, var(--blue) 32%, var(--line));
  color: var(--blue);
}

.top-button.primary {
  border-color: var(--blue);
  background: var(--blue);
  color: #fff;
}

.top-button.primary:hover:not(:disabled) {
  background: color-mix(in srgb, var(--blue) 88%, #000);
  color: #fff;
}

.top-button:disabled {
  opacity: 0.5;
}

.preview-state {
  margin: 40px 0;
  color: var(--muted);
  font-size: 13px;
  text-align: center;
}

.preview-error {
  display: grid;
  gap: 12px;
  padding: 24px;
  border: 1px solid color-mix(in srgb, var(--red) 30%, var(--line));
  border-radius: var(--radius);
  background: color-mix(in srgb, var(--red) 5%, var(--card));
  text-align: center;
}

.error-text {
  margin: 0;
  color: var(--red);
  font-size: 13px;
}

.error-actions {
  display: flex;
  justify-content: center;
  gap: 8px;
}
</style>
