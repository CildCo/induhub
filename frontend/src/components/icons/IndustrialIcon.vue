<script setup lang="ts">
import { computed } from "vue";
import { icons, type IconName } from "./icons";

const props = withDefaults(defineProps<{ name: IconName; size?: number }>(), {
  size: 20,
});

const paths = computed(() => icons[props.name]);
</script>

<template>
  <svg
    :width="size"
    :height="size"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    stroke-width="1.5"
    stroke-linecap="round"
    stroke-linejoin="round"
    aria-hidden="true"
    focusable="false"
  >
    <path v-for="(d, index) in paths" :key="index" :d="d" />
  </svg>
</template>

<style scoped>
svg {
  display: block;
  flex: none;
}
</style>
