<template>
  <BentoCard
    data-testid="card-devices"
    title="设备"
    icon="device"
    :span="8"
    :loading="loading"
    :error="error"
    :empty="!loading && !error && rows.length === 0"
    flush
    @retry="$emit('retry')"
  >
    <template #actions>
      <span v-if="ready" class="count-chip" data-testid="devices-count-chip">
        {{ formatCount(deviceCount) }} 台
      </span>
      <span
        v-if="ready && hiddenCount > 0"
        class="more-hint"
        data-testid="devices-more"
      >
        还有 {{ formatCount(hiddenCount) }} 台设备
      </span>
      <RouterLink class="inline-link" to="/devices">全部设备</RouterLink>
    </template>
    <template #empty>
      <div class="table-empty">
        <p>暂无设备</p>
        <RouterLink class="inline-link" to="/devices">前往设备页注册</RouterLink>
      </div>
    </template>
    <div class="table-scroll">
      <table class="device-table">
        <caption class="sr-only">设备列表</caption>
        <thead>
          <tr>
            <th scope="col" class="col-code">编码</th>
            <th scope="col">名称</th>
            <th scope="col" class="col-site">站点</th>
            <th scope="col" class="col-life">生命周期</th>
            <th scope="col" class="col-status">连接状态</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="row in visibleRows"
            :key="row.device.id"
            data-testid="device-row"
            @click="onRowClick($event, row.device.id)"
          >
            <td class="mono device-code col-code" :title="row.device.code">
              <span class="code-text">{{ row.device.code }}</span>
            </td>
            <td>
              <RouterLink
                class="device-name"
                :to="`/devices/${row.device.id}`"
              >
                {{ row.device.name }}
              </RouterLink>
            </td>
            <td class="muted col-site">{{ row.siteLabel }}</td>
            <td class="col-life">
              <StatusPill :label="row.lifecycle.label" :tone="row.lifecycle.tone" />
            </td>
            <td class="col-status">
              <StatusPill
                :label="row.connectivity.label"
                :tone="row.connectivity.tone"
              />
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </BentoCard>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { useRouter } from "vue-router";
import BentoCard from "../../components/bento/BentoCard.vue";
import StatusPill from "../../components/bento/StatusPill.vue";
import { formatCount, type DeviceTableRow } from "./useOverviewData";

const props = defineProps<{
  rows: DeviceTableRow[];
  deviceCount: number;
  loading: boolean;
  error: string;
  ready: boolean;
}>();

defineEmits<{ (event: "retry"): void }>();

/** Keep the overview scannable; the full list lives on the devices page. */
const VISIBLE_ROW_LIMIT = 8;
const visibleRows = computed(() => props.rows.slice(0, VISIBLE_ROW_LIMIT));
const hiddenCount = computed(() =>
  Math.max(0, props.rows.length - VISIBLE_ROW_LIMIT),
);

const router = useRouter();

function openDevice(deviceId: number): void {
  void router.push(`/devices/${deviceId}`);
}

/** The whole row is a mouse shortcut; the name link handles keyboard users. */
function onRowClick(event: MouseEvent, deviceId: number): void {
  if ((event.target as HTMLElement | null)?.closest("a")) return;
  openDevice(deviceId);
}
</script>

<style scoped>
.count-chip {
  padding: 2px 8px;
  border-radius: 999px;
  background: #f1f5f9;
  /* darker than --muted to clear 4.5:1 on the chip tint at 10px */
  color: #475569;
  font-family: var(--font-mono);
  font-size: 12px;
  white-space: nowrap;
}

.inline-link {
  color: var(--blue);
  font-size: 12px;
  font-weight: 600;
}

.more-hint {
  color: var(--muted);
  font-size: 12px;
  white-space: nowrap;
}

.inline-link:hover {
  text-decoration: underline;
}

.table-scroll {
  overflow-x: auto;
}

.device-table {
  width: 100%;
  min-width: 540px;
  border-collapse: collapse;
}

.device-table th {
  padding: 10px 17px;
  border-bottom: 1px solid var(--line);
  background: #fafcfe;
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
  text-align: left;
  white-space: nowrap;
}

.device-table td {
  padding: 10px 17px;
  border-bottom: 1px solid var(--line);
  font-size: 12px;
  white-space: nowrap;
}

.device-table tbody tr {
  cursor: pointer;
}

.device-table tbody tr:hover {
  background: #fbfdff;
}

.device-table tbody tr:last-child td {
  border-bottom: 0;
}

.device-code .code-text {
  display: block;
  max-width: 210px;
  overflow: hidden;
  text-overflow: ellipsis;
}

@media (max-width: 1400px) {
  .device-table .col-site {
    display: none;
  }

  .device-code .code-text {
    max-width: 180px;
  }

  .device-table th,
  .device-table td {
    padding-left: 12px;
    padding-right: 12px;
  }
}

.device-name {
  color: var(--ink);
  font-weight: 600;
}

.device-name:hover {
  color: var(--blue);
  text-decoration: underline;
}

.table-empty {
  display: grid;
  justify-items: center;
  gap: 6px;
  padding: 28px 16px;
  color: var(--muted);
  font-size: 12px;
}

.table-empty p {
  margin: 0;
}

.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  white-space: nowrap;
  border: 0;
  clip: rect(0 0 0 0);
  clip-path: inset(50%);
}
</style>
