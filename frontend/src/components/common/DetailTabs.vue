<template>
  <div class="detail-tabs" role="tablist" :aria-label="ariaLabel">
    <button
      v-for="(item, index) in items"
      :key="item.key"
      type="button"
      role="tab"
      class="tab-button"
      :class="{ 'is-active': item.key === modelValue }"
      :aria-selected="item.key === modelValue"
      :tabindex="item.key === modelValue ? 0 : -1"
      :data-testid="`detail-tab-${item.key}`"
      @click="$emit('update:modelValue', item.key)"
      @keydown="onKeydown($event, index)"
    >
      {{ item.label }}
      <span v-if="item.count !== undefined" class="tab-count">{{ item.count }}</span>
    </button>
  </div>
</template>

<script lang="ts">
export interface DetailTabItem {
  key: string;
  label: string;
  count?: number | string;
}
</script>

<script setup lang="ts">
import { nextTick } from "vue";

const props = withDefaults(
  defineProps<{ items: DetailTabItem[]; modelValue: string; ariaLabel?: string }>(),
  { ariaLabel: "详情分区" },
);

const emit = defineEmits<{ (event: "update:modelValue", value: string): void }>();

/** WAI-ARIA tabs: Left/Right wrap, Home/End jump to the ends. */
function onKeydown(event: KeyboardEvent, index: number): void {
  const last = props.items.length - 1;
  let next = index;
  if (event.key === "ArrowRight") next = index === last ? 0 : index + 1;
  else if (event.key === "ArrowLeft") next = index === 0 ? last : index - 1;
  else if (event.key === "Home") next = 0;
  else if (event.key === "End") next = last;
  else return;
  event.preventDefault();
  emit("update:modelValue", props.items[next].key);
  void nextTick(() => {
    const list = (event.currentTarget as HTMLElement).parentElement;
    list?.querySelectorAll<HTMLButtonElement>(".tab-button")[next]?.focus();
  });
}
</script>

<style scoped>
.tab-count {
  min-width: 18px;
  padding: 0 5px;
  border-radius: 9px;
  background: var(--surface-muted);
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
  line-height: 1.6;
  text-align: center;
}
</style>
