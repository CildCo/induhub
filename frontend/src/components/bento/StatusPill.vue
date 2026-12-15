<template>
  <span class="status-pill" :class="toneClass">{{ label }}</span>
</template>

<script setup lang="ts">
import { computed } from "vue";

type StatusTone = "online" | "offline" | "warning" | "error" | "neutral";

const props = withDefaults(
  defineProps<{
    label: string;
    tone?: StatusTone;
  }>(),
  { tone: "neutral" },
);

const toneClass = computed(() =>
  props.tone === "neutral" ? "" : `is-${props.tone}`,
);
</script>
