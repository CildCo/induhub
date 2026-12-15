<template>
  <BentoCard
    data-testid="card-online"
    title="在线率"
    icon="gateway"
    :span="3"
    :loading="loading"
    :error="error"
    @retry="$emit('retry')"
  >
    <div class="ring-layout">
      <div class="ring-wrap">
        <RingChart :value="online" :total="total" />
      </div>
      <div class="ring-foot">
        <span>
          在线 <b class="tabular">{{ formatCount(online) }}</b> · 离线
          <b class="tabular">{{ formatCount(offline) }}</b>
        </span>
        <span class="muted">
          累计读数 <b class="tabular">{{ formatCount(readingsTotal) }}</b>
        </span>
      </div>
    </div>
  </BentoCard>
</template>

<script setup lang="ts">
import BentoCard from "../../components/bento/BentoCard.vue";
import RingChart from "../../components/bento/RingChart.vue";
import { formatCount } from "./useOverviewData";

defineProps<{
  online: number;
  offline: number;
  total: number;
  readingsTotal: number;
  loading: boolean;
  error: string;
}>();

defineEmits<{ (event: "retry"): void }>();
</script>

<style scoped>
.ring-layout {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.ring-wrap {
  display: grid;
  place-items: center;
}

.ring-foot {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 6px;
  padding-top: 10px;
  border-top: 1px solid var(--line);
  color: var(--muted);
  font-size: 12px;
}

.ring-foot b {
  color: var(--ink);
  font-weight: 600;
}
</style>
