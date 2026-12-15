<template>
  <div class="gauge">
    <div
      ref="chartEl"
      class="gauge-chart"
      role="img"
      :aria-label="summary"
      data-testid="gauge-chart"
    />
    <div class="gauge-range">
      <span>{{ formatNumber(min, 0) }}{{ unitSuffix(unit) }}</span>
      <span class="gauge-range-label">{{ pointCode || "未绑定点位" }}</span>
      <span>{{ formatNumber(max, 0) }}{{ unitSuffix(unit) }}</span>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import type { LatestReading } from "../../../api/d2";
import { echarts, type EChartsCoreOption, type EChartsType } from "./echarts";
import {
  asNumber,
  cssToken,
  findReading,
  formatNumber,
  numericValue,
  unitSuffix,
} from "./util";

const props = withDefaults(
  defineProps<{
    config: Record<string, unknown>;
    latest?: LatestReading[];
  }>(),
  { latest: () => [] },
);

const chartEl = ref<HTMLElement | null>(null);
let chart: EChartsType | null = null;
let observer: ResizeObserver | null = null;

const pointCode = computed(() =>
  props.config.point_code == null ? "" : String(props.config.point_code),
);
const unit = computed(() =>
  props.config.unit == null ? "" : String(props.config.unit),
);
const min = computed(() => asNumber(props.config.min, 0));
const max = computed(() => {
  const upper = asNumber(props.config.max, 100);
  return upper > min.value ? upper : min.value + 1;
});

const reading = computed(() => findReading(props.latest, pointCode.value));
const value = computed(() => numericValue(reading.value?.value ?? null));

const outOfRange = computed(() => {
  const current = value.value;
  return current !== null && (current < min.value || current > max.value);
});

const summary = computed(() => {
  const current = value.value;
  if (current === null) return `${pointCode.value || "仪表"}：暂无数据`;
  return `${pointCode.value}：${formatNumber(current, 1)}${unitSuffix(unit.value)}，范围 ${formatNumber(min.value, 0)} 至 ${formatNumber(max.value, 0)}`;
});

function gaugeOption(): EChartsCoreOption {
  const ink = cssToken("--ink", "#111c2e");
  const muted = cssToken("--muted", "#64748b");
  const line = cssToken("--line", "#e2e8f0");
  const accent = outOfRange.value
    ? cssToken("--amber", "#b45309")
    : cssToken("--blue", "#1e3a8a");
  const current = value.value;
  const displayValue = current === null ? "—" : formatNumber(current, current >= 100 ? 0 : 1);
  const suffix = unit.value ? ` ${unit.value}` : "";

  return {
    animation: false,
    series: [
      {
        type: "gauge",
        startAngle: 210,
        endAngle: -30,
        min: min.value,
        max: max.value,
        radius: "96%",
        center: ["50%", "64%"],
        progress: {
          show: true,
          width: 13,
          itemStyle: { color: accent },
        },
        axisLine: {
          lineStyle: {
            width: 13,
            color: [[1, line]],
          },
        },
        pointer: {
          show: true,
          length: "56%",
          width: 4,
          itemStyle: { color: accent },
        },
        anchor: {
          show: true,
          size: 10,
          itemStyle: { color: accent },
        },
        axisTick: { show: false },
        splitLine: {
          distance: -13,
          length: 6,
          lineStyle: { color: "#ffffff", width: 1.5 },
        },
        axisLabel: { show: false },
        detail: {
          offsetCenter: [0, "-16%"],
          valueAnimation: false,
          formatter: () => `${displayValue}${suffix}`,
          color: ink,
          fontSize: 22,
          fontWeight: 650,
          fontFamily: "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace",
        },
        title: { show: false },
        data: [{ value: current ?? min.value }],
      },
    ],
  };
}

function render(): void {
  chart?.setOption(gaugeOption(), { notMerge: true });
}

onMounted(() => {
  const element = chartEl.value;
  if (!element) return;
  chart = echarts.init(element, undefined, { renderer: "canvas" });
  render();
  if (typeof ResizeObserver !== "undefined") {
    observer = new ResizeObserver(() => chart?.resize());
    observer.observe(element);
  }
  void nextTick(() => chart?.resize());
});

watch(
  () => [props.config, props.latest] as const,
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
.gauge {
  display: flex;
  min-width: 0;
  min-height: 0;
  flex: 1;
  flex-direction: column;
}

.gauge-chart {
  width: 100%;
  min-height: 96px;
  flex: 1;
}

.gauge-range {
  display: flex;
  flex: none;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 12px;
  font-variant-numeric: var(--numeric-variant);
}

.gauge-range-label {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
