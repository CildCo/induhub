<template>
  <div class="list-toolbar">
    <div class="toolbar-left">
      <slot />
    </div>
    <div class="toolbar-right">
      <span v-if="count !== undefined" class="toolbar-count">{{ count }}</span>
      <slot name="actions" />
    </div>
  </div>
</template>

<script setup lang="ts">
defineProps<{ count?: string | number }>();
</script>

<style scoped>
.list-toolbar {
  display: flex;
  min-height: var(--toolbar-height);
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 8px 16px;
  border-bottom: 1px solid var(--line-soft);
}

.toolbar-left,
.toolbar-right {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.toolbar-right {
  margin-left: auto;
}

.toolbar-count {
  color: var(--muted);
  font-size: var(--text-xs);
  white-space: nowrap;
}
</style>
