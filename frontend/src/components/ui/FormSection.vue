<template>
  <section class="form-section">
    <header class="section-head">
      <button
        v-if="collapsible"
        type="button"
        class="section-toggle"
        :aria-expanded="open"
        @click="open = !open"
      >
        <span class="chevron" :class="{ 'is-open': open }" aria-hidden="true">›</span>
        <span class="section-title">{{ title }}</span>
      </button>
      <h3 v-else class="section-title">{{ title }}</h3>
      <div v-if="$slots.actions" class="section-actions">
        <slot name="actions" />
      </div>
    </header>
    <p v-if="description" class="section-description">{{ description }}</p>
    <div v-show="open" class="section-body">
      <slot />
    </div>
  </section>
</template>

<script setup lang="ts">
import { ref } from "vue";

const props = withDefaults(
  defineProps<{
    title: string;
    description?: string;
    collapsible?: boolean;
    defaultOpen?: boolean;
  }>(),
  {
    description: "",
    collapsible: false,
    defaultOpen: true,
  },
);

const open = ref(props.defaultOpen);
</script>

<style scoped>
.form-section {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 10px;
  padding: 18px 0;
  border-top: 1px solid var(--line-soft);
}

.form-section:first-child {
  padding-top: 0;
  border-top: 0;
}

.section-head {
  display: flex;
  align-items: center;
  gap: 10px;
}

.section-title {
  margin: 0;
  color: var(--ink);
  font-size: var(--text-lg);
  font-weight: 650;
  line-height: 1.3;
}

.section-toggle {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 0;
  border: 0;
  background: transparent;
  color: inherit;
  font: inherit;
  text-align: left;
}

.chevron {
  display: inline-block;
  color: var(--muted);
  transform: rotate(0deg);
  transition: transform 120ms ease;
}

.chevron.is-open {
  transform: rotate(90deg);
}

.section-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-left: auto;
}

.section-description {
  margin: -4px 0 0;
  color: var(--muted);
  font-size: var(--text-xs);
  line-height: 1.6;
}

.section-body {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 14px;
}
</style>
