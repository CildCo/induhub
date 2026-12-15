<template>
  <div ref="hostEl" class="canvas-host" data-testid="dashboard-canvas">
    <div
      class="canvas"
      :class="{ 'theme-control': theme === 'control' }"
      :style="{ height: `${canvasHeight}px` }"
    >
      <span
        v-if="mode === 'scada'"
        class="scada-badge"
        data-testid="canvas-scada-badge"
      >
        自由组态
      </span>
      <div class="grid-backdrop" :style="backdropStyle" aria-hidden="true" />

      <article
        v-for="widget in widgets"
        :key="widget.id"
        class="canvas-widget"
        :class="{
          'is-selected': widget.id === selectedId,
          'is-dragging': drag?.id === widget.id,
          'is-readonly': readonly,
        }"
        :style="widgetStyle(widget)"
        role="group"
        :aria-label="`${WIDGET_LABELS[widget.type]}：${widget.title || WIDGET_LABELS[widget.type]}`"
        data-testid="canvas-widget"
        :data-widget-id="widget.id"
        :data-widget-type="widget.type"
        @pointerdown="selectWidget(widget)"
      >
        <header
          class="widget-header"
          @pointerdown.stop.prevent="beginDrag($event, widget, 'move')"
        >
          <IndustrialIcon
            :name="WIDGET_ICONS[widget.type]"
            :size="15"
            class="widget-icon"
          />
          <span class="widget-title">
            {{ widget.title || WIDGET_LABELS[widget.type] }}
          </span>
          <span class="widget-type">{{ WIDGET_LABELS[widget.type] }}</span>
        </header>

        <div class="widget-body">
          <IndustrialIcon
            :name="WIDGET_ICONS[widget.type]"
            :size="26"
            class="placeholder-icon"
          />
          <span class="placeholder-label">{{ WIDGET_LABELS[widget.type] }}</span>
          <span class="placeholder-hint">编辑器中显示占位，预览时渲染数据</span>
        </div>

        <span
          v-if="!readonly"
          class="resize-handle"
          title="调整大小"
          @pointerdown.stop.prevent="beginDrag($event, widget, 'resize')"
        />
      </article>

      <p v-if="widgets.length === 0" class="canvas-empty">
        从左侧组件库添加组件开始搭建看板。
      </p>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import IndustrialIcon from "../../../components/icons/IndustrialIcon.vue";
import {
  GAP,
  ROW_HEIGHT,
  clampRect,
  gridMetrics,
  overlaps,
  snapRect,
  type GridRect,
} from "../grid";
import {
  WIDGET_ICONS,
  WIDGET_LABELS,
  type DashboardMode,
  type DashboardTheme,
  type DashboardWidget,
} from "../types";

const props = defineProps<{
  widgets: DashboardWidget[];
  selectedId: string | null;
  readonly?: boolean;
  mode?: DashboardMode;
  theme?: DashboardTheme;
}>();

const emit = defineEmits<{
  (e: "select", id: string): void;
  (e: "update", id: string, rect: GridRect): void;
  (e: "reject"): void;
}>();

interface DragState {
  id: string;
  mode: "move" | "resize";
  startX: number;
  startY: number;
  origin: GridRect;
  preview: GridRect;
}

const hostEl = ref<HTMLElement | null>(null);
const canvasWidth = ref(0);
const drag = ref<DragState | null>(null);

const metrics = computed(() => gridMetrics(canvasWidth.value));

const rows = computed(() => {
  const bottom = props.widgets.reduce(
    (value, widget) => Math.max(value, widget.y + widget.h),
    0,
  );
  const draggingBottom = drag.value
    ? drag.value.preview.y + drag.value.preview.h
    : 0;
  return Math.max(6, Math.ceil(Math.max(bottom, draggingBottom)) + 2);
});

const canvasHeight = computed(
  () => rows.value * (ROW_HEIGHT + GAP) - GAP,
);

const backdropStyle = computed(() => {
  const { columnStep, rowStep } = metrics.value;
  return {
    backgroundImage:
      "linear-gradient(to right, var(--line) 1px, transparent 1px), linear-gradient(to bottom, var(--line) 1px, transparent 1px)",
    backgroundSize: `${Math.max(columnStep, 1)}px ${Math.max(rowStep, 1)}px`,
  };
});

function displayRect(widget: DashboardWidget): GridRect {
  if (drag.value && drag.value.id === widget.id) return drag.value.preview;
  return widget;
}

function widgetStyle(widget: DashboardWidget): Record<string, string> {
  const rect = displayRect(widget);
  const { columnStep, rowStep } = metrics.value;
  return {
    left: `${rect.x * columnStep}px`,
    top: `${rect.y * rowStep}px`,
    width: `${Math.max(0, rect.w * columnStep - GAP)}px`,
    height: `${Math.max(0, rect.h * rowStep - GAP)}px`,
  };
}

function selectWidget(widget: DashboardWidget): void {
  emit("select", widget.id);
}

function beginDrag(
  event: PointerEvent,
  widget: DashboardWidget,
  mode: "move" | "resize",
): void {
  if (props.readonly) return;
  if (event.button !== 0) return;
  emit("select", widget.id);
  drag.value = {
    id: widget.id,
    mode,
    startX: event.clientX,
    startY: event.clientY,
    origin: { x: widget.x, y: widget.y, w: widget.w, h: widget.h },
    preview: { x: widget.x, y: widget.y, w: widget.w, h: widget.h },
  };
  const target = event.currentTarget;
  if (target instanceof HTMLElement) {
    target.setPointerCapture?.(event.pointerId);
  }
  window.addEventListener("pointermove", onPointerMove);
  window.addEventListener("pointerup", onPointerUp);
  window.addEventListener("pointercancel", onPointerCancel);
}

