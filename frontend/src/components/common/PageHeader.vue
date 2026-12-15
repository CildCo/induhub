<template>
  <header class="page-header">
    <div class="head-text">
      <h1 class="title">{{ title }}</h1>
      <p v-if="description" class="description">{{ description }}</p>
    </div>
    <div v-if="$slots.actions" class="head-actions">
      <slot name="actions" />
    </div>
  </header>
</template>

<script setup lang="ts">
withDefaults(
  defineProps<{
    title: string;
    /** Retained for call-site compatibility; not rendered. */
    eyebrow?: string;
    description?: string;
  }>(),
  { eyebrow: "", description: "" },
);
</script>

<style scoped>
.page-header {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-3);
  margin-bottom: var(--page-gap);
}

.head-text {
  min-width: 0;
}

.title {
  margin: 0;
  color: var(--ink);
  font-size: var(--text-2xl);
  font-weight: 650;
  line-height: 1.2;
  letter-spacing: -0.015em;
}

.description {
  margin: 5px 0 0;
  max-width: 72ch;
  color: var(--muted);
  font-size: var(--text-sm);
  line-height: 1.5;
}

.head-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  margin-left: auto;
  padding-top: 2px;
}

@media (max-width: 760px) {
  .page-header {
    flex-direction: column;
  }

  .head-actions {
    margin-left: 0;
  }
}
</style>
