<template>
  <BentoCard
    data-testid="card-telemetry"
    title="实时遥测"
    icon="sensor"
    :span="8"
    :loading="devicesLoading || telemetryLoading"
    :error="error"
    :empty="!devicesLoading && !error && devices.length === 0"
    @retry="$emit('retry')"
  >
    <template #actions>
      <el-select
        v-if="!devicesLoading && !devicesError && devices.length > 0"
        class="device-select"
        aria-label="选择设备"
        data-testid="device-select"
        :model-value="selectedDeviceId ?? undefined"
        @update:model-value="onSelect"
      >
        <el-option
          v-for="device in devices"
          :key="device.id"
          :label="`${device.name}（${device.code}）`"
          :value="device.id"
        />
      </el-select>
    </template>
    <template #empty>
      <span>暂无设备</span>
      <RouterLink class="inline-link" to="/devices">前往设备</RouterLink>
    </template>

    <div v-if="selectedDevice" class="telemetry">
      <p class="telemetry-device" data-testid="telemetry-device">
        {{ selectedDevice.name }} · <span class="mono">{{ selectedDevice.code }}</span>
      </p>
      <div
        v-if="latestReading"
        class="telemetry-value"
        data-testid="telemetry-value"
      >
        <StatValue :value="latestReading.value" :unit="latestReading.unit" />
        <span
          v-if="!latestReadingIsNumeric"
          class="non-numeric-hint"
          data-testid="telemetry-non-numeric"
        >
          非数值
        </span>
        <span v-if="latestReading.quality !== 0" class="quality-badge">
          质量 {{ latestReading.quality }}
        </span>
      </div>
      <p v-else class="telemetry-none">暂无读数</p>
      <p v-if="latestReading" class="telemetry-point">
        {{ latestReading.point_name }} ·
        <span class="mono">{{ latestReading.point_code }}</span>
      </p>
      <div class="spark-wrap">
        <Sparkline
          v-if="seriesPoints.length"
          :points="seriesPoints"
          :label="sparkLabel"
        />
        <p v-else-if="seriesError" class="inline-error">
          <span>{{ seriesError }}</span>
          <button type="button" class="inline-retry" @click="$emit('retry-series')">
            重试
          </button>
        </p>
        <p v-else class="spark-none">近 1 小时暂无数据</p>
      </div>
    </div>
  </BentoCard>
</template>

<script setup lang="ts">
import type { Device, LatestReading } from "../../api/client";
import BentoCard from "../../components/bento/BentoCard.vue";
import Sparkline from "../../components/bento/Sparkline.vue";
import StatValue from "../../components/bento/StatValue.vue";
import type { SparkPoint } from "./useOverviewData";

defineProps<{
  devices: Device[];
  devicesLoading: boolean;
  devicesError: string;
  selectedDeviceId: number | null;
  selectedDevice: Device | null;
  latestReading: LatestReading | null;
  latestReadingIsNumeric: boolean;
  seriesPoints: SparkPoint[];
  sparkLabel: string;
  telemetryLoading: boolean;
  error: string;
  seriesError: string;
}>();

const emit = defineEmits<{
  (event: "select", deviceId: number): void;
  (event: "retry"): void;
  (event: "retry-series"): void;
}>();

function onSelect(value: number): void {
  if (Number.isFinite(value)) emit("select", value);
}
</script>

<style scoped>
.device-select {
  width: 250px;
}

.telemetry {
  display: grid;
  gap: 4px;
}

.telemetry-device {
  margin: 0 0 4px;
  overflow: hidden;
  color: var(--muted);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.telemetry-value {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 10px;
}

.quality-badge {
  padding: 2px 7px;
  border-radius: 999px;
  background: color-mix(in srgb, var(--amber) 10%, #ffffff);
  color: #92400e;
  font-size: 12px;
  font-weight: 600;
}

.non-numeric-hint {
  padding: 2px 7px;
  border-radius: 999px;
  background: #f1f5f9;
  color: #475569;
  font-size: 12px;
  font-weight: 600;
}

.telemetry-point {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
}

.telemetry-none {
  margin: 0;
  padding: 24px 0;
  color: var(--muted);
  font-size: 12px;
  text-align: center;
}

.spark-wrap {
  margin-top: 4px;
}

.spark-none,
.inline-error {
  margin: 0;
  padding: 34px 0;
  font-size: 12px;
  text-align: center;
}

.spark-none {
  color: var(--muted);
}

.inline-error {
  display: grid;
  justify-items: center;
  gap: 8px;
  color: var(--red);
}

.inline-retry {
  padding: 3px 10px;
  border: 1px solid color-mix(in srgb, var(--red) 24%, var(--line));
  border-radius: 8px;
  background: var(--card);
  color: var(--red);
  font-size: 12px;
}

.inline-link {
  color: var(--blue);
  font-size: 12px;
  font-weight: 600;
}

@media (max-width: 760px) {
  .device-select {
    width: 100%;
    max-width: none;
  }
}
</style>
