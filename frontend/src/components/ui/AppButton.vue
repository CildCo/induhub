<template>
  <RouterLink v-if="to" :to="to" :class="classes">
    <slot />
  </RouterLink>
  <button
    v-else
    :type="type"
    :class="classes"
    :disabled="disabled || loading"
    :aria-busy="loading || undefined"
  >
    <span v-if="loading" class="spinner" aria-hidden="true" />
    <slot />
  </button>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { RouterLink, type RouteLocationRaw } from "vue-router";

const props = withDefaults(
  defineProps<{
    variant?: "primary" | "secondary" | "ghost" | "danger";
    size?: "sm" | "md" | "lg";
    type?: "button" | "submit";
    to?: RouteLocationRaw;
    disabled?: boolean;
    loading?: boolean;
    block?: boolean;
  }>(),
  {
    variant: "secondary",
    size: "md",
    type: "button",
    to: undefined,
    disabled: false,
    loading: false,
    block: false,
  },
);

const classes = computed(() => [
  "app-button",
  `is-${props.variant}`,
  `is-${props.size}`,
  { "is-block": props.block, "is-disabled": props.disabled || props.loading },
]);
</script>

<style scoped>
.app-button {
  box-sizing: border-box;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--card);
  color: var(--ink);
  font-family: inherit;
  font-size: var(--text-xs);
  font-weight: 500;
  line-height: 1;
  text-decoration: none;
  white-space: nowrap;
  cursor: pointer;
  transition:
    border-color 120ms ease,
    background-color 120ms ease,
    color 120ms ease;
}

.app-button.is-sm {
  height: var(--control-sm);
  padding: 0 10px;
}

.app-button.is-md {
  height: var(--control-md);
  padding: 0 12px;
  font-size: var(--text-base);
}

.app-button.is-lg {
  height: var(--control-lg);
  padding: 0 16px;
  font-size: var(--text-md);
}

.app-button.is-block {
  width: 100%;
}

.app-button.is-secondary:hover:not(.is-disabled) {
  border-color: color-mix(in srgb, var(--blue) 35%, var(--line));
  color: var(--blue);
}

.app-button.is-primary {
  border-color: var(--primary-action-bg);
  background: var(--primary-action-bg);
  color: var(--primary-action-ink);
}

.app-button.is-primary:hover:not(.is-disabled) {
  background: color-mix(in srgb, var(--primary-action-bg) 88%, black);
}

.app-button.is-ghost {
  border-color: transparent;
  background: transparent;
  color: var(--muted);
}

.app-button.is-ghost:hover:not(.is-disabled) {
  background: var(--surface-muted);
  color: var(--ink);
}

.app-button.is-danger {
  border-color: color-mix(in srgb, var(--red) 35%, var(--line));
  background: var(--card);
  color: var(--red);
}

.app-button.is-danger:hover:not(.is-disabled) {
  background: color-mix(in srgb, var(--red) 6%, var(--card));
}

.app-button.is-disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.spinner {
  width: 12px;
  height: 12px;
  border: 2px solid currentColor;
  border-right-color: transparent;
  border-radius: 50%;
  animation: spin 700ms linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}
</style>
