<template>
  <div
    ref="hostEl"
    class="stage-host"
    :class="{ 'theme-control': theme === 'control' }"
    data-testid="dashboard-stage"
  >
    <div
      class="stage"
      :class="{ 'is-empty': normalizedWidgets.length === 0 }"
      :style="stageStyle"
    >
      <article
        v-for="widget in normalizedWidgets"
        :key="widget.id"
        class="stage-widget"
        :style="widgetStyle(widget)"
        :aria-label="`${WIDGET_LABELS[widget.type]}：${widget.title || WIDGET_LABELS[widget.type]}`"
        data-testid="stage-widget"
        :data-widget-id="widget.id"
        :data-widget-type="widget.type"
      >
        <WidgetRenderer
          :widget="widget"
          :variables="variables"
          :mode="mode"
          :public-token="publicToken"
          :time-window="timeWindow"
          :theme="theme"
        />
      </article>

      <p
        v-if="normalizedWidgets.length === 0"
        class="stage-empty"
        data-testid="dashboard-stage-empty"
      >
        {{ emptyText }}
      </p>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import type { WidgetMode } from "../../../composables/useWidgetData";
import { GRID_COLUMNS, GAP, ROW_HEIGHT, gridMetrics } from "../grid";
import {
  WIDGET_LABELS,
  defaultWidgetConfig,
  isWidgetType,
  type DashboardLayout,
  type DashboardRange,
  type DashboardTheme,
  type DashboardVariable,
  type DashboardWidget,
  type WidgetBreakpoints,
  type WidgetRect,
} from "../types";
import WidgetRenderer from "../widgets/WidgetRenderer.vue";

/**
 * Read-only counterpart of DashboardCanvas. It shares the same grid maths and
 * pixel metrics but renders the real widgets instead of placeholders and has
 * no pointer interaction.
 */
interface StageWidgetInput {
  id: string;
  type: string;
  title?: string;
  x: number;
  y: number;
  w: number;
  h: number;
  config?: Record<string, unknown>;
  breakpoints?: WidgetBreakpoints;
}

const props = withDefaults(
  defineProps<{
    widgets: StageWidgetInput[];
    variables?: DashboardVariable[];
    layout?: Partial<DashboardLayout> | null;
    mode?: WidgetMode;
    publicToken?: string;
    emptyText?: string;
  }>(),
  {
    variables: () => [],
    layout: null,
    mode: "auth",
    publicToken: undefined,
    emptyText: "此看板还没有组件。",
  },
);

const hostEl = ref<HTMLElement | null>(null);
const stageWidth = ref(0);

const rowHeight = computed(() => {
  const value = props.layout?.rowHeight;
  return typeof value === "number" && Number.isFinite(value) && value > 0
    ? value
    : ROW_HEIGHT;
});

const gap = computed(() => {
  const value = props.layout?.gap;
  return typeof value === "number" && Number.isFinite(value) && value >= 0
    ? value
    : GAP;
});

const theme = computed<DashboardTheme>(() =>
  props.layout?.theme === "control" ? "control" : "light",
);

const timeWindow = computed<DashboardRange | undefined>(() => {
  const range = props.layout?.time_window?.range;
  return range === "1h" ||
    range === "24h" ||
    range === "7d" ||
    range === "30d"
    ? range
    : undefined;
});

/**
 * A kiosk wall or narrow panel gets fewer columns so widgets stay legible.
 * The stored document is always authored on the 12-column grid; each rect is
 * scaled horizontally at render time and keeps its vertical position/height.
 */
const columnCount = computed(() => {
  if (props.layout?.responsive === false) return GRID_COLUMNS;
  const width = stageWidth.value;
  if (width >= 1100) return 12;
  if (width >= 720) return 6;
  return 3;
});

const metrics = computed(() =>
  gridMetrics(stageWidth.value, columnCount.value, rowHeight.value, gap.value),
);

/**
 * Pick the authored override for the measured width. Both breakpoint rects
 * live on the 12-column grid, so the normal scaling below still applies; the
 * override is chosen first and is never scaled twice.
 */
