<template>
  <BentoCard
    data-testid="card-sites"
    title="站点分布"
    icon="group"
    :span="6"
    :loading="loading"
    :error="error"
    :empty="!loading && !error && rows.length === 0"
    empty-text="暂无站点数据"
    @retry="$emit('retry')"
  >
    <template #actions>
      <span v-if="ready" class="count-chip" data-testid="sites-count-chip">
        {{ formatCount(siteCount) }} 站点
      </span>
    </template>
    <div class="site-bars" data-testid="site-bars">
      <div v-for="row in rows" :key="row.key" class="bar-row">
        <span
          class="bar-label"
          :title="row.code ? `${row.label} (${row.code})` : row.label"
        >
          {{ row.label }}
        </span>
        <span class="bar-track">
          <span class="bar-fill" :style="{ width: `${row.width}%` }" />
        </span>
        <span class="bar-count mono">{{ formatCount(row.count) }}</span>
      </div>
    </div>
    <p v-if="hiddenCount > 0" class="site-more" data-testid="sites-more">
      其余 {{ hiddenCount }} 个站点
    </p>
  </BentoCard>
</template>

<script setup lang="ts">
import BentoCard from "../../components/bento/BentoCard.vue";
import { formatCount, type SiteRow } from "./useOverviewData";

defineProps<{
  rows: SiteRow[];
  hiddenCount: number;
  siteCount: number;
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

.site-bars {
  display: grid;
  gap: 11px;
}

.bar-row {
  display: grid;
  grid-template-columns: minmax(72px, 140px) minmax(0, 1fr) 40px;
  align-items: center;
  gap: 10px;
  font-size: 12px;
}

.bar-label {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.bar-track {
  height: 7px;
  overflow: hidden;
  border-radius: 999px;
  background: #eef2f7;
}

.bar-fill {
  display: block;
  height: 100%;
  border-radius: 999px;
  background: var(--blue);
}

.bar-count {
  color: var(--muted);
  font-size: 12px;
  text-align: right;
}

.site-more {
  margin: 10px 0 0;
  color: var(--muted);
  font-size: 12px;
}

@media (max-width: 760px) {
  .bar-row {
    grid-template-columns: minmax(64px, 100px) minmax(0, 1fr) 34px;
  }
}
</style>
