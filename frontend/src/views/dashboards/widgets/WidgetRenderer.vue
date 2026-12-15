<template>
  <WidgetFrame
    :title="title"
    :icon="icon"
    :loading="loading"
    :error="error"
    :empty="isEmpty"
    :empty-text="emptyText"
    :footnote="footnote"
    :dense="dense"
    :data-widget-id="widget.id"
    :data-widget-type="widget.type"
    :data-theme="theme"
  >
    <component
      :is="definition.renderer"
      v-bind="definition.renderProps(ctx)"
    />
  </WidgetFrame>
</template>

<script setup lang="ts">
import { computed } from "vue";
import {
  asString,
  useWidgetData,
  type WidgetMode,
} from "../../../composables/useWidgetData";
import type {
  DashboardRange,
  DashboardTheme,
  DashboardVariable,
  DashboardWidget,
} from "../types";
import WidgetFrame from "./WidgetFrame.vue";
import {
  getWidgetDefinition,
  type WidgetRenderContext,
} from "./registry";

const props = withDefaults(
  defineProps<{
    widget: DashboardWidget;
    variables?: DashboardVariable[];
    mode?: WidgetMode;
    publicToken?: string;
    timeWindow?: DashboardRange;
    theme?: DashboardTheme;
  }>(),
  {
    variables: () => [],
    mode: "auth",
    publicToken: undefined,
    timeWindow: undefined,
    theme: "light",
  },
);

const {
  loading,
  error,
  series,
  latest,
  rows,
  alarms,
  assetAttributes,
  lastSeen,
  resolution,
  notConfigured,
  config,
  range,
} = useWidgetData(
  () => props.widget,
  () => props.variables,
  () => props.mode,
  () => props.publicToken,
  () => props.timeWindow,
);

const definition = computed(() =>
  getWidgetDefinition(props.widget.type),
);
const title = computed(
  () => props.widget.title || definition.value.label,
);
const icon = computed(() => definition.value.icon);
const dense = computed(
  () =>
    props.widget.type === "pump" ||
    props.widget.type === "valve" ||
    props.widget.type === "stat" ||
    props.widget.type === "status" ||
    props.widget.type === "pipe" ||
    props.widget.type === "connector" ||
    props.widget.type === "command-button" ||
    props.widget.type === "alarm-banner",
);

const textContent = computed(() => {
  const raw = config.value.content;
  return raw === null || raw === undefined ? "" : String(raw);
});

/**
 * Stable context object shared by every widget. Passing refs (not resolved
 * values) lets each definition's `renderProps` run inside the template's
 * reactive effect, so prop updates stay reactive.
 */
const ctx: WidgetRenderContext = {
  series,
  latest,
  rows,
  alarms,
  assetAttributes,
  lastSeen,
  resolution,
  textContent,
  config,
  mode: computed<WidgetMode>(() => props.mode),
};

const pointCode = computed(() => asString(config.value.point_code));
const hasPoint = computed(() =>
  latest.value.some((item) => item.point_code === pointCode.value),
);

const totalSeriesPoints = computed(() =>
  series.value.reduce((sum, item) => sum + item.items.length, 0),
);

const isEmpty = computed(() => {
  if (notConfigured.value) return true;
  switch (props.widget.type) {
    case "text":
      return textContent.value.trim() === "";
    case "timeseries":
      return totalSeriesPoints.value === 0;
    case "table":
      return rows.value.length === 0;
    case "alarm-list":
      return alarms.value.length === 0;
    case "asset-attributes":
      return assetAttributes.value.length === 0;
    case "status":
    case "pipe":
    case "connector":
    case "command-button":
    case "alarm-banner":
      return false;
    default:
      return !hasPoint.value;
  }
});

const emptyText = computed(() => {
  if (notConfigured.value) {
    return (
      definition.value.notConfiguredText ??
      "未配置组件数据，请选择设备与点位"
    );
  }
  switch (props.widget.type) {
    case "text":
      return "未填写文本内容";
    case "timeseries":
      return "所选时间范围内暂无遥测数据";
    case "alarm-list":
      return "暂无告警";
    case "table":
      return "暂无最新数据";
    default:
      return "暂无数据";
  }
});

const RANGE_LABELS: Record<string, string> = {
  "1h": "最近 1 小时",
  "24h": "最近 24 小时",
  "7d": "最近 7 天",
  "30d": "最近 30 天",
};

const footnote = computed(() => {
  const parts: string[] = [];
  if (props.widget.type === "timeseries") {
    if (resolution.value) parts.push(`分辨率 ${resolution.value}`);
    parts.push(
      RANGE_LABELS[range.value] ?? RANGE_LABELS["24h"],
    );
  }
  if (
    props.mode === "auth" &&
    config.value.live === true &&
    (props.widget.type === "timeseries" ||
      props.widget.type === "stat" ||
      props.widget.type === "gauge")
  ) {
    parts.push("实时");
  }
  if (props.mode === "public") parts.push("每 15 秒刷新");
  return parts.join(" · ");
});
</script>
