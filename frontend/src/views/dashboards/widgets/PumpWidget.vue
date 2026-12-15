<template>
  <div class="machine" :class="stateClass">
    <div class="machine-glyph">
      <svg
        class="pump-svg"
        viewBox="0 0 64 64"
        role="img"
        :aria-label="stateText"
      >
        <circle class="pump-housing" cx="32" cy="32" r="20" />
        <path
          class="pump-nozzles"
          d="M32 5v7M32 52v7M5 32h7M52 32h7"
        />
        <g class="pump-impeller">
          <path
            class="pump-blades"
            d="M32 20v24M20 32h24M24.5 24.5l15 15M39.5 24.5l-15 15"
          />
          <circle class="pump-hub" cx="32" cy="32" r="4" />
        </g>
      </svg>
    </div>
    <div class="machine-info">
      <span class="machine-state">{{ stateText }}</span>
      <span class="machine-value">
        {{ valueText }}
        <span class="machine-threshold">阈值 {{ thresholdText }}</span>
      </span>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import type { LatestReading } from "../../../api/d2";
import { asNumber, findReading, numericValue } from "./util";

const props = withDefaults(
  defineProps<{
    config: Record<string, unknown>;
    latest?: LatestReading[];
  }>(),
  { latest: () => [] },
);

const pointCode = computed(() =>
  props.config.point_code == null ? "" : String(props.config.point_code),
);
const threshold = computed(() => {
  const value = asNumber(props.config.on_value, 1);
  return Number.isFinite(value) ? value : 1;
});
const value = computed(() =>
  numericValue(findReading(props.latest, pointCode.value)?.value ?? null),
);

const isOn = computed(
  () => value.value !== null && Math.abs(value.value - threshold.value) < 1e-9,
);
const hasValue = computed(() => value.value !== null);

const stateClass = computed(() => ({
  "is-on": isOn.value,
  "is-off": hasValue.value && !isOn.value,
  "is-empty": !hasValue.value,
}));

const stateText = computed(() => {
  if (!hasValue.value) return "无数据";
  return isOn.value ? "运行" : "停止";
});

const valueText = computed(() =>
  value.value === null ? "—" : value.value.toLocaleString("zh-CN"),
);

const thresholdText = computed(() =>
  threshold.value.toLocaleString("zh-CN"),
);
</script>

<style scoped>
.machine {
  display: flex;
  min-width: 0;
  min-height: 0;
  flex: 1;
  align-items: center;
  justify-content: center;
  gap: 12px;
  padding: 2px;
}

.machine-glyph {
  display: grid;
  flex: none;
  place-items: center;
  width: 58px;
  height: 58px;
  border: 1px solid var(--line);
  border-radius: 14px;
  background: color-mix(in srgb, var(--bg) 55%, var(--card));
  color: var(--muted);
  transition: color 0.2s ease, border-color 0.2s ease, background 0.2s ease;
}

.is-on .machine-glyph {
  border-color: color-mix(in srgb, var(--green) 38%, var(--line));
  background: color-mix(in srgb, var(--green) 9%, var(--card));
  color: var(--green);
}

.is-off .machine-glyph {
  border-color: color-mix(in srgb, var(--muted) 45%, var(--line));
  color: color-mix(in srgb, var(--ink) 72%, var(--muted));
}

.is-empty .machine-glyph {
  color: var(--muted);
  opacity: 0.72;
}

.pump-svg {
  display: block;
  width: 46px;
  height: 46px;
  overflow: visible;
}

.pump-housing {
  fill: color-mix(in srgb, var(--bg) 55%, var(--card));
  stroke: currentColor;
  stroke-width: 1.8;
  opacity: 0.5;
}

.pump-nozzles {
  stroke: currentColor;
  stroke-width: 1.8;
  stroke-linecap: round;
  opacity: 0.72;
}

.pump-blades {
  stroke: currentColor;
  stroke-width: 1.8;
  stroke-linecap: round;
}

.pump-hub {
  fill: currentColor;
}

.pump-impeller {
  transform-origin: 32px 32px;
}

.is-on .pump-impeller {
  animation: pump-spin 1.1s linear infinite;
}

@keyframes pump-spin {
  to {
    transform: rotate(360deg);
  }
}

@media (prefers-reduced-motion: reduce) {
  .is-on .pump-impeller {
    animation: none;
  }
}

.machine-info {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 3px;
}

.machine-state {
  overflow: hidden;
  color: var(--muted);
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 0.02em;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.is-on .machine-state {
  color: var(--green);
}

.is-off .machine-state {
  color: var(--ink);
}

.machine-value {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  color: var(--ink);
  font-family: var(--font-mono);
  font-size: 12px;
  font-variant-numeric: var(--numeric-variant);
}

.machine-threshold {
  color: var(--muted);
  font-size: 12px;
}
</style>
