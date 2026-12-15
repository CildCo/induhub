<template>
  <span class="status-text" :class="tone">
    <span class="status-dot" aria-hidden="true"></span>
    <span>{{ label }}</span>
  </span>
</template>

<script setup lang="ts">
withDefaults(
  defineProps<{
    label: string;
    tone?: "online" | "offline" | "warning" | "error" | "neutral";
  }>(),
  { tone: "neutral" },
);
</script>

<style scoped>
.status-text {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  color: var(--muted);
  font-size: var(--text-sm);
  white-space: nowrap;
}

.status-dot {
  width: 7px;
  height: 7px;
  flex: none;
  border-radius: 50%;
  background: var(--faint);
}

.status-text.online {
  color: var(--green);
}

.status-text.online .status-dot {
  background: var(--green);
}

.status-text.warning {
  color: var(--amber);
}

.status-text.warning .status-dot {
  background: var(--amber);
}

.status-text.error {
  color: var(--red);
}

.status-text.error .status-dot {
  background: var(--red);
}
</style>
