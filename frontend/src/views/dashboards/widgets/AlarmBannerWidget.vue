<template>
  <div class="alarm-banner" data-testid="alarm-banner">
    <p v-if="visible.length === 0" class="alarm-empty" data-testid="alarm-banner-empty">
      无活动告警
    </p>
    <div v-else class="alarm-scroll">
      <button
        v-for="alarm in visible"
        :key="alarm.id"
        type="button"
        class="alarm-row"
        :class="[`severity-${severityClass(alarm.severity)}`, { 'is-static': isPublic }]"
        :tabindex="isPublic ? -1 : 0"
        data-testid="alarm-banner-row"
        @click="openAlarms"
      >
        <span class="alarm-severity">{{ severityLabel(alarm.severity) }}</span>
        <span class="alarm-message" :title="alarm.message">
          {{ alarm.message }}
        </span>
        <span class="alarm-time">{{ clockTime(alarm.last_triggered_at) }}</span>
      </button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { useRouter } from "vue-router";
import type {
  WidgetAlarm,
  WidgetMode,
} from "../../../composables/useWidgetData";
import { clockTime } from "./util";

/**
 * Compact active-alarm strip. Authenticated dashboards can click a row to open
 * the alarm console; public shares render the same rows without navigation.
 */
const props = withDefaults(
  defineProps<{
    config: Record<string, unknown>;
    alarms?: WidgetAlarm[];
    mode?: WidgetMode;
  }>(),
  { alarms: () => [], mode: "auth" },
);

const router = useRouter();

const isPublic = computed(() => props.mode === "public");

const limit = computed(() => {
  const value = Number(props.config.limit);
  if (!Number.isFinite(value) || value <= 0) return 5;
  return Math.min(50, Math.max(1, Math.round(value)));
});

const visible = computed(() => props.alarms.slice(0, limit.value));

function openAlarms(): void {
  if (isPublic.value) return;
  void router.push("/alarms");
}

function severityClass(severity: string): string {
  if (severity === "critical") return "critical";
  if (severity === "warning") return "warning";
  return "info";
}

function severityLabel(severity: string): string {
  if (severity === "critical") return "严重";
  if (severity === "warning") return "警告";
  return "提示";
}
</script>

<style scoped>
.alarm-banner {
  display: flex;
  min-width: 0;
  min-height: 0;
  flex: 1;
  flex-direction: column;
}

.alarm-empty {
  display: flex;
  flex: 1;
  align-items: center;
  justify-content: center;
  margin: 0;
  color: var(--muted);
  font-size: 12px;
}

.alarm-scroll {
  display: flex;
  min-height: 0;
  flex: 1;
  flex-direction: column;
  gap: 4px;
  overflow-y: auto;
}

.alarm-row {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: 8px;
  padding: 3px 8px;
  border: 1px solid var(--line);
  border-left-width: 3px;
  border-radius: 7px;
  background: var(--card);
  color: var(--ink);
  font-size: 12px;
  text-align: left;
}

.alarm-row:not(.is-static):hover {
  border-color: color-mix(in srgb, var(--blue) 30%, var(--line));
}

.alarm-row.is-static {
  cursor: default;
}

.alarm-row.severity-critical {
  border-left-color: var(--red);
}

.alarm-row.severity-warning {
  border-left-color: var(--amber);
}

.alarm-row.severity-info {
  border-left-color: var(--sky);
}

.alarm-severity {
  padding: 0 6px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 700;
  white-space: nowrap;
}

.severity-critical .alarm-severity {
  background: color-mix(in srgb, var(--red) 12%, var(--card));
  color: var(--red);
}

.severity-warning .alarm-severity {
  background: color-mix(in srgb, var(--amber) 12%, var(--card));
  color: var(--amber);
}

.severity-info .alarm-severity {
  background: color-mix(in srgb, var(--sky) 11%, var(--card));
  color: var(--sky);
}

.alarm-message {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.alarm-time {
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 12px;
  font-variant-numeric: var(--numeric-variant);
  white-space: nowrap;
}
</style>
