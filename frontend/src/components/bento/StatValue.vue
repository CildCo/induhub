<template>
  <span class="stat-value-row">
    <span class="stat-value tabular">{{ display }}</span>
    <span v-if="unit" class="stat-unit">{{ unit }}</span>
    <span v-if="delta" class="stat-delta">{{ delta }}</span>
  </span>
</template>

<script setup lang="ts">
import { computed } from "vue";

const props = withDefaults(
  defineProps<{
    value: number | string | null | undefined;
    unit?: string | null;
    delta?: string;
  }>(),
  { unit: null, delta: "" },
);

const display = computed(() => {
  const value = props.value;
  if (value === null || value === undefined || value === "") return "--";
  if (typeof value === "string") return value;
  if (!Number.isFinite(value)) return "--";
  return value.toLocaleString("zh-CN", {
    maximumFractionDigits: 2,
    useGrouping: true,
  });
});
</script>

<style scoped>
.stat-value-row {
  display: inline-flex;
  align-items: baseline;
  gap: 9px;
  min-width: 0;
}

.stat-value {
  color: var(--ink);
  font-size: 40px;
  font-weight: 700;
  letter-spacing: -0.04em;
  line-height: 1.05;
  overflow-wrap: anywhere;
}

.stat-unit {
  color: var(--muted);
  font-size: 13px;
}

.stat-delta {
  margin-left: auto;
  color: var(--green);
  font-family: var(--font-mono);
  font-size: 12px;
}

@media (max-width: 760px) {
  .stat-value {
    font-size: 32px;
  }
}
</style>
