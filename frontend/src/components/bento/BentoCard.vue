<template>
  <article
    class="bento-card"
    :class="[`span-${span}`, { 'is-flush': flush, 'is-section': variant === 'section' }]"
  >
    <header class="card-head">
      <div class="card-heading">
        <h2 class="card-title">{{ title }}</h2>
      </div>
      <div v-if="$slots.actions" class="card-actions">
        <slot name="actions" />
      </div>
    </header>

    <div class="card-body">
      <div v-if="loading" class="card-skeleton" role="status" aria-label="正在加载">
        <span
          v-for="line in skeletonLines"
          :key="line"
          class="skeleton-bar"
          :style="{ width: skeletonWidth(line) }"
        />
        <span class="sr-only">正在加载</span>
      </div>
      <div v-else-if="error" class="card-error" role="alert">
        <IndustrialIcon name="alert" :size="16" />
        <span>{{ error }}</span>
        <button type="button" class="retry" @click="$emit('retry')">重试</button>
      </div>
      <div v-else-if="empty" class="card-empty">
        <slot name="empty">{{ emptyText }}</slot>
      </div>
      <slot v-else />
    </div>
  </article>
</template>

<script setup lang="ts">
import IndustrialIcon from "../icons/IndustrialIcon.vue";
import type { IconName } from "../icons/icons";

withDefaults(
  defineProps<{
    title: string;
    /** Retained for call-site compatibility; not rendered. */
    eyebrow?: string;
    span?: 3 | 4 | 6 | 8 | 12;
    /** Retained for call-site compatibility; not rendered. */
    icon?: IconName;
    loading?: boolean;
    error?: string;
    empty?: boolean;
    emptyText?: string;
    flush?: boolean;
    variant?: "card" | "section";
    skeletonLines?: number;
  }>(),
  {
    span: 12,
    loading: false,
    error: "",
    empty: false,
    emptyText: "暂无数据",
    flush: false,
    variant: "card",
    skeletonLines: 3,
  },
);

defineEmits<{ (event: "retry"): void }>();

function skeletonWidth(line: number): string {
  return ["86%", "64%", "74%", "58%"][(line - 1) % 4];
}
</script>

<style scoped>
.bento-card.is-section {
  border: 0;
  border-radius: 0;
  background: transparent;
}

.bento-card.is-section .card-head {
  padding: 0 0 8px;
}

.bento-card.is-section .card-title {
  font-size: var(--text-lg);
}

.bento-card.is-section .card-body {
  padding: 0;
}

.bento-card {
  display: flex;
  min-width: 0;
  flex-direction: column;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--card);
}

.card-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  padding: 12px 14px;
}

.card-heading {
  min-width: 0;
}

.card-title {
  margin: 0;
  color: var(--ink);
  font-size: var(--text-base);
  font-weight: 650;
  line-height: 1.3;
}

.card-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-left: auto;
}

.is-flush .card-body {
  padding: 0;
}

.card-body {
  min-width: 0;
  flex: 1;
  padding: 0 14px 14px;
}

.card-skeleton {
  display: flex;
  flex-direction: column;
  gap: 9px;
  padding: 4px 0;
}

.skeleton-bar {
  height: 10px;
  border-radius: 4px;
  background: linear-gradient(
    90deg,
    var(--surface-muted),
    var(--surface-subtle),
    var(--surface-muted)
  );
  background-size: 200% 100%;
  animation: skeleton 1.4s ease-in-out infinite;
}

@keyframes skeleton {
  to {
    background-position: -200% 0;
  }
}

.card-error {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--red);
  font-size: var(--text-sm);
}

.retry {
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--card);
  color: var(--ink);
  padding: 3px 8px;
  font-size: var(--text-xs);
}

.card-empty {
  padding: 16px 0;
  color: var(--muted);
  font-size: var(--text-sm);
}
</style>
