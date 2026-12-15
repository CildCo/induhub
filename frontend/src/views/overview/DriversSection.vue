<template>
  <BentoCard
    data-testid="card-drivers"
    title="驱动健康"
    icon="driver"
    :span="4"
    :loading="loading"
    :error="error"
    :empty="!loading && !error && instanceCount === 0"
    empty-text="尚未注册驱动实例"
    @retry="$emit('retry')"
  >
    <template #actions>
      <span
        v-if="summary.error > 0"
        class="count-chip critical"
        data-testid="drivers-error-chip"
      >
        异常 {{ formatCount(summary.error) }}
      </span>
      <span v-if="summary.running > 0" class="count-chip">
        运行 {{ formatCount(summary.running) }}
      </span>
      <span v-if="summary.stopped > 0" class="count-chip muted">
        停止 {{ formatCount(summary.stopped) }}
      </span>
      <RouterLink class="inline-link" to="/connections">查看全部</RouterLink>
    </template>
    <ul class="driver-list" data-testid="driver-list">
      <li v-for="row in rows" :key="row.instance.id" class="driver-row">
        <div class="driver-head">
          <strong :title="row.instance.name">{{ row.instance.name }}</strong>
          <StatusPill :label="row.state.label" :tone="row.state.tone" />
        </div>
        <p
          v-if="row.category === 'error' && row.health?.last_error"
          class="driver-error"
        >
          {{ row.health.last_error }}
        </p>
        <p v-if="row.interval" class="driver-meta">轮询间隔 {{ row.interval }}</p>
      </li>
    </ul>
    <p v-if="hiddenCount > 0" class="driver-more" data-testid="drivers-more">
      还有 {{ formatCount(hiddenCount) }} 个实例未显示
    </p>
  </BentoCard>
</template>

<script setup lang="ts">
import BentoCard from "../../components/bento/BentoCard.vue";
import StatusPill from "../../components/bento/StatusPill.vue";
import {
  formatCount,
  type DriverCategory,
  type DriverRow,
} from "./useOverviewData";

defineProps<{
  rows: DriverRow[];
  summary: Record<DriverCategory, number>;
  instanceCount: number;
  hiddenCount: number;
  loading: boolean;
  error: string;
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

.count-chip.muted {
  color: var(--muted);
}

.inline-link {
  color: var(--blue);
  font-size: 12px;
  font-weight: 600;
}

.driver-list {
  display: grid;
  gap: 0;
  margin: 0;
  padding: 0;
  list-style: none;
}

.driver-row {
  display: grid;
  gap: 4px;
  padding: 9px 0;
  border-top: 1px solid var(--line);
}

.driver-row:first-child {
  border-top: 0;
  padding-top: 0;
}

.driver-head {
  display: flex;
  align-items: center;
  gap: 8px;
}

.driver-head strong {
  min-width: 0;
  overflow: hidden;
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.driver-error {
  margin: 0;
  color: var(--red);
  font-size: 12px;
  overflow-wrap: anywhere;
}

.driver-meta {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
}

.driver-more {
  margin: 10px 0 0;
  color: var(--muted);
  font-size: 12px;
}
</style>
