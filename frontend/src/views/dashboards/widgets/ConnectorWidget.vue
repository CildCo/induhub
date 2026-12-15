<template>
  <div
    class="connector"
    :class="{ 'is-vertical': vertical }"
    :style="connectorStyle"
    role="img"
    :aria-label="summary"
    data-testid="connector-widget"
  >
    <svg
      class="connector-svg"
      viewBox="0 0 100 100"
      preserveAspectRatio="none"
      aria-hidden="true"
    >
      <path class="connector-base" :d="path" />
      <line
        v-for="(line, index) in arrowLines"
        :key="`arrow-${index}`"
        class="connector-base"
        :x1="line.x1"
        :y1="line.y1"
        :x2="line.x2"
        :y2="line.y2"
      />
    </svg>
    <span v-if="label" class="connector-label">{{ label }}</span>
    <span v-if="liveText" class="connector-live">{{ liveText }}</span>
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import type { LatestReading } from "../../../api/d2";
import {
  asNumber,
  findReading,
  formatReading,
  unitSuffix,
} from "./util";

/**
 * A grid-snapped topology connector. Variants are drawn from a tiny fixed
 * path set (no free-form SVG editor); an optional point binding adds a subtle
 * live value next to the static label.
 */
const props = withDefaults(
  defineProps<{
    config: Record<string, unknown>;
    latest?: LatestReading[];
  }>(),
  { latest: () => [] },
);

type ConnectorVariant = "straight" | "elbow" | "tee" | "arrow";

const VARIANT_VALUES: ConnectorVariant[] = [
  "straight",
  "elbow",
  "tee",
  "arrow",
];

const variant = computed<ConnectorVariant>(() => {
  const value = props.config.variant;
  return VARIANT_VALUES.includes(value as ConnectorVariant)
    ? (value as ConnectorVariant)
    : "straight";
});

const vertical = computed(() => props.config.orientation === "vertical");

const thickness = computed(() => {
  const value = asNumber(props.config.thickness, 6);
  if (!Number.isFinite(value)) return 6;
  return Math.min(32, Math.max(2, Math.round(value)));
});

const color = computed(() => {
  const value =
    typeof props.config.color === "string" ? props.config.color.trim() : "";
  return /^#[0-9a-fA-F]{6}$/.test(value) ? value : "#64748b";
});

const label = computed(() =>
  typeof props.config.label === "string" ? props.config.label.trim() : "",
);

const pointCode = computed(() =>
  props.config.point_code == null ? "" : String(props.config.point_code),
);

const unit = computed(() =>
  typeof props.config.unit === "string" ? props.config.unit : "",
);

const path = computed(() => {
  const v = vertical.value;
  switch (variant.value) {
    case "elbow":
      return v ? "M50 4 L50 50 L96 50" : "M4 50 L50 50 L50 96";
    case "tee":
      return v ? "M50 4 L50 96 M50 50 L96 50" : "M4 50 L96 50 M50 50 L50 4";
    default:
      return v ? "M50 4 L50 96" : "M4 50 L96 50";
  }
});

const arrowLines = computed(() => {
  if (variant.value !== "arrow") return [];
  if (vertical.value) {
    return [
      { x1: 50, y1: 96, x2: 39, y2: 84 },
      { x1: 50, y1: 96, x2: 61, y2: 84 },
    ];
  }
  return [
    { x1: 96, y1: 50, x2: 84, y2: 39 },
    { x1: 96, y1: 50, x2: 84, y2: 61 },
  ];
});

const liveText = computed(() => {
  if (!pointCode.value) return "";
  const reading = findReading(props.latest, pointCode.value);
  if (!reading) return "无数据";
  return `${formatReading(reading.value, 2)}${unitSuffix(unit.value)}`;
});

const connectorStyle = computed(() => ({
  "--connector-color": color.value,
  "--connector-thickness": `${thickness.value}px`,
}));

const summary = computed(() => {
  const parts = [`连接线：${variant.value}`];
  if (label.value) parts.push(label.value);
  if (liveText.value) parts.push(liveText.value);
  return parts.join("，");
});
</script>

<style scoped>
.connector {
  position: relative;
  display: flex;
  min-width: 0;
  min-height: 0;
  flex: 1;
  align-items: center;
  justify-content: center;
  overflow: hidden;
}

.connector-svg {
  display: block;
  width: calc(100% - 8px);
  height: calc(100% - 8px);
  overflow: visible;
}

.connector-base {
  fill: none;
  stroke: var(--connector-color);
  stroke-width: var(--connector-thickness);
  stroke-linecap: round;
  stroke-linejoin: round;
  vector-effect: non-scaling-stroke;
  opacity: 0.72;
}

.connector-label {
  position: absolute;
  top: 50%;
  left: 50%;
  max-width: calc(100% - 16px);
  padding: 1px 6px;
  border-radius: 6px;
  background: color-mix(in srgb, var(--card) 86%, transparent);
  color: var(--ink);
  font-size: 12px;
  font-weight: 600;
  line-height: 1.4;
  text-overflow: ellipsis;
  white-space: nowrap;
  overflow: hidden;
  transform: translate(-50%, -50%);
  pointer-events: none;
}

.connector-live {
  position: absolute;
  right: 6px;
  bottom: 4px;
  max-width: calc(100% - 12px);
  overflow: hidden;
  color: var(--muted);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  text-overflow: ellipsis;
  white-space: nowrap;
  pointer-events: none;
}
</style>
