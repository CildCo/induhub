<template>
  <div class="table-wrap">
    <table class="data-table">
      <thead>
        <tr>
          <th scope="col">设备</th>
          <th scope="col">点位</th>
          <th scope="col" class="num-col">数值</th>
          <th scope="col">更新时间</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="`${row.device_id}-${row.point_code}`">
          <td class="mono">#{{ row.device_id }}</td>
          <td class="point-cell" :title="row.point_name || row.point_code">
            <span class="point-code">{{ row.point_code }}</span>
            <span v-if="row.point_name && row.point_name !== row.point_code" class="point-name">
              {{ row.point_name }}
            </span>
          </td>
          <td class="num-col mono">
            {{ formatReading(row.value, 2) }}
            <span v-if="row.unit" class="unit">{{ row.unit }}</span>
          </td>
          <td class="mono time-col">{{ clockTime(row.received_ts) }}</td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

<script setup lang="ts">
import type { WidgetTableRow } from "../../../composables/useWidgetData";
import { clockTime, formatReading } from "./util";

defineProps<{ rows: WidgetTableRow[] }>();
</script>

<style scoped>
.table-wrap {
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

.mono {
  font-family: var(--font-mono);
  font-variant-numeric: var(--numeric-variant);
}

.num-col {
  text-align: right;
}

.unit {
  margin-left: 3px;
  color: var(--muted);
  font-size: 12px;
}

.point-cell {
  max-width: 200px;
  overflow: hidden;
  text-overflow: ellipsis;
}

.point-code {
  font-family: var(--font-mono);
}

.point-name {
  margin-left: 6px;
  color: var(--muted);
  font-size: 12px;
}

.time-col {
  color: var(--muted);
  font-size: 12px;
}
</style>
