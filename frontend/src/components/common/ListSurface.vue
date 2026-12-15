<template>
  <section class="list-surface">
    <div v-if="$slots.toolbar" class="list-toolbar">
      <slot name="toolbar" />
    </div>
    <slot />
    <div v-if="$slots.footer" class="list-footer">
      <slot name="footer" />
    </div>
  </section>
</template>

<script setup lang="ts">
defineProps<{ ariaLabel?: string }>();
</script>

<style scoped>
.list-surface {
  overflow: hidden;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--card);
}

.list-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  padding: 10px 14px;
  border-bottom: 1px solid var(--line-soft);
}

.list-footer {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  padding: 10px 14px;
  border-top: 1px solid var(--line-soft);
}
</style>
