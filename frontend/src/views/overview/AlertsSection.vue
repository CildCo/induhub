<template>
  <BentoCard
    data-testid="card-alerts"
    title="活动告警"
    icon="alert"
    :span="4"
    :loading="loading"
    :error="error"
    :empty="!loading && !error && rows.length === 0"
    empty-text="暂无活动告警"
    @retry="$emit('retry')"
  >
    <template #actions>
      <span
        v-if="ready && criticalTotal > 0"
        class="count-chip critical"
        data-testid="alerts-critical-chip"
      >
        严重 {{ formatCount(criticalTotal) }}
      </span>
      <span v-if="ready" class="count-chip" data-testid="alerts-count-chip">
        {{ formatCount(total) }} 条
      </span>
      <RouterLink class="inline-link" to="/alarms">查看告警</RouterLink>
    </template>
    <ul class="alarm-list" data-testid="alert-list">
      <li v-for="row in rows" :key="row.alarm.id" class="alarm-row">
        <StatusPill :label="row.severity.label" :tone="row.severity.tone" />
        <div class="alarm-main">
          <strong :title="row.alarm.message">{{ row.alarm.message }}</strong>
          <span class="alarm-meta">
            {{ row.deviceLabel }}
            <template v-if="row.deviceCode">
              · <span class="mono">{{ row.deviceCode }}</span>
            </template>
            · {{ row.relative }}
          </span>
        </div>
      </li>
    </ul>
  </BentoCard>
</template>

<script setup lang="ts">
import BentoCard from "../../components/bento/BentoCard.vue";
import StatusPill from "../../components/bento/StatusPill.vue";
import { formatCount, type AlarmRow } from "./useOverviewData";

defineProps<{
  rows: AlarmRow[];
  total: number;
  criticalTotal: number;
  loading: boolean;
  error: string;
  ready: boolean;
}>();

defineEmits<{ (event: "retry"): void }>();
</script>

<style scoped>
.count-chip {
  padding: 2px 8px;
  border-radius: 999px;
  background: #f1f5f9;
  color: #475569;
  font-family: var(--font-mono);
  font-size: 12px;
  white-space: nowrap;
}

.count-chip.critical {
  background: color-mix(in srgb, var(--red) 10%, #ffffff);
  color: var(--red);
}

.inline-link {
  color: var(--blue);
  font-size: 12px;
  font-weight: 600;
}

.alarm-list {
  display: grid;
  gap: 10px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.alarm-row {
  display: flex;
  align-items: flex-start;
  gap: 8px;
}

.alarm-main {
  display: grid;
  min-width: 0;
  gap: 2px;
}

.alarm-main strong {
  overflow: hidden;
  font-size: 12px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.alarm-meta {
  overflow: hidden;
  color: var(--muted);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.alarm-meta .mono {
  font-size: 12px;
}
</style>
