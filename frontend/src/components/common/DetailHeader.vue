<template>
  <header class="detail-header">
    <div class="detail-head-main">
      <RouterLink v-if="backTo" class="back-link" :to="backTo">
        <IndustrialIcon name="chevron-right" :size="14" class="back-icon" />
        {{ backLabel }}
      </RouterLink>
      <div class="title-row">
        <h1>{{ title }}</h1>
        <slot name="status" />
      </div>
      <p v-if="subtitle" class="subtitle">{{ subtitle }}</p>
      <slot name="meta" />
    </div>
    <div v-if="$slots.actions" class="detail-actions">
      <slot name="actions" />
    </div>
  </header>
</template>

<script setup lang="ts">
import IndustrialIcon from "../icons/IndustrialIcon.vue";

withDefaults(
  defineProps<{
    title: string;
    subtitle?: string;
    backTo?: string;
    backLabel?: string;
  }>(),
  { subtitle: "", backTo: "", backLabel: "返回列表" },
);
</script>

<style scoped>
.detail-header {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  gap: var(--space-4);
  margin-bottom: var(--space-4);
}

.detail-head-main {
  min-width: 0;
}

.back-link {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  margin-bottom: 6px;
  color: var(--muted);
  font-size: var(--text-xs);
}

.back-link:hover {
  color: var(--ink);
}

.back-icon {
  transform: rotate(180deg);
}

.title-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

.title-row h1 {
  margin: 0;
  font-size: var(--text-2xl);
  font-weight: 650;
  line-height: 1.2;
  letter-spacing: -0.015em;
}

.subtitle {
  margin: 5px 0 0;
  color: var(--muted);
  font-size: var(--text-sm);
}

.detail-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  margin-left: auto;
  padding-top: 2px;
}
</style>
