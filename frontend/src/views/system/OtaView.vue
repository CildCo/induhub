<template>
  <div class="ota-page" data-testid="ota-page">
    <PageHeader
      title="OTA 升级"
      description="上传签名升级包，按设备、分组或标签创建升级任务，并跟踪灰度下发与回滚状态。"
    />

    <p v-if="statusLoading" class="ota-status" role="status">
      正在检查 OTA 状态…
    </p>
    <p
      v-else-if="statusError"
      class="ota-status is-error"
      role="alert"
      data-testid="ota-status-error"
    >
      {{ statusError }}
    </p>
    <section
      v-else-if="!enabled"
      class="ota-disabled"
      role="status"
      data-testid="ota-disabled"
    >
      <h2>OTA 未启用</h2>
      <p>
        当前部署未开启 OTA 升级。请联系管理员在 Helm values 中设置
        <code class="mono">ota.enabled=true</code> 并配置签名密钥与存储。
      </p>
    </section>

    <template v-else>
      <nav class="detail-tabs" role="tablist" aria-label="OTA 分区">
      <button
        v-for="(tab, index) in TABS"
        :key="tab.key"
        type="button"
        role="tab"
        class="tab-button"
        :class="{ 'is-active': activeTab === tab.key }"
        :id="`ota-tab-${tab.key}`"
        :aria-controls="`ota-panel-${tab.key}`"
        :aria-selected="activeTab === tab.key"
        :tabindex="activeTab === tab.key ? 0 : -1"
        :data-testid="`ota-tab-${tab.key}`"
        @click="selectTab(tab.key)"
        @keydown="onTabKeydown($event, index)"
      >
        {{ tab.label }}
      </button>
    </nav>

    <div
      v-if="activeTab === 'packages'"
      id="ota-panel-packages"
      class="tab-panel"
      role="tabpanel"
      aria-labelledby="ota-tab-packages"
      tabindex="0"
    >
      <OtaPackagesTab />
    </div>
    <div
      v-else
      id="ota-panel-jobs"
      class="tab-panel"
      role="tabpanel"
      aria-labelledby="ota-tab-jobs"
      tabindex="0"
    >
      <OtaJobsTab />
    </div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import PageHeader from "../../components/common/PageHeader.vue";
import { otaApi } from "../../api/ota";
import { apiErrorStatus, errorMessage } from "../../api/errors";
import OtaPackagesTab from "./ota/OtaPackagesTab.vue";
import OtaJobsTab from "./ota/OtaJobsTab.vue";

const statusLoading = ref(true);
const statusError = ref("");
const enabled = ref(false);
let statusController: AbortController | null = null;

onMounted(async () => {
  const controller = new AbortController();
  statusController = controller;
  try {
    const status = await otaApi.getStatus(controller.signal);
    if (controller.signal.aborted) return;
    enabled.value = status.enabled;
  } catch (reason) {
    if (controller.signal.aborted) return;
    if (apiErrorStatus(reason) === 404) {
      // Older deployments have no status route; the 404 also means OTA is off.
      enabled.value = false;
    } else {
      statusError.value = `OTA 状态检查失败：${errorMessage(reason)}`;
    }
  } finally {
    if (statusController === controller) statusLoading.value = false;
  }
});

onBeforeUnmount(() => {
  statusController?.abort();
});

const TABS = [
  { key: "packages", label: "升级包" },
  { key: "jobs", label: "升级任务" },
] as const;

type OtaTabKey = (typeof TABS)[number]["key"];

const route = useRoute();
const router = useRouter();

function isTab(value: unknown): value is OtaTabKey {
  return typeof value === "string" && TABS.some((tab) => tab.key === value);
}

const activeTab = computed<OtaTabKey>(() => {
  const raw = route.query.tab;
  const value = Array.isArray(raw) ? raw[0] : raw;
  return isTab(value) ? value : "packages";
});

function selectTab(tab: OtaTabKey): void {
  if (activeTab.value === tab) return;
  void router.replace({ query: { ...route.query, tab } });
}

/** WAI-ARIA tabs: Left/Right wrap, Home/End jump to the ends. */
function onTabKeydown(event: KeyboardEvent, index: number): void {
  let nextIndex = -1;
  if (event.key === "ArrowRight") {
    nextIndex = (index + 1) % TABS.length;
  } else if (event.key === "ArrowLeft") {
    nextIndex = (index - 1 + TABS.length) % TABS.length;
  } else if (event.key === "Home") {
    nextIndex = 0;
  } else if (event.key === "End") {
    nextIndex = TABS.length - 1;
  } else {
    return;
  }
  event.preventDefault();
  const tab = TABS[nextIndex];
  selectTab(tab.key);
  void nextTick(() => {
    document.getElementById(`ota-tab-${tab.key}`)?.focus();
  });
}
</script>

<style scoped>
.ota-page {
  display: flex;
  flex-direction: column;
  gap: var(--page-gap);
}

.ota-status {
  margin: 0;
  padding: 14px 16px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--card);
  color: var(--muted);
  font-size: var(--text-sm);
}

.ota-status.is-error {
  border-color: color-mix(in srgb, var(--red) 28%, var(--line));
  color: var(--red);
}

.ota-disabled {
  padding: 22px 20px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--card);
}

.ota-disabled h2 {
  margin: 0 0 8px;
  color: var(--ink);
  font-size: var(--text-lg);
}

.ota-disabled p {
  margin: 0;
  color: var(--muted);
  font-size: var(--text-sm);
  line-height: 1.6;
}

.mono {
  font-family: var(--font-mono);
}
</style>
