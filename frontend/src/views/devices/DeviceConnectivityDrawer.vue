<template>
  <el-drawer
    :model-value="modelValue"
    title="连接检查"
    size="520px"
    @update:model-value="onVisibility"
    @closed="reset"
  >
    <div class="drawer-body" data-testid="device-connectivity-drawer">
      <div class="drawer-head">
        <p class="drawer-note">
          刷新后读取平台最近一次观测结果；端点可直接复制到设备侧配置。
        </p>
        <el-button
          data-testid="device-connectivity-refresh"
          :loading="loading"
          @click="load"
        >
          {{ loading ? "刷新中…" : "刷新" }}
        </el-button>
      </div>

      <p v-if="error" class="drawer-error" role="alert">{{ error }}</p>
      <p v-else-if="loading && !summary" class="drawer-muted" role="status">
        正在加载连接检查…
      </p>
      <p v-else-if="!summary" class="drawer-muted">暂无接入检查</p>

      <template v-else>
        <p class="drawer-device">
          <span class="mono">{{ summary.device.code }}</span>
          <span class="drawer-muted">{{ summary.device.name }}</span>
        </p>
        <DeviceCommissioningView :summary="summary" section="all" />
      </template>
    </div>
  </el-drawer>
</template>

<script setup lang="ts">
import { ref, watch } from "vue";
import { devicesApi, type CommissioningSummary } from "../../api/d2";
import { errorMessage } from "../../api/errors";
import DeviceCommissioningView from "./DeviceCommissioningView.vue";

/**
 * Connectivity drawer opened after onboarding or from the list. It fetches the
 * same commissioning summary as the detail tab; nothing is cached or persisted.
 */
const props = defineProps<{
  modelValue: boolean;
  deviceId: number | null;
}>();

const emit = defineEmits<{
  (event: "update:modelValue", value: boolean): void;
}>();

const summary = ref<CommissioningSummary | null>(null);
const loading = ref(false);
const error = ref("");

let controller: AbortController | null = null;

watch(
  () => [props.modelValue, props.deviceId] as const,
  ([open, id]) => {
    if (open && id !== null) void load();
    else if (!open) reset();
  },
  { immediate: true },
);

function onVisibility(value: boolean): void {
  emit("update:modelValue", value);
}

function reset(): void {
  controller?.abort();
  controller = null;
  summary.value = null;
  loading.value = false;
  error.value = "";
}

async function load(): Promise<void> {
  const id = props.deviceId;
  if (id === null) return;

  controller?.abort();
  const current = new AbortController();
  controller = current;

  loading.value = true;
  error.value = "";
  try {
    const result = await devicesApi.commissioning(id, current.signal);
    if (current.signal.aborted) return;
    summary.value = result;
  } catch (reason) {
    if (current.signal.aborted) return;
    error.value = `连接检查加载失败：${errorMessage(reason)}`;
  } finally {
    if (current === controller) loading.value = false;
  }
}
</script>

<style scoped>
.drawer-body {
  display: grid;
  gap: var(--space-4);
}

.drawer-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-3);
}

.drawer-note {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.5;
}

.drawer-device {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 8px;
  margin: 0;
  font-size: 13px;
  font-weight: 600;
}

.drawer-error {
  margin: 0;
  padding: 8px 11px;
  border: 1px solid color-mix(in srgb, var(--red) 25%, var(--line));
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--red) 5%, var(--card));
  color: var(--red);
  font-size: 12px;
  line-height: 1.5;
}

.drawer-muted {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
}

.mono {
  font-family: var(--font-mono);
}
</style>
