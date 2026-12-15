<template>
  <div class="machine" :class="stateClass">
    <div class="machine-glyph">
      <svg
        class="valve-svg"
        viewBox="0 0 64 64"
        role="img"
        :aria-label="stateText"
      >
        <path class="valve-body" d="M6 24l26 8-26 8V24zM58 24L32 32l26 8V24z" />
        <line class="valve-stem" x1="32" y1="32" x2="32" y2="15" />
        <g class="valve-wheel">
          <line x1="23" y1="13" x2="41" y2="13" />
          <line x1="32" y1="4" x2="32" y2="22" />
        </g>
        <line
          v-if="isOpen"
          class="valve-flow"
          x1="3"
          y1="32"
          x2="61"
          y2="32"
        />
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
  const value = asNumber(props.config.open_value, 1);
  return Number.isFinite(value) ? value : 1;
});
const value = computed(() =>
  numericValue(findReading(props.latest, pointCode.value)?.value ?? null),
);

const isOpen = computed(
  () =>
    value.value !== null && Math.abs(value.value - threshold.value) < 1e-9,
);
const hasValue = computed(() => value.value !== null);

const stateClass = computed(() => ({
  "is-on": isOpen.value,
  "is-off": hasValue.value && !isOpen.value,
  "is-empty": !hasValue.value,
}));

const stateText = computed(() => {
  if (!hasValue.value) return "无数据";
  return isOpen.value ? "开启" : "关闭";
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
  border-color: color-mix(in srgb, var(--blue) 38%, var(--line));
  background: color-mix(in srgb, var(--blue) 8%, var(--card));
  color: var(--blue);
}

.is-off .machine-glyph {
  border-color: color-mix(in srgb, var(--muted) 45%, var(--line));
  color: color-mix(in srgb, var(--ink) 72%, var(--muted));
}

.is-empty .machine-glyph {
  color: var(--muted);
  opacity: 0.72;
}

.valve-svg {
  display: block;
  width: 46px;
  height: 46px;
  overflow: visible;
}

.valve-body {
  fill: color-mix(in srgb, var(--bg) 55%, var(--card));
  stroke: currentColor;
  stroke-width: 1.8;
  transition: fill 0.3s ease, stroke 0.3s ease;
}

.valve-stem {
  stroke: currentColor;
  stroke-width: 1.8;
  stroke-linecap: round;
}

.valve-wheel {
  stroke: currentColor;
  stroke-width: 1.8;
  stroke-linecap: round;
  transform-box: view-box;
  transform-origin: 32px 13px;
  transition: transform 0.35s ease;
}

.is-on .valve-wheel {
  transform: rotate(45deg);
}

.valve-flow {
  stroke: currentColor;
  stroke-width: 2.4;
  stroke-dasharray: 5 6;
  opacity: 0.85;
  animation: valve-flow 0.8s linear infinite;
}

@keyframes valve-flow {
  to {
    stroke-dashoffset: -11;
  }
}

@media (prefers-reduced-motion: reduce) {
  .valve-body {
    transition: none;
  }

  .valve-wheel {
    transition: none;
  }

  .valve-flow {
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
  color: var(--blue);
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
