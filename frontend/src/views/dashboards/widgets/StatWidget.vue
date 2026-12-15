<template>
  <div class="stat" :class="{ 'is-stale': stale, 'is-empty': !hasReading }">
    <div class="stat-value-row">
      <span class="stat-value">{{ displayValue }}</span>
      <span v-if="unit" class="stat-unit">{{ unit }}</span>
    </div>

    <div class="stat-meta">
      <span v-if="reading" class="stat-point" :title="reading.point_name">
        {{ reading.point_name || reading.point_code }}
      </span>
      <span v-else class="stat-point">未上报</span>
      <span v-if="stale" class="stat-stale">
        <span class="stale-dot" aria-hidden="true" />
        {{ hasReading ? "数据陈旧" : "无数据" }}
      </span>
      <span v-else class="stat-fresh">实时</span>
    </div>

    <p v-if="reading" class="stat-time">更新于 {{ clockTime(reading.received_ts) }}</p>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import type { LatestReading } from "../../../api/d2";
import {
  asNumber,
  clockTime,
  findReading,
  formatNumber,
  isStale,
  numericValue,
} from "./util";

const props = withDefaults(
  defineProps<{
    config: Record<string, unknown>;
    latest?: LatestReading[];
  }>(),
  { latest: () => [] },
);

const now = ref(Date.now());
let timer: ReturnType<typeof setInterval> | null = null;

const pointCode = computed(() =>
  props.config.point_code == null ? "" : String(props.config.point_code),
);
const unit = computed(() =>
  props.config.unit == null ? "" : String(props.config.unit),
);
const precision = computed(() => {
  const value = Math.round(asNumber(props.config.precision, 1));
  return Math.min(6, Math.max(0, Number.isFinite(value) ? value : 1));
});

const reading = computed(() => findReading(props.latest, pointCode.value));
const hasReading = computed(() => reading.value !== null);

const displayValue = computed(() => {
  const current = reading.value;
  if (!current) return "—";
  const numeric = numericValue(current.value);
  if (numeric !== null) return formatNumber(numeric, precision.value);
  return current.value === null ? "—" : String(current.value);
});

const stale = computed(() => {
  if (!reading.value) return true;
  return isStale(reading.value.received_ts, now.value);
});

onMounted(() => {
  timer = setInterval(() => {
    now.value = Date.now();
  }, 10_000);
});

onBeforeUnmount(() => {
  if (timer !== null) clearInterval(timer);
  timer = null;
});
</script>

<style scoped>
.stat {
  display: flex;
  min-width: 0;
  min-height: 0;
  flex: 1;
  flex-direction: column;
  justify-content: center;
  gap: 4px;
  padding: 2px 2px;
}

.stat-value-row {
  display: flex;
  min-width: 0;
  align-items: baseline;
  gap: 6px;
}

.stat-value {
  overflow: hidden;
  color: var(--ink);
  font-family: var(--font-mono);
  font-size: clamp(24px, 7vw, 40px);
  font-weight: 650;
  font-variant-numeric: var(--numeric-variant);
  letter-spacing: -0.02em;
  line-height: 1.1;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.is-stale .stat-value {
  color: var(--muted);
}

.is-empty .stat-value {
  color: var(--muted);
}

.stat-unit {
  flex: none;
  color: var(--muted);
  font-size: 13px;
  font-weight: 600;
}

.stat-meta {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 8px;
  font-size: 12px;
}

.stat-point {
  overflow: hidden;
  color: var(--muted);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.stat-stale,
.stat-fresh {
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: 4px;
  padding: 1px 7px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
}

.stat-stale {
  background: color-mix(in srgb, var(--amber) 12%, var(--card));
  color: var(--amber);
}

.stat-fresh {
  background: color-mix(in srgb, var(--green) 10%, var(--card));
  color: var(--green);
}

.stale-dot {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: currentColor;
}

.stat-time {
  margin: 0;
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 12px;
}
</style>
