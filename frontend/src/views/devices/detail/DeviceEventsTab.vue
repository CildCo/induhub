<template>
  <div data-testid="device-events">
    <div class="tab-sections">
      <BentoCard variant="section" title="设备事件">
        <div class="event-controls">
          <div class="control-field">
            <label class="control-label" for="event-key-filter">事件标识</label>
            <el-input
              id="event-key-filter"
              v-model="draftKey"
              class="filter-input mono"
              placeholder="event_key"
              autocomplete="off"
              spellcheck="false"
              data-testid="event-key-filter"
              @change="onFilterChange"
              @keyup.enter="onFilterChange"
            />
          </div>

          <div class="range-group" role="group" aria-label="事件时间范围">
            <button
              v-for="option in EVENT_RANGES"
              :key="option.key"
              type="button"
              class="range-button"
              :class="{ 'is-active': range === option.key }"
              :aria-pressed="range === option.key"
              :data-testid="`event-range-${option.key}`"
              @click="$emit('select-range', option.key)"
            >
              {{ option.label }}
            </button>
          </div>

          <p class="limit-note">
            最近 {{ EVENT_LIMIT }} 条 · 按设备时间筛选
          </p>
        </div>

        <div
          v-if="loading"
          class="events-skeleton"
          role="status"
          data-testid="events-loading"
        >
          <span
            v-for="line in 4"
            :key="line"
            class="skeleton-bar"
            :style="{ width: ['92%', '78%', '85%', '66%'][line - 1] }"
          />
          <span class="sr-only">正在加载设备事件</span>
        </div>

        <div v-else-if="error" class="inline-error" role="alert">
          <span>{{ error }}</span>
          <AppButton type="button" @click="$emit('retry')" size="md">
            重试
          </AppButton>
        </div>

        <p
          v-else-if="events.length === 0"
          class="state-block"
          role="status"
          aria-live="polite"
          data-testid="events-empty"
        >
          暂无设备事件
        </p>

        <template v-else>
          <div class="table-scroll">
            <table class="data-table event-table" data-testid="event-table">
              <caption class="sr-only">设备事件</caption>
              <thead>
                <tr>
                  <th scope="col">事件标识</th>
                  <th scope="col">级别</th>
                  <th scope="col">设备时间</th>
                  <th scope="col">接收时间</th>
                  <th scope="col">参数</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="event in events"
                  :key="event.id"
                  data-testid="event-row"
                >
                  <td class="event-key mono">{{ event.event_key }}</td>
                  <td>
                    <StatusText
                      :label="eventLevelLabel(event.level)"
                      :tone="eventLevelTone(event.level) as any"
                    />
                  </td>
                  <td class="muted">
                    {{ formatReadingTime(event.device_ts) }}
                  </td>
                  <td class="muted">
                    {{ formatReadingTime(event.received_ts) }}
                  </td>
                  <td class="params-cell">
                    <details v-if="hasParams(event.params)">
                      <summary data-testid="event-params-toggle">参数</summary>
                      <pre class="json-block" data-testid="event-params-json">{{
                        prettyJson(event.params)
                      }}</pre>
                    </details>
                    <span v-else class="muted">—</span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          <p v-if="events.length >= EVENT_LIMIT" class="truncation-note">
            仅显示最近 {{ EVENT_LIMIT }} 条事件，可缩小时间范围或填写事件标识
          </p>
        </template>
      </BentoCard>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, watch } from "vue";
import { AppButton } from "../../../components/ui";
import BentoCard from "../../../components/bento/BentoCard.vue";
import StatusText from "../../../components/common/StatusText.vue";
import type { DeviceEvent } from "../../../api/d2";
import {
  EVENT_LIMIT,
  EVENT_RANGES,
  eventLevelLabel,
  eventLevelTone,
  formatReadingTime,
  prettyJson,
  type EventRange,
} from "../useDeviceDetail";

const props = withDefaults(
  defineProps<{
    events: DeviceEvent[];
    eventKey: string;
    range: EventRange;
    loading?: boolean;
    error?: string;
  }>(),
  { loading: false, error: "" },
);

const emit = defineEmits<{
  (event: "change-key", value: string): void;
  (event: "select-range", range: EventRange): void;
  (event: "retry"): void;
}>();

const draftKey = ref(props.eventKey);
watch(
  () => props.eventKey,
  (value) => {
    draftKey.value = value;
  },
);

function onFilterChange(): void {
  emit("change-key", draftKey.value);
}

function hasParams(params: Record<string, unknown>): boolean {
  return Object.keys(params ?? {}).length > 0;
}
</script>

<style scoped>
.tab-sections {
  display: grid;
  gap: var(--space-4);
}

.event-controls {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 12px;
  margin-bottom: 14px;
}

.control-field {
  display: flex;
  flex: 1 1 220px;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.control-label {
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
}

.filter-input {
  min-width: 0;
}

.range-group {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  padding: 3px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--surface-muted);
}

.range-button {
  padding: 5px 10px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
}

.range-button:hover {
  color: var(--ink);
}

.range-button.is-active {
  background: color-mix(in srgb, var(--blue) 10%, var(--card));
  color: var(--blue);
}

.limit-note {
  margin: 0 0 6px;
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 12px;
}

.events-skeleton {
  display: grid;
  gap: 10px;
  padding: 4px 0;
}

.skeleton-bar {
  display: block;
  height: 14px;
  border-radius: 7px;
  background: var(--surface-muted);
}

.state-block {
  margin: 0;
  padding: 26px 0;
  color: var(--muted);
  font-size: 12px;
  text-align: center;
}

.inline-error {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border: 1px solid color-mix(in srgb, var(--red) 25%, var(--line));
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--red) 5%, var(--card));
  color: var(--red);
  font-size: 12px;
  line-height: 1.5;
}

.table-scroll {
  overflow-x: auto;
}

.event-table {
  min-width: 720px;
}

.event-table td {
  height: auto;
  padding: 9px 14px;
  vertical-align: top;
}

.event-key {
  color: var(--ink);
  font-weight: 600;
  white-space: nowrap;
}

.params-cell {
  min-width: 180px;
  white-space: normal;
}

.params-cell summary {
  width: fit-content;
  color: var(--blue);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}

.json-block {
  max-width: 420px;
  max-height: 220px;
  margin: 7px 0 0;
  padding: 9px 11px;
  overflow: auto;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--surface-muted);
  color: var(--ink);
  font-family: var(--font-mono);
  font-size: 12px;
  line-height: 1.55;
  white-space: pre;
}

.truncation-note {
  margin: 10px 0 0;
  padding: 6px 9px;
  border: 1px solid color-mix(in srgb, var(--amber) 28%, var(--line));
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--amber) 6%, var(--card));
  color: var(--amber);
  font-size: 12px;
  line-height: 1.5;
}

.mono {
  font-family: var(--font-mono);
}

.muted {
  color: var(--muted);
  white-space: nowrap;
}

.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  white-space: nowrap;
  border: 0;
  clip: rect(0 0 0 0);
  clip-path: inset(50%);
}
</style>
