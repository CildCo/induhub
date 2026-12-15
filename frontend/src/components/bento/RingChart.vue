<template>
  <svg
    class="ring-chart"
    viewBox="0 0 120 120"
    role="img"
    :aria-label="ariaLabel"
  >
    <title>{{ ariaLabel }}</title>
    <circle class="ring-track" cx="60" cy="60" r="48" />
    <circle
      v-if="total > 0"
      class="ring-value"
      cx="60"
      cy="60"
      r="48"
      :stroke-dasharray="circumference"
      :stroke-dashoffset="dashOffset"
      transform="rotate(-90 60 60)"
    />
    <text class="ring-text" x="60" y="64" text-anchor="middle">
      {{ percentText }}
    </text>
  </svg>
</template>

<script setup lang="ts">
import { computed } from "vue";

const props = withDefaults(
  defineProps<{
    value: number;
    total: number;
    label?: string;
  }>(),
  { label: "在线率" },
);

const radius = 48;
const circumference = 2 * Math.PI * radius;

const percent = computed(() => {
  if (props.total <= 0) return 0;
  return Math.min(100, Math.max(0, (props.value / props.total) * 100));
});

const dashOffset = computed(
  () => circumference * (1 - percent.value / 100),
);

const percentText = computed(() =>
  props.total > 0 ? `${percent.value.toFixed(1)}%` : "—",
);

const ariaLabel = computed(() => {
  if (props.total <= 0) return `${props.label}：暂无设备数据`;
  return `${props.label}：${props.value} / ${props.total}（${percent.value.toFixed(1)}%）`;
});
</script>

<style scoped>
.ring-chart {
  display: block;
  width: 120px;
  height: 120px;
}

.ring-track {
  fill: none;
  stroke: #eef2f7;
  stroke-width: 9;
}

.ring-value {
  fill: none;
  stroke: var(--green);
  stroke-width: 9;
  stroke-linecap: round;
  transition: stroke-dashoffset 0.4s cubic-bezier(0.2, 0.8, 0.2, 1);
}

.ring-text {
  fill: var(--ink);
  font-family: var(--font-sans);
  font-size: 26px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  letter-spacing: -0.03em;
}

@media (prefers-reduced-motion: reduce) {
  .ring-value {
    transition: none;
  }
}
</style>
