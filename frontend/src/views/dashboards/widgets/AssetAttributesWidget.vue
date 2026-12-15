<template>
  <div class="asset-table-wrap">
    <table class="data-table">
      <thead>
        <tr>
          <th scope="col">属性</th>
          <th scope="col" class="num-col">数值</th>
          <th scope="col">来源</th>
          <th scope="col">更新时间</th>
        </tr>
      </thead>
      <tbody>
        <tr
          v-for="item in attributes"
          :key="item.definition_id"
          :data-testid="`asset-widget-row-${item.code}`"
        >
          <td class="attr-cell">
            <span class="attr-name">{{ item.name }}</span>
            <span class="attr-code mono">{{ item.code }}</span>
          </td>
          <td class="num-col mono">
            {{ displayValue(item) }}
            <span v-if="item.unit" class="unit">{{ item.unit }}</span>
          </td>
          <td class="source-col">
            {{
              item.source === "telemetry"
                ? [item.device_code, item.point_code].filter(Boolean).join(" · ")
                : "静态"
            }}
          </td>
          <td class="mono time-col">{{ clockTime(item.received_ts) }}</td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

<script setup lang="ts">
import type { AssetAttribute } from "../../../api/d3";
import { clockTime, formatReading } from "./util";

defineProps<{ attributes: AssetAttribute[] }>();

function displayValue(item: AssetAttribute): string {
  if (item.source === "static") {
    return item.value_text === null || item.value_text === ""
      ? "—"
      : item.value_text;
  }
  return formatReading(item.latest_value, 2);
}
</script>

<style scoped>
.asset-table-wrap {
  min-width: 0;
  min-height: 0;
  flex: 1;
  overflow: auto;
  border: 1px solid var(--line);
  border-radius: 8px;
}

.data-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
  font-variant-numeric: var(--numeric-variant);
}

thead th {
  position: sticky;
  top: 0;
  z-index: 1;
  padding: 6px 9px;
  border-bottom: 1px solid var(--line);
  background: color-mix(in srgb, var(--bg) 62%, var(--card));
  color: var(--muted);
  font-size: 12px;
  font-weight: 650;
  letter-spacing: 0.03em;
  text-align: left;
  white-space: nowrap;
}

tbody td {
  padding: 5px 9px;
  border-bottom: 1px solid color-mix(in srgb, var(--line) 58%, transparent);
  color: var(--ink);
  white-space: nowrap;
}

tbody tr:last-child td {
  border-bottom: none;
}

tbody tr:hover td {
  background: color-mix(in srgb, var(--blue) 3.5%, var(--card));
}

.attr-cell {
  max-width: 200px;
  overflow: hidden;
  text-overflow: ellipsis;
}

.attr-name {
  color: var(--ink);
}

.attr-code {
  margin-left: 6px;
  color: var(--faint);
  font-size: 12px;
}

.num-col {
  text-align: right;
}

.unit {
  margin-left: 3px;
  color: var(--muted);
  font-size: 12px;
}

.source-col {
  max-width: 180px;
  overflow: hidden;
  color: var(--muted);
  font-size: 12px;
  text-overflow: ellipsis;
}

.time-col {
  color: var(--muted);
  font-size: 12px;
}

.mono {
  font-family: var(--font-mono);
  font-variant-numeric: var(--numeric-variant);
}
</style>
