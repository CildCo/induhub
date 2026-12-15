<template>
  <ul class="alarm-list" data-testid="alarm-list">
    <li
      v-for="alarm in alarms"
      :key="alarm.id"
      class="alarm-row"
      :class="`severity-${severityClass(alarm.severity)}`"
    >
      <span class="alarm-severity">{{ severityLabel(alarm.severity) }}</span>
      <span class="alarm-message" :title="alarm.message">{{ alarm.message }}</span>
      <span class="alarm-device">#{{ alarm.device_id }}</span>
      <span class="alarm-time">{{ clockTime(alarm.last_triggered_at) }}</span>
    </li>
  </ul>
</template>

<script setup lang="ts">
import type { WidgetAlarm } from "../../../composables/useWidgetData";
import { clockTime } from "./util";

defineProps<{ alarms: WidgetAlarm[] }>();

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
.alarm-list {
  display: flex;
  min-width: 0;
  min-height: 0;
  flex: 1;
  flex-direction: column;
  gap: 5px;
  margin: 0;
  padding: 0;
  overflow: auto;
  list-style: none;
}

.alarm-row {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto auto;
  align-items: center;
  gap: 8px;
  padding: 5px 8px;
  border: 1px solid var(--line);
  border-left-width: 3px;
  border-radius: 7px;
  background: var(--card);
  font-size: 12px;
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
  padding: 1px 7px;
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
  color: var(--ink);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.alarm-device {
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 12px;
  white-space: nowrap;
}

.alarm-time {
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 12px;
  white-space: nowrap;
}

@media (max-width: 520px) {
  .alarm-row {
    grid-template-columns: auto minmax(0, 1fr);
  }

  .alarm-device,
  .alarm-time {
    grid-column: 2;
  }
}
</style>
