<template>
  <div class="text-body">{{ content }}</div>
</template>

<script setup lang="ts">
defineProps<{ content: string }>();
</script>

<style scoped>
.text-body {
  min-width: 0;
  min-height: 0;
  flex: 1;
  overflow: auto;
  color: var(--ink);
  font-size: 12px;
  line-height: 1.65;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
</style>
