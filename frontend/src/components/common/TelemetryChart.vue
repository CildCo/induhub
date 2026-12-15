<template>
  <figure class="telemetry-chart">
    <p v-if="numeric.length === 0" class="chart-empty">暂无遥测数据</p>
    <template v-else>
      <svg
        class="chart"
        :viewBox="`0 0 ${width} ${chartHeight}`"
        role="img"
        :aria-label="summary"
      >
        <title>{{ summary }}</title>
        <g class="grid" aria-hidden="true">
          <line
            v-for="line in gridLines"
            :key="line"
            :x1="plotLeft"
            :x2="plotRight"
            :y1="line"
            :y2="line"
          />
        </g>
        <line
          class="baseline"
          :x1="plotLeft"
          :x2="plotRight"
          :y1="plotBottom"
          :y2="plotBottom"
          aria-hidden="true"
        />
        <polygon
          v-if="numeric.length > 1"
          class="chart-area"
          :points="areaPoints"
          aria-hidden="true"
        />
        <polyline
          v-if="numeric.length > 1"
          class="chart-line"
          :points="linePoints"
          aria-hidden="true"
        />
        <template v-else>
          <circle class="chart-dot" :cx="single.x" :cy="single.y" r="4" />
          <text
            class="chart-note"
            :x="single.x"
            :y="Math.max(plotTop + 10, single.y - 12)"
            text-anchor="middle"
          >
            单点
          </text>
        </template>
        <g class="axis-labels" aria-hidden="true">
          <text :x="plotLeft - 8" :y="plotTop + 4" text-anchor="end">
            {{ formatValue(stats.max) }}{{ unitSuffix }}
          </text>
          <text :x="plotLeft - 8" :y="plotBottom + 4" text-anchor="end">
            {{ formatValue(stats.min) }}{{ unitSuffix }}
          </text>
          <text :x="plotLeft" :y="chartHeight - 8" text-anchor="start">
            {{ firstTimeLabel }}
          </text>
          <text :x="plotRight" :y="chartHeight - 8" text-anchor="end">
            {{ lastTimeLabel }}
          </text>
        </g>
      </svg>
      <figcaption class="chart-summary">{{ summary }}</figcaption>
    </template>
  </figure>
</template>

<script setup lang="ts">
import { computed } from "vue";

interface TelemetryPoint {
  time: string;
  value: number | string | null;
}

interface PlotPoint {
  time: number;
  value: number;
}

const props = withDefaults(
  defineProps<{
    points: TelemetryPoint[];
    unit?: string;
    height?: number;
  }>(),
  { unit: "", height: 240 },
);

const width = 640;
const chartHeight = computed(() => Math.max(140, props.height));
const plotLeft = 64;
const plotRight = width - 20;
const plotTop = 16;
const plotBottom = computed(() => chartHeight.value - 30);

const numeric = computed<PlotPoint[]>(() => {
  const parsed: PlotPoint[] = [];
  for (const point of props.points) {
    const time = parseTime(point.time);
    const raw = point.value;
    const value =
      typeof raw === "number"
        ? raw
        : typeof raw === "string" && raw.trim() !== ""
          ? Number(raw)
          : Number.NaN;
    if (time !== null && Number.isFinite(value)) {
      parsed.push({ time, value });
    }
  }
  return parsed.sort((left, right) => left.time - right.time);
});

const stats = computed(() => {
  const values = numeric.value.map((point) => point.value);
  const min = Math.min(...values);
  const max = Math.max(...values);
  if (min === max) {
    const pad = Math.abs(min) * 0.05 || 1;
    return { min, max, low: min - pad, high: max + pad };
  }
  return { min, max, low: min, high: max };
});

const unitSuffix = computed(() => (props.unit ? ` ${props.unit}` : ""));

const timeSpan = computed(() => {
  const points = numeric.value;
  return points.length > 1 ? points[points.length - 1].time - points[0].time : 0;
});

const gridLines = computed(() => {
  const top = plotTop;
  const bottom = plotBottom.value;
  return [0.25, 0.5, 0.75].map((ratio) => top + ratio * (bottom - top));
});

