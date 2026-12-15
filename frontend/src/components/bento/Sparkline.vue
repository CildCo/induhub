<template>
  <p v-if="numeric.length === 0" class="spark-empty">暂无数据</p>
  <svg
    v-else
    class="sparkline"
    viewBox="0 0 600 150"
    preserveAspectRatio="none"
    role="img"
    :aria-label="ariaLabel"
  >
    <title>{{ ariaLabel }}</title>
    <line class="spark-grid" x1="0" y1="42" x2="600" y2="42" />
    <line class="spark-grid" x1="0" y1="92" x2="600" y2="92" />
    <line class="spark-baseline" x1="0" y1="142" x2="600" y2="142" />
    <polygon v-if="numeric.length > 1" class="spark-area" :points="areaPoints" />
    <polyline
      v-if="numeric.length > 1"
      class="spark-line"
      :points="linePoints"
    />
    <circle v-else class="spark-dot" :cx="596" :cy="pointY(0)" r="3.5" />
  </svg>
</template>

<script setup lang="ts">
import { computed } from "vue";

interface SparkPoint {
  time: string;
  value: number;
}

const props = withDefaults(
  defineProps<{
    points: SparkPoint[];
    label?: string;
  }>(),
  { label: "遥测趋势" },
);

const width = 600;
const top = 12;
const bottom = 142;

const numeric = computed(() =>
  props.points.filter(
    (point) => typeof point.value === "number" && Number.isFinite(point.value),
  ),
);

const rawBounds = computed(() => {
  const values = numeric.value.map((point) => point.value);
  return { min: Math.min(...values), max: Math.max(...values) };
});

const bounds = computed(() => {
  const { min, max } = rawBounds.value;
  return { min, max: max === min ? min + 1 : max };
});

function pointY(index: number): number {
  const { min, max } = bounds.value;
  const value = numeric.value[index]?.value ?? min;
  const ratio = (value - min) / (max - min);
  return bottom - ratio * (bottom - top);
}

function pointX(index: number): number {
  if (numeric.value.length <= 1) return width - 4;
  return (index / (numeric.value.length - 1)) * width;
}

const linePoints = computed(() =>
  numeric.value
    .map((_, index) => `${pointX(index).toFixed(1)},${pointY(index).toFixed(1)}`)
    .join(" "),
);

const areaPoints = computed(() => {
  if (numeric.value.length === 0) return "";
  return `0,150 ${linePoints.value} 600,150`;
});

const ariaLabel = computed(() => {
  if (numeric.value.length === 0) return `${props.label}：暂无数据`;
  const { min, max } = rawBounds.value;
  if (min === max) {
    return `${props.label}：共 ${numeric.value.length} 个点，稳定在 ${format(min)}`;
  }
  return `${props.label}：共 ${numeric.value.length} 个点，范围 ${format(min)} 至 ${format(max)}`;
});

function format(value: number): string {
  return value.toLocaleString("zh-CN", { maximumFractionDigits: 2 });
}
</script>

<style scoped>
.sparkline {
  display: block;
  width: 100%;
  height: 150px;
}

.spark-grid {
  stroke: var(--line);
  stroke-width: 1;
}

.spark-baseline {
  stroke: var(--line);
  stroke-width: 1;
}

.spark-area {
  fill: var(--blue);
  fill-opacity: 0.08;
  stroke: none;
}

.spark-line {
  fill: none;
  stroke: var(--blue);
  stroke-width: 2.2;
  stroke-linecap: round;
  stroke-linejoin: round;
  vector-effect: non-scaling-stroke;
}

.spark-dot {
  fill: var(--blue);
}

.spark-empty {
  margin: 0;
  padding: 34px 0;
  color: var(--muted);
  font-size: 12px;
  text-align: center;
}

@media (max-width: 760px) {
  .sparkline {
    height: 120px;
  }
}
</style>
