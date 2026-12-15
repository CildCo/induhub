<template>
  <div class="trend">
    <div class="trend-meta">
      <span class="trend-last">
        <span class="trend-point">{{ lastPointCode }}</span>
        <strong class="trend-value">{{ lastValueText }}</strong>
        <span v-if="unit" class="trend-unit">{{ unit }}</span>
      </span>
      <span v-if="lastAt" class="trend-time">{{ lastAt }}</span>
    </div>
    <div
      ref="chartEl"
      class="trend-chart"
      role="img"
      :aria-label="summary"
      data-testid="trend-chart"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import type { LatestReading } from "../../../api/d2";
import {
  parseTime,
  type WidgetSeries,
} from "../../../composables/useWidgetData";
import { echarts, type EChartsCoreOption, type EChartsType } from "./echarts";
import {
  cssToken,
  clockTime,
  numericValue,
  unitSuffix,
} from "./util";

const props = withDefaults(
  defineProps<{
    series: WidgetSeries[];
    latest?: LatestReading[];
    resolution?: string;
  }>(),
  { latest: () => [], resolution: "" },
);

const chartEl = ref<HTMLElement | null>(null);
let chart: EChartsType | null = null;
let observer: ResizeObserver | null = null;

const unit = computed(() => {
  const firstCode = props.series[0]?.point_code;
  const match = props.latest.find(
    (item) => item.point_code === firstCode && item.unit,
  );
  return (match ?? props.latest.find((item) => item.unit))?.unit ?? "";
});

const lastPointCode = computed(() => props.series[0]?.point_code ?? "");

const lastItem = computed(() => {
  const first = props.series[0];
  if (!first) return null;
  for (let index = first.items.length - 1; index >= 0; index -= 1) {
    const item = first.items[index];
    const value = numericValue(item.value);
    if (value !== null) {
      return { value, time: item.time };
    }
  }
  return null;
});

const lastValueText = computed(() => {
  const item = lastItem.value;
  if (!item) return "—";
  return item.value.toLocaleString("zh-CN", { maximumFractionDigits: 2 });
});

const lastAt = computed(() => (lastItem.value ? clockTime(lastItem.value.time) : ""));

const totalPoints = computed(() =>
  props.series.reduce((sum, item) => sum + item.items.length, 0),
);

const summary = computed(
  () =>
    `${props.series.length} 条曲线，共 ${totalPoints.value} 个数据点${unitSuffix(unit.value)}`,
);

function palette(): { colors: string[]; ink: string; muted: string; line: string } {
  return {
    colors: [
      cssToken("--blue", "#1e3a8a"),
      cssToken("--sky", "#0e7490"),
      cssToken("--green", "#047857"),
      cssToken("--amber", "#b45309"),
      cssToken("--red", "#b91c1c"),
      "#6d28d9",
    ],
    ink: cssToken("--ink", "#111c2e"),
    muted: cssToken("--muted", "#64748b"),
    line: cssToken("--line", "#e2e8f0"),
  };
}

function chartOption(): EChartsCoreOption {
  const theme = palette();
  const lines = props.series.map((item) => ({
    name: item.point_code,
    type: "line",
    showSymbol: false,
    symbol: "circle",
    symbolSize: 5,
    smooth: false,
    connectNulls: false,
    lineStyle: { width: 2 },
    emphasis: { focus: "series" },
    data: item.items
      .map((point) => {
        const value = numericValue(point.value);
        const time = parseTime(point.time);
        return value === null || time === null ? null : [time, value];
      })
      .filter((point): point is [number, number] => point !== null),
  }));

  return {
    animation: false,
    color: theme.colors,
    grid: {
      left: 6,
      right: 14,
      top: lines.length > 1 ? 30 : 10,
      bottom: 4,
      containLabel: true,
    },
    tooltip: {
      trigger: "axis",
      backgroundColor: "rgba(17, 28, 46, 0.92)",
      borderWidth: 0,
      textStyle: { color: "#ffffff", fontSize: 11 },
      axisPointer: {
        type: "line",
        lineStyle: { color: theme.muted, width: 1, type: "dashed" },
      },
      valueFormatter: (value: unknown) =>
        typeof value === "number"
          ? `${value.toLocaleString("zh-CN", { maximumFractionDigits: 2 })}${unitSuffix(unit.value)}`
          : "—",
    },
    legend:
      lines.length > 1
        ? {
            top: 0,
            right: 4,
            icon: "roundRect",
            itemWidth: 10,
            itemHeight: 3,
            itemGap: 10,
            textStyle: { color: theme.muted, fontSize: 10 },
          }
        : undefined,
    xAxis: {
      type: "time",
      boundaryGap: false,
      axisLine: { lineStyle: { color: theme.line } },
      axisTick: { show: false },
      axisLabel: { color: theme.muted, fontSize: 10, hideOverlap: true },
      splitLine: { show: false },
    },
    yAxis: {
      type: "value",
      scale: true,
      axisLabel: { color: theme.muted, fontSize: 10 },
      axisLine: { show: false },
      axisTick: { show: false },
      splitLine: { lineStyle: { color: theme.line, type: "dashed" } },
    },
    series: lines,
  };
}

function render(): void {
  if (!chart) return;
  chart.setOption(chartOption(), { notMerge: true });
}

onMounted(async () => {
  const element = chartEl.value;
  if (!element) return;
  chart = echarts.init(element, undefined, { renderer: "canvas" });
  render();
  if (typeof ResizeObserver !== "undefined") {
    observer = new ResizeObserver(() => chart?.resize());
    observer.observe(element);
  }
  await nextTick();
  chart.resize();
});

watch(
  () => [props.series, props.latest] as const,
  () => render(),
  { deep: true },
);

onBeforeUnmount(() => {
  observer?.disconnect();
  observer = null;
  chart?.dispose();
  chart = null;
});
</script>

<style scoped>
.trend {
  display: flex;
  min-width: 0;
  min-height: 0;
  flex: 1;
  flex-direction: column;
  gap: 4px;
}

.trend-meta {
  display: flex;
  flex: none;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  min-width: 0;
}

.trend-last {
  display: flex;
  align-items: baseline;
  gap: 6px;
  min-width: 0;
  font-variant-numeric: var(--numeric-variant);
}

.trend-point {
  overflow: hidden;
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.trend-value {
  color: var(--ink);
  font-size: 17px;
  font-weight: 650;
  font-variant-numeric: var(--numeric-variant);
}

.trend-unit {
  color: var(--muted);
  font-size: 12px;
}

.trend-time {
  flex: none;
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 12px;
  white-space: nowrap;
}

.trend-chart {
  width: 100%;
  min-height: 120px;
  flex: 1;
}
</style>