function yOf(value: number): number {
  const { low, high } = stats.value;
  const ratio = (value - low) / (high - low);
  return plotBottom.value - ratio * (plotBottom.value - plotTop);
}

function xOf(index: number): number {
  const points = numeric.value;
  if (points.length <= 1) return plotRight - 4;
  const span = timeSpan.value;
  if (span <= 0) {
    return plotLeft + (index / (points.length - 1)) * (plotRight - plotLeft);
  }
  return (
    plotLeft +
    ((points[index].time - points[0].time) / span) * (plotRight - plotLeft)
  );
}

const linePoints = computed(() =>
  numeric.value
    .map((point, index) => `${xOf(index).toFixed(1)},${yOf(point.value).toFixed(1)}`)
    .join(" "),
);

const areaPoints = computed(() => {
  if (numeric.value.length === 0) return "";
  return `${plotLeft},${plotBottom.value} ${linePoints.value} ${plotRight},${plotBottom.value}`;
});

const single = computed(() => ({
  x: xOf(0),
  y: numeric.value.length > 0 ? yOf(numeric.value[0].value) : plotTop,
}));

const firstTimeLabel = computed(() => formatTime(numeric.value[0]?.time ?? 0));

const lastTimeLabel = computed(() =>
  formatTime(numeric.value[numeric.value.length - 1]?.time ?? 0),
);

const summary = computed(() => {
  const points = numeric.value;
  if (points.length === 0) return "暂无遥测数据";
  const unit = unitSuffix.value;
  if (points.length === 1) {
    return `单点数据：${formatValue(points[0].value)}${unit}`;
  }
  const { min, max } = stats.value;
  if (min === max) {
    return `共 ${points.length} 个数据点，稳定在 ${formatValue(min)}${unit}`;
  }
  return `共 ${points.length} 个数据点，最低 ${formatValue(min)}${unit}，最高 ${formatValue(max)}${unit}，波动范围 ${formatValue(max - min)}${unit}`;
});

// Backend timestamps are UTC; accept the same zone-less form the rest of the
// Bento views already normalize.
function parseTime(raw: string): number | null {
  if (!raw) return null;
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/.test(raw);
  const ms = new Date(hasZone ? raw : `${raw}Z`).getTime();
  return Number.isNaN(ms) ? null : ms;
}

function formatTime(ms: number): string {
  const date = new Date(ms);
  if (timeSpan.value >= 24 * 60 * 60 * 1000) {
    return date.toLocaleString("zh-CN", {
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    });
  }
  return date.toLocaleTimeString("zh-CN", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  });
}

function formatValue(value: number): string {
  return value.toLocaleString("zh-CN", { maximumFractionDigits: 2 });
}
</script>

<style scoped>
.telemetry-chart {
  margin: 0;
  min-width: 0;
}

.chart {
  display: block;
  width: 100%;
  height: auto;
}

.grid line {
  stroke: var(--line);
  stroke-width: 1;
  stroke-dasharray: 3 4;
  vector-effect: non-scaling-stroke;
}

.baseline {
  stroke: var(--line);
  stroke-width: 1;
  vector-effect: non-scaling-stroke;
}

.chart-area {
  fill: var(--blue);
  fill-opacity: 0.08;
  stroke: none;
}

.chart-line {
  fill: none;
  stroke: var(--blue);
  stroke-width: 2.2;
  stroke-linecap: round;
  stroke-linejoin: round;
  vector-effect: non-scaling-stroke;
}

.chart-dot {
  fill: var(--blue);
}

.chart-note {
  fill: var(--muted);
  font-family: var(--font-mono);
  font-size: 12px;
}

.axis-labels text {
  fill: var(--muted);
  font-family: var(--font-mono);
  font-size: 12px;
}

.chart-summary {
  margin-top: var(--space-2);
  color: var(--muted);
  font-size: 12px;
  line-height: 1.5;
}

.chart-empty {
  margin: 0;
  padding: var(--space-7) 0;
  color: var(--muted);
  font-size: 12px;
  text-align: center;
}
</style>
