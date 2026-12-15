<template>
  <div data-testid="device-timeline">
    <div class="tab-sections">
      <BentoCard variant="section"
        title="数据流"
        flush
      >
        <template #actions>
          <span v-if="!loading" class="count-chip">
            最近 {{ items.length }} 条
          </span>
          <AppButton
            type="button"
            data-testid="timeline-refresh"
            :disabled="loading"
            @click="$emit('retry')"
            size="md"
          >
            刷新
          </AppButton>
        </template>

        <div
          v-if="loading"
          class="timeline-skeleton"
          role="status"
          data-testid="timeline-loading"
        >
          <span
            v-for="line in 5"
            :key="line"
            class="skeleton-bar"
            :style="{ width: ['88%', '72%', '81%', '64%', '76%'][line - 1] }"
          />
          <span class="sr-only">正在加载数据流</span>
        </div>

        <div
          v-else-if="error"
          class="inline-error"
          role="alert"
          data-testid="timeline-error"
        >
          <span>{{ error }}</span>
          <AppButton type="button" @click="$emit('retry')" size="md">
            重试
          </AppButton>
        </div>

        <p
          v-else-if="items.length === 0"
          class="state-block"
          role="status"
          aria-live="polite"
          data-testid="timeline-empty"
        >
          暂无数据流记录
        </p>

        <ol v-else class="timeline-list" data-testid="timeline-list">
          <li
            v-for="(item, index) in items"
            :key="`${item.time}-${item.kind}-${index}`"
            class="timeline-item"
            data-testid="timeline-item"
          >
            <span
              class="kind-chip"
              :class="`kind-${item.kind}`"
              data-testid="timeline-kind"
            >
              {{ timelineKindLabel(item.kind) }}
            </span>
            <span class="timeline-status" data-testid="timeline-status">
              <StatusText
                :label="item.status"
                :tone="timelineStatusTone(item.status) as any"
              />
            </span>
            <span class="timeline-title" data-testid="timeline-title">
              {{ item.title }}
            </span>
            <span class="timeline-detail" data-testid="timeline-detail">
              {{ item.detail || "—" }}
            </span>
            <time
              class="timeline-time mono"
              :datetime="item.time"
              data-testid="timeline-time"
            >
              {{ formatReadingTime(item.time) }}
            </time>
          </li>
        </ol>
      </BentoCard>
    </div>
  </div>
</template>

<script setup lang="ts">
import { AppButton } from "../../../components/ui";
import BentoCard from "../../../components/bento/BentoCard.vue";
import StatusText from "../../../components/common/StatusText.vue";
import type { TimelineEntry } from "../../../api/d2";
import {
  formatReadingTime,
  timelineKindLabel,
  timelineStatusTone,
} from "../useDeviceDetail";

withDefaults(
  defineProps<{
    items: TimelineEntry[];
    loading?: boolean;
    error?: string;
  }>(),
  { loading: false, error: "" },
);

defineEmits<{ (event: "retry"): void }>();
</script>

<style scoped>
.tab-sections {
  display: grid;
  gap: var(--space-4);
}

.timeline-skeleton {
  display: grid;
  gap: 10px;
  padding: 16px 17px;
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
  margin: 14px 17px;
  padding: 10px 12px;
  border: 1px solid color-mix(in srgb, var(--red) 25%, var(--line));
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--red) 5%, var(--card));
  color: var(--red);
  font-size: 12px;
  line-height: 1.5;
}

.count-chip {
  padding: 2px 8px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--surface-muted);
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: var(--text-xs);
}

.timeline-list {
  margin: 0;
  padding: 0;
  list-style: none;
}

.timeline-item {
  display: grid;
  grid-template-columns: 56px minmax(96px, auto) minmax(150px, 1fr) minmax(180px, 2fr) auto;
  align-items: center;
  gap: 12px;
  padding: 11px 17px;
  border-bottom: 1px solid var(--line);
  font-size: 12px;
}

.timeline-item:last-child {
  border-bottom: 0;
}

.timeline-item:hover {
  background: var(--surface-hover);
}

.kind-chip {
  justify-self: start;
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
  text-align: center;
  white-space: nowrap;
}

.kind-telemetry {
  color: var(--blue);
}

.kind-event,
.kind-rule {
  color: var(--amber);
}

.kind-alarm,
.kind-delivery {
  color: var(--red);
}

.kind-command,
.kind-ota {
  color: var(--ink);
}

.timeline-status {
  justify-self: start;
}

.timeline-title {
  overflow: hidden;
  color: var(--ink);
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.timeline-detail {
  overflow: hidden;
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.timeline-time {
  color: var(--muted);
  font-size: 12px;
  white-space: nowrap;
}

.mono {
  font-family: var(--font-mono);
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

@media (max-width: 760px) {
  .timeline-item {
    grid-template-columns: 56px minmax(90px, auto) 1fr;
  }

  .timeline-detail,
  .timeline-time {
    grid-column: 2 / -1;
  }
}
</style>
