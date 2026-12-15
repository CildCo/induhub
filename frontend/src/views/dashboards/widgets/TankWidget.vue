<template>
  <div class="tank" :class="{ 'is-warning': outOfRange, 'is-empty': value === null }">
    <svg
      class="tank-svg"
      viewBox="0 0 120 148"
      role="img"
      :aria-label="summary"
    >
      <defs>
        <clipPath :id="clipId">
          <rect x="18" y="26" width="84" height="108" rx="11" />
        </clipPath>
      </defs>

      <rect
        class="tank-shell"
        x="18"
        y="26"
        width="84"
        height="108"
        rx="11"
      />
      <g :clip-path="`url(#${clipId})`">
        <rect
          class="tank-fill"
          x="18"
          :y="fillTop"
          width="84"
          :height="fillHeight"
        />
        <line
          v-if="fillHeight > 0"
          class="tank-surface"
          x1="18"
          :x2="102"
          :y1="fillTop"
          :y2="fillTop"
        />
      </g>
      <rect
        class="tank-outline"
        x="18"
        y="26"
        width="84"
        height="108"
        rx="11"
      />
      <line class="tank-lid" x1="14" y1="26" x2="106" y2="26" />
      <line class="tank-foot" x1="42" y1="134" x2="42" y2="142" />
      <line class="tank-foot" x1="78" y1="134" x2="78" y2="142" />

      <text class="tank-level" x="60" y="86" text-anchor="middle">
        {{ levelText }}
      </text>
      <text class="tank-unit" x="60" y="102" text-anchor="middle">
        {{ unit || "液位" }}
      </text>
    </svg>

    <div class="tank-scale">
      <span>{{ formatNumber(min, 0) }}</span>
      <span class="tank-percent">{{ percentText }}</span>
      <span>{{ formatNumber(max, 0) }}</span>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, useId } from "vue";
import type { LatestReading } from "../../../api/d2";
import {
  asNumber,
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

const clipId = `tank-clip-${useId().replace(/[^a-zA-Z0-9_-]/g, "")}`;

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

const value = computed(() =>
  numericValue(findReading(props.latest, pointCode.value)?.value ?? null),
);

const ratio = computed(() => {
  const current = value.value;
  if (current === null) return 0;
  return Math.min(1, Math.max(0, (current - min.value) / (max.value - min.value)));
});

const outOfRange = computed(() => {
  const current = value.value;
  return current !== null && (current < min.value || current > max.value);
});

const fillHeight = computed(() => 108 * ratio.value);
const fillTop = computed(() => 134 - fillHeight.value);
const percentText = computed(
  () => `${Math.round(ratio.value * 100)}%`,
);
const levelText = computed(() => {
  const current = value.value;
  return current === null ? "—" : formatNumber(current, 1);
});

const summary = computed(() => {
  const current = value.value;
  if (current === null) return `${pointCode.value || "储罐"}：暂无数据`;
  return `${pointCode.value}：${formatNumber(current, 1)}${unitSuffix(unit.value)}，约占 ${percentText.value}`;
});
</script>

<style scoped>
.tank {
  display: flex;
  min-width: 0;
  min-height: 0;
  flex: 1;
  align-items: center;
  justify-content: center;
  gap: 8px;
}

.tank-svg {
  display: block;
  min-height: 0;
  max-height: 100%;
  flex: 1;
  height: 100%;
  max-width: 150px;
}

.tank-shell {
  fill: color-mix(in srgb, var(--bg) 70%, var(--card));
  stroke: none;
}

.tank-fill {
  fill: color-mix(in srgb, var(--blue) 62%, var(--card));
  transition: y 0.4s ease, height 0.4s ease;
}

.is-warning .tank-fill {
  fill: color-mix(in srgb, var(--amber) 66%, var(--card));
}

.is-empty .tank-fill {
  fill: transparent;
}

.tank-surface {
  stroke: color-mix(in srgb, var(--blue) 84%, #ffffff);
  stroke-width: 1.4;
}

.is-warning .tank-surface {
  stroke: color-mix(in srgb, var(--amber) 84%, #ffffff);
}

.tank-outline {
  fill: none;
  stroke: color-mix(in srgb, var(--muted) 55%, var(--line));
  stroke-width: 1.6;
}

.tank-lid,
.tank-foot {
  stroke: color-mix(in srgb, var(--muted) 55%, var(--line));
  stroke-width: 1.6;
  stroke-linecap: round;
}

.tank-level {
  fill: var(--ink);
  font-family: var(--font-mono);
  font-size: 18px;
  font-weight: 650;
  font-variant-numeric: var(--numeric-variant);
}

.tank-unit {
  fill: var(--muted);
  font-size: 12px;
}

.tank-scale {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  align-self: stretch;
  padding: 8px 0;
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 12px;
  font-variant-numeric: var(--numeric-variant);
}

.tank-percent {
  color: var(--ink);
  font-weight: 650;
}

@media (max-width: 480px) {
  .tank-scale {
    display: none;
  }
}
</style>