function breakpointRect(source: StageWidgetInput): WidgetRect | null {
  if (props.layout?.responsive === false) return null;
  const breakpoints = source.breakpoints;
  if (breakpoints === null || typeof breakpoints !== "object") return null;
  const width = stageWidth.value;
  const candidate =
    width < 720 ? breakpoints.sm : width < 1100 ? breakpoints.md : undefined;
  if (candidate === null || typeof candidate !== "object") return null;
  const values = [candidate.x, candidate.y, candidate.w, candidate.h];
  return values.every((value) => Number.isFinite(value))
    ? {
        x: Number(candidate.x),
        y: Number(candidate.y),
        w: Number(candidate.w),
        h: Number(candidate.h),
      }
    : null;
}

function scaledRect(source: StageWidgetInput): {
  x: number;
  y: number;
  w: number;
  h: number;
} {
  const authored = breakpointRect(source) ?? source;
  const columns = columnCount.value;
  const scale = columns / GRID_COLUMNS;
  const w = Math.min(
    columns,
    Math.max(1, Math.round((Number(authored.w) || 1) * scale)),
  );
  const x = Math.max(
    0,
    Math.min(Math.round((Number(authored.x) || 0) * scale), columns - w),
  );
  return {
    x,
    y: Math.max(0, Math.round(Number(authored.y) || 0)),
    w,
    h: Math.max(1, Math.round(Number(authored.h) || 1)),
  };
}

const normalizedWidgets = computed<DashboardWidget[]>(() =>
  props.widgets
    .filter((source): source is StageWidgetInput => {
      if (source === null || typeof source !== "object") return false;
      return (
        typeof source.id === "string" &&
        source.id !== "" &&
        isWidgetType(source.type)
      );
    })
    .map((source) => {
      const rect = scaledRect(source);
      const rawConfig =
        source.config !== null && typeof source.config === "object"
          ? source.config
          : {};
      return {
        id: source.id,
        type: source.type as DashboardWidget["type"],
        title:
          typeof source.title === "string" && source.title
            ? source.title
            : WIDGET_LABELS[source.type as DashboardWidget["type"]],
        ...rect,
        config: {
          ...defaultWidgetConfig(source.type as DashboardWidget["type"]),
          ...rawConfig,
        },
      };
    }),
);

const rows = computed(() => {
  const bottom = normalizedWidgets.value.reduce(
    (value, widget) => Math.max(value, widget.y + widget.h),
    0,
  );
  return Math.max(1, bottom);
});

const stageHeight = computed(
  () => rows.value * (rowHeight.value + gap.value) - gap.value,
);

const stageStyle = computed(() =>
  normalizedWidgets.value.length > 0
    ? { height: `${Math.max(0, stageHeight.value)}px` }
    : undefined,
);

function widgetStyle(widget: DashboardWidget): Record<string, string> {
  const { columnStep, rowStep } = metrics.value;
  return {
    left: `${widget.x * columnStep}px`,
    top: `${widget.y * rowStep}px`,
    width: `${Math.max(0, widget.w * columnStep - gap.value)}px`,
    height: `${Math.max(0, widget.h * rowStep - gap.value)}px`,
  };
}

let resizeObserver: ResizeObserver | null = null;

onMounted(() => {
  const element = hostEl.value;
  if (!element) return;
  stageWidth.value = element.clientWidth;
  if (typeof ResizeObserver !== "undefined") {
    resizeObserver = new ResizeObserver((entries) => {
      const entry = entries[0];
      if (entry) stageWidth.value = entry.contentRect.width;
    });
    resizeObserver.observe(element);
  }
});

onBeforeUnmount(() => {
  resizeObserver?.disconnect();
  resizeObserver = null;
});
</script>

<style scoped>
.stage-host {
  width: 100%;
  min-width: 0;
  overflow-x: auto;
}

.stage {
  position: relative;
  width: 100%;
  min-height: 320px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--card);
  box-shadow: var(--shadow-1);
  overflow: hidden;
}

.stage.is-empty {
  min-height: 320px;
}

.stage-widget {
  position: absolute;
  min-width: 0;
  overflow: hidden;
}

.stage-empty {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  margin: 0;
  padding: 24px;
  color: var(--muted);
  font-size: 13px;
  text-align: center;
  pointer-events: none;
}
</style>
