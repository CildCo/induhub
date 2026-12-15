<template>
  <div
    class="pipe"
    :class="[`is-${orientation}`, { 'is-flowing': flowing }]"
    :style="pipeStyle"
    role="img"
    :aria-label="summary"
    data-testid="pipe-widget"
  >
    <svg class="pipe-svg" width="100%" height="100%" aria-hidden="true">
      <line class="pipe-base" :x1="x1" :y1="y1" :x2="x2" :y2="y2" />
      <line
        v-if="flowing"
        class="pipe-flow"
        :x1="x1"
        :y1="y1"
        :x2="x2"
        :y2="y2"
      />
    </svg>
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import type { LatestReading } from "../../../api/d2";
import { asNumber, findReading, numericValue } from "./util";

/**
 * A single pipe segment. The bound point drives the flow animation: when its
 * latest value equals `active_value` the pipe shows an animated dashed stream,
 * otherwise (or while unbound) it renders a static pipe.
 */
const props = withDefaults(
  defineProps<{
    config: Record<string, unknown>;
    latest?: LatestReading[];
  }>(),
  { latest: () => [] },
);

const orientation = computed<"horizontal" | "vertical">(() =>
  props.config.orientation === "vertical" ? "vertical" : "horizontal",
);
const horizontal = computed(() => orientation.value === "horizontal");

const thickness = computed(() => {
  const value = asNumber(props.config.thickness, 6);
  if (!Number.isFinite(value)) return 6;
  return Math.min(32, Math.max(2, Math.round(value)));
});

const color = computed(() => {
  const value =
    typeof props.config.color === "string" ? props.config.color.trim() : "";
  return value || "#64748b";
});

const pointCode = computed(() =>
  props.config.point_code == null ? "" : String(props.config.point_code),
);

const activeValue = computed(() => {
  const value = asNumber(props.config.active_value, 1);
  return Number.isFinite(value) ? value : 1;
});

const value = computed(() =>
  numericValue(findReading(props.latest, pointCode.value)?.value ?? null),
);

const flowing = computed(
  () =>
    value.value !== null &&
    Math.abs(value.value - activeValue.value) < 1e-9,
);

const x1 = computed(() => (horizontal.value ? "2%" : "50%"));
const y1 = computed(() => (horizontal.value ? "50%" : "2%"));
const x2 = computed(() => (horizontal.value ? "98%" : "50%"));
const y2 = computed(() => (horizontal.value ? "50%" : "98%"));

const pipeStyle = computed(() => ({
  "--pipe-color": color.value,
  "--pipe-thickness": `${thickness.value}px`,
}));

const summary = computed(() =>
  flowing.value ? "管道：介质流动中" : "管道：静止",
);
</script>

<style scoped>
.pipe {
  display: flex;
  min-width: 0;
  min-height: 0;
  flex: 1;
  align-items: center;
  justify-content: center;
  padding: 0 4px;
}

.pipe-svg {
  display: block;
  width: 100%;
  height: 100%;
  overflow: visible;
}

.pipe-base {
  stroke: var(--pipe-color);
  stroke-width: var(--pipe-thickness);
  stroke-linecap: butt;
  opacity: 0.42;
}

.pipe-flow {
  stroke: var(--pipe-color);
  stroke-width: calc(var(--pipe-thickness) * 0.5);
  stroke-linecap: butt;
  stroke-dasharray: 10 9;
  animation: pipe-flow 0.9s linear infinite;
}

@keyframes pipe-flow {
  to {
    stroke-dashoffset: -19;
  }
}

@media (prefers-reduced-motion: reduce) {
  .pipe-flow {
    animation: none;
  }
}
</style>
