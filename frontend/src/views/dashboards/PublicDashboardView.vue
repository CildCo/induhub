<template>
  <div
    class="public-page"
    :class="{ 'is-embed': embed, 'is-kiosk': kiosk }"
    data-testid="public-dashboard"
  >
    <header
      v-if="!embed && !kiosk"
      class="public-topbar"
      data-testid="public-dashboard-header"
    >
      <div class="title-block">
        <span class="dash-code mono">{{ dashboard?.code || "dashboard" }}</span>
        <h1 class="public-name" data-testid="public-dashboard-name">
          {{ dashboard?.name || "分享看板" }}
        </h1>
      </div>
      <div class="topbar-meta">
        <span class="readonly-badge">只读分享</span>
        <span v-if="dashboard" class="updated-note">
          更新 {{ formatTime(dashboard.updated_at) }}
        </span>
      </div>
    </header>

    <p v-if="loading" class="public-state" role="status">
      正在加载看板…
    </p>

    <div
      v-else-if="unavailable"
      class="public-unavailable"
      role="alert"
      data-testid="public-dashboard-unavailable"
    >
      <IndustrialIcon name="alert" :size="30" class="unavailable-icon" />
      <h2 class="unavailable-title">分享链接不可用</h2>
      <p class="unavailable-text">
        该链接已失效、被撤销，或从未存在。请联系看板所有者重新生成分享链接。
      </p>
      <button type="button" class="public-button" @click="load">
        重试
      </button>
    </div>

    <div
      v-else-if="loadError"
      class="public-unavailable"
      role="alert"
      data-testid="public-dashboard-error"
    >
      <IndustrialIcon name="alert" :size="30" class="unavailable-icon" />
      <h2 class="unavailable-title">看板加载失败</h2>
      <p class="unavailable-text">{{ loadError }}</p>
      <button type="button" class="public-button" @click="load">
        重试
      </button>
    </div>

    <DashboardStage
      v-else-if="dashboard"
      :widgets="dashboard.widgets"
      :variables="viewVariables"
      :layout="dashboard.layout"
      mode="public"
      :public-token="token"
      empty-text="此分享看板还没有组件。"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import IndustrialIcon from "../../components/icons/IndustrialIcon.vue";
import {
  dashboardsApi,
  type PublicDashboard,
  type ResolvedDashboardEntity,
} from "../../api/dashboards";
import { apiErrorStatus, errorMessage, isAbortError } from "../../api/errors";
import DashboardStage from "./components/DashboardStage.vue";

const route = useRoute();

const token = computed(() => String(route.params.token ?? ""));
const embed = computed(() => route.query.embed === "1");
const kiosk = computed(() => route.query.kiosk === "1");

const dashboard = ref<PublicDashboard | null>(null);
const resolvedEntities = ref<ResolvedDashboardEntity[]>([]);
const loading = ref(true);
const unavailable = ref(false);
const loadError = ref("");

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
  if (!token.value) {
    loading.value = false;
    unavailable.value = true;
    return;
  }
  loadController?.abort();
  const controller = new AbortController();
  loadController = controller;
  loading.value = true;
  unavailable.value = false;
  loadError.value = "";
  try {
    const result = await dashboardsApi.publicGet(
      token.value,
      controller.signal,
    );
    if (controller.signal.aborted) return;
    dashboard.value = result;
    resolvedEntities.value = await dashboardsApi
      .publicEntities(token.value, controller.signal)
      .catch(() => []);
  } catch (reason) {
    if (isAbortError(reason) || controller.signal.aborted) return;
    if (apiErrorStatus(reason) === 404) {
      dashboard.value = null;
      unavailable.value = true;
    } else {
      loadError.value = `看板加载失败：${errorMessage(reason)}`;
    }
  } finally {
    if (loadController === controller) loading.value = false;
  }
}

onMounted(() => {
  void load();
});

onBeforeUnmount(() => {
  loadController?.abort();
});

watch(
  () => route.params.token,
  (next, previous) => {
    if (next !== previous) void load();
  },
);
</script>

<style scoped>
.public-page {
  display: grid;
  gap: 14px;
  min-width: 0;
  min-height: 100vh;
  padding: 20px clamp(16px, 3vw, 40px) 40px;
  background: var(--bg);
}

.public-page.is-embed {
  gap: 0;
  padding: 0;
}

.public-page.is-kiosk {
  gap: 0;
}

.public-topbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 11px 14px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--card);
  box-shadow: var(--shadow-1);
}

.title-block {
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

.public-name {
  margin: 0;
  overflow: hidden;
  color: var(--ink);
  font-size: 17px;
  font-weight: 650;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.topbar-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

.readonly-badge {
  padding: 2px 9px;
  border: 1px solid color-mix(in srgb, var(--sky) 28%, var(--line));
  border-radius: 999px;
  background: color-mix(in srgb, var(--sky) 9%, var(--card));
  color: var(--sky);
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
}

.updated-note {
  color: var(--muted);
  font-size: 12px;
}

.public-state {
  margin: 60px 0;
  color: var(--muted);
  font-size: 13px;
  text-align: center;
}

.public-unavailable {
  display: flex;
  min-height: 360px;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  padding: 32px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--card);
  text-align: center;
}

.unavailable-icon {
  color: var(--amber);
}

.unavailable-title {
  margin: 0;
  color: var(--ink);
  font-size: 17px;
  font-weight: 650;
}

.unavailable-text {
  max-width: 460px;
  margin: 0;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.6;
}

.public-button {
  margin-top: 4px;
  padding: 5px 14px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--card);
  color: var(--ink);
  font-size: 12px;
}

.public-button:hover {
  border-color: color-mix(in srgb, var(--blue) 32%, var(--line));
  color: var(--blue);
}
</style>
