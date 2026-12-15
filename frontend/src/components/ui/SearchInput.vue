<template>
  <el-input
    :model-value="modelValue"
    class="search-input"
    :placeholder="placeholder"
    :aria-label="ariaLabel"
    :disabled="disabled"
    clearable
    @update:model-value="emit('update:modelValue', $event)"
  >
    <template #prefix>
      <IndustrialIcon name="search" :size="15" />
    </template>
  </el-input>
</template>

<script setup lang="ts">
import IndustrialIcon from "../icons/IndustrialIcon.vue";

withDefaults(
  defineProps<{
    modelValue: string;
    placeholder?: string;
    ariaLabel?: string;
    disabled?: boolean;
  }>(),
  { placeholder: "", ariaLabel: "搜索", disabled: false },
);

const emit = defineEmits<{
  (event: "update:modelValue", value: string): void;
}>();

defineOptions({ inheritAttrs: true });
</script>

<style scoped>
.search-input {
  width: 240px;
}
</style>
