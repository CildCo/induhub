<template>
  <div class="form-field" :class="{ 'is-invalid': Boolean(error) }">
    <label v-if="label" class="field-label" :for="fieldId">
      {{ label }}
      <span v-if="required" class="field-required" aria-hidden="true">*</span>
    </label>
    <slot />
    <p v-if="error" class="field-error" role="alert">{{ error }}</p>
    <p v-else-if="hint" class="field-hint">{{ hint }}</p>
  </div>
</template>

<script setup lang="ts">
withDefaults(
  defineProps<{
    label?: string;
    hint?: string;
    error?: string;
    required?: boolean;
    fieldId?: string;
  }>(),
  {
    label: "",
    hint: "",
    error: "",
    required: false,
    fieldId: undefined,
  },
);
</script>

<style scoped>
.form-field {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 6px;
}

.field-label {
  color: var(--muted);
  font-size: var(--text-xs);
  font-weight: 500;
  line-height: 1.4;
}

.field-required {
  margin-left: 2px;
  color: var(--red);
}

.field-hint,
.field-error {
  margin: 0;
  font-size: var(--text-xs);
  line-height: 1.5;
}

.field-hint {
  color: var(--muted);
}

.field-error {
  color: var(--red);
}

.form-field.is-invalid :deep(.el-input__wrapper),
.form-field.is-invalid :deep(.el-select__wrapper),
.form-field.is-invalid :deep(.el-textarea__inner) {
  box-shadow: 0 0 0 1px var(--red) inset;
}

.form-field.is-invalid :deep(.el-input__wrapper.is-focus),
.form-field.is-invalid :deep(.el-select__wrapper.is-focused),
.form-field.is-invalid :deep(.el-textarea__inner:focus) {
  box-shadow: 0 0 0 2px var(--red) inset;
}
</style>
