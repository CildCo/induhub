<template>
  <section class="bento-grid" aria-label="总览内容">
    <slot />
  </section>
</template>

<script setup lang="ts">
/* The grid owns the 12-column rhythm and the responsive collapse so every
   card only has to declare its desktop span. */
</script>

<style scoped>
.bento-grid {
  display: grid;
  grid-template-columns: repeat(12, minmax(0, 1fr));
  gap: 16px;
  align-items: start;
}

.bento-grid :deep(.span-3) {
  grid-column: span 3;
}

.bento-grid :deep(.span-4) {
  grid-column: span 4;
}

.bento-grid :deep(.span-6) {
  grid-column: span 6;
}

.bento-grid :deep(.span-8) {
  grid-column: span 8;
}

.bento-grid :deep(.span-12) {
  grid-column: span 12;
}

@media (max-width: 1100px) {
  .bento-grid :deep(.span-3),
  .bento-grid :deep(.span-4),
  .bento-grid :deep(.span-6),
  .bento-grid :deep(.span-8) {
    grid-column: span 6;
  }
}

@media (max-width: 760px) {
  .bento-grid :deep(.span-3),
  .bento-grid :deep(.span-4),
  .bento-grid :deep(.span-6),
  .bento-grid :deep(.span-8),
  .bento-grid :deep(.span-12) {
    grid-column: span 12;
  }
}
</style>
