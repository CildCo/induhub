<template>
  <div class="empty-state">
    <IndustrialIcon :name="icon" :size="20" />
    <div>
      <strong>{{ title }}</strong>
      <p v-if="description">{{ description }}</p>
    </div>
    <div v-if="$slots.default" class="empty-actions">
      <slot />
    </div>
  </div>
</template>

<script setup lang="ts">
import IndustrialIcon from "../icons/IndustrialIcon.vue";
import type { IconName } from "../icons/icons";

withDefaults(
  defineProps<{
    title: string;
    description?: string;
    icon?: IconName;
  }>(),
  { description: "", icon: "overview" },
);
</script>

<style scoped>
.empty-state {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 18px 4px;
  color: var(--muted);
}

.empty-state strong {
  display: block;
  color: var(--ink);
  font-size: var(--text-sm);
  font-weight: 600;
}

.empty-state p {
  margin: 3px 0 0;
  font-size: var(--text-xs);
}

.empty-actions {
  margin-left: auto;
}
</style>