function onPointerMove(event: PointerEvent): void {
  const state = drag.value;
  if (!state) return;
  const { columnStep, rowStep } = metrics.value;
  const deltaColumns =
    columnStep > 0 ? Math.round((event.clientX - state.startX) / columnStep) : 0;
  const deltaRows =
    rowStep > 0 ? Math.round((event.clientY - state.startY) / rowStep) : 0;

  let preview: GridRect;
  if (state.mode === "move") {
    preview = clampRect({
      x: state.origin.x + deltaColumns,
      y: state.origin.y + deltaRows,
      w: state.origin.w,
      h: state.origin.h,
    });
  } else {
    preview = clampRect({
      x: state.origin.x,
      y: state.origin.y,
      w: state.origin.w + deltaColumns,
      h: state.origin.h + deltaRows,
    });
  }
  drag.value = { ...state, preview };
}

function onPointerUp(): void {
  const state = drag.value;
  finishDrag();
  if (!state) return;
  const widget = props.widgets.find((item) => item.id === state.id);
  if (!widget) return;
  const next = snapRect(state.preview);
  if (
    next.x === widget.x &&
    next.y === widget.y &&
    next.w === widget.w &&
    next.h === widget.h
  ) {
    return;
  }
  // Free-form (SCADA) mode intentionally allows widgets to overlap; the grid
  // mode keeps the collision rejection and restores the previous position.
  if (props.mode !== "scada") {
    const blocked = props.widgets.some(
      (item) => item.id !== state.id && overlaps(next, item),
    );
    if (blocked) {
      emit("reject");
      return;
    }
  }
  emit("update", state.id, next);
}

function onPointerCancel(): void {
  finishDrag();
}

function finishDrag(): void {
  drag.value = null;
  window.removeEventListener("pointermove", onPointerMove);
  window.removeEventListener("pointerup", onPointerUp);
  window.removeEventListener("pointercancel", onPointerCancel);
}

let resizeObserver: ResizeObserver | null = null;

onMounted(() => {
  const element = hostEl.value;
  if (!element) return;
  canvasWidth.value = element.clientWidth;
  if (typeof ResizeObserver !== "undefined") {
    resizeObserver = new ResizeObserver((entries) => {
      const entry = entries[0];
      if (entry) canvasWidth.value = entry.contentRect.width;
    });
    resizeObserver.observe(element);
  }
});

onBeforeUnmount(() => {
  finishDrag();
  resizeObserver?.disconnect();
  resizeObserver = null;
});
</script>

<style scoped>
.canvas-host {
  width: 100%;
  min-width: 0;
  overflow-x: auto;
}

.canvas {
  position: relative;
  width: 100%;
  min-height: 360px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--card);
  box-shadow: var(--shadow-1);
  overflow: hidden;
}

.grid-backdrop {
  position: absolute;
  inset: 0;
  opacity: 0.65;
  pointer-events: none;
}

.scada-badge {
  position: absolute;
  top: 8px;
  right: 10px;
  z-index: 3;
  padding: 2px 8px;
  border: 1px solid color-mix(in srgb, var(--sky) 30%, var(--line));
  border-radius: 999px;
  background: color-mix(in srgb, var(--sky) 8%, var(--card));
  color: var(--sky);
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.04em;
  pointer-events: none;
}

.canvas-widget {
  position: absolute;
  display: flex;
  min-width: 0;
  flex-direction: column;
  overflow: hidden;
  border: 1px solid var(--line);
  border-radius: 12px;
  background: var(--card);
  box-shadow: 0 1px 2px rgba(17, 28, 46, 0.05);
  user-select: none;
}

.canvas-widget.is-selected {
  border-color: color-mix(in srgb, var(--blue) 48%, var(--line));
  box-shadow:
    0 0 0 1px color-mix(in srgb, var(--blue) 40%, transparent),
    0 10px 26px rgba(17, 28, 46, 0.1);
}

.canvas-widget.is-dragging {
  z-index: 4;
  opacity: 0.9;
}

.widget-header {
  display: flex;
  min-height: 30px;
  flex: none;
  align-items: center;
  gap: 6px;
  padding: 5px 9px;
  border-bottom: 1px solid var(--line);
  background: color-mix(in srgb, var(--bg) 55%, var(--card));
  color: var(--muted);
  cursor: grab;
  touch-action: none;
}

.is-dragging .widget-header {
  cursor: grabbing;
}

.is-readonly .widget-header {
  cursor: default;
}

.widget-icon {
  color: var(--sky);
}

.widget-title {
  min-width: 0;
  flex: 1;
  overflow: hidden;
  color: var(--ink);
  font-size: 12px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.widget-type {
  flex: none;
  color: var(--muted);
  font-size: 12px;
  letter-spacing: 0.04em;
  text-transform: uppercase;
}

.widget-body {
  display: flex;
  min-height: 0;
  flex: 1;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 3px;
  padding: 8px;
  color: var(--muted);
  text-align: center;
}

.placeholder-icon {
  color: color-mix(in srgb, var(--sky) 62%, var(--muted));
}

.placeholder-label {
  color: var(--ink);
  font-size: 12px;
  font-weight: 600;
}

.placeholder-hint {
  font-size: 12px;
  line-height: 1.35;
}

.resize-handle {
  position: absolute;
  right: 0;
  bottom: 0;
  width: 16px;
  height: 16px;
  border-right: 2px solid color-mix(in srgb, var(--blue) 52%, var(--line));
  border-bottom: 2px solid color-mix(in srgb, var(--blue) 52%, var(--line));
  border-radius: 0 0 10px 0;
  cursor: nwse-resize;
  touch-action: none;
}

.canvas-empty {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  margin: 0;
  color: var(--muted);
  font-size: 12px;
  pointer-events: none;
}
</style>
