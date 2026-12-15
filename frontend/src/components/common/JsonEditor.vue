<template>
  <div class="json-editor">
    <div class="editor-head">
      <label class="field-label" :for="inputId">{{ label }}</label>
      <AppButton
        type="button"
        size="sm"
        variant="ghost"
        :disabled="disabled || Boolean(message) || !modelValue.trim()"
        :data-testid="`${inputId}-format`"
        @click="format"
      >
        格式化
      </AppButton>
    </div>
    <div class="editor-frame" :class="{ 'is-invalid': invalid || Boolean(message) }">
      <div ref="gutterEl" class="gutter" aria-hidden="true">
        <div class="gutter-inner">
          <span v-for="line in lineCount" :key="line">{{ line }}</span>
        </div>
      </div>
      <textarea
        :id="inputId"
        ref="textareaEl"
        class="editor-input mono"
        :value="modelValue"
        :rows="rows"
        :placeholder="placeholder"
        :aria-invalid="invalid || Boolean(message)"
        :aria-describedby="message ? errorId : undefined"
        autocomplete="off"
        autocapitalize="off"
        spellcheck="false"
        wrap="off"
        :disabled="disabled"
        @input="onInput"
        @scroll="syncScroll"
      />
    </div>
    <p v-if="message" :id="errorId" class="editor-error" role="alert">
      {{ message }}
    </p>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, useId, watch } from "vue";
import { AppButton } from "../ui";

const props = withDefaults(
  defineProps<{
    modelValue: string;
    label: string;
    rows?: number;
    placeholder?: string;
    invalid?: boolean;
    disabled?: boolean;
  }>(),
  { rows: 10, placeholder: "", invalid: false, disabled: false },
);

const emit = defineEmits<{
  (event: "update:modelValue", value: string): void;
  (event: "parse-error", message: string): void;
}>();

const inputId = useId();
const errorId = `${inputId}-error`;

const gutterEl = ref<HTMLElement | null>(null);
const textareaEl = ref<HTMLTextAreaElement | null>(null);
const message = ref("");

const lineCount = computed(() => Math.max(1, props.modelValue.split("\n").length));

let timer: ReturnType<typeof setTimeout> | null = null;

watch(
  () => props.modelValue,
  (text) => scheduleParse(text),
  { immediate: true },
);

onBeforeUnmount(() => {
  if (timer !== null) clearTimeout(timer);
});

function onInput(event: Event): void {
  emit("update:modelValue", (event.target as HTMLTextAreaElement).value);
}

function scheduleParse(text: string): void {
  if (timer !== null) clearTimeout(timer);
  timer = setTimeout(() => {
    timer = null;
    const next = parseMessage(text);
    message.value = next;
    emit("parse-error", next);
  }, 150);
}

function parseMessage(text: string): string {
  if (!text.trim()) return "JSON 不能为空";
  try {
    JSON.parse(text);
    return "";
  } catch (error) {
    const detail = error instanceof Error ? error.message : "无法解析";
    return `JSON 语法错误：${detail}`;
  }
}

function format(): void {
  try {
    const parsed = JSON.parse(props.modelValue);
    emit("update:modelValue", JSON.stringify(parsed, null, 2));
  } catch {
    // The inline parse message already explains what to fix.
  }
}

function syncScroll(): void {
  if (gutterEl.value && textareaEl.value) {
    gutterEl.value.scrollTop = textareaEl.value.scrollTop;
  }
}
</script>

<style scoped>
.json-editor {
  display: grid;
  gap: var(--space-1);
  min-width: 0;
}

.editor-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.field-label {
  color: var(--ink);
  font-size: 12px;
  font-weight: 600;
}

.editor-frame {
  display: flex;
  min-width: 0;
  overflow: hidden;
  border: 1px solid var(--line);
  border-radius: 10px;
  background: var(--card);
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}

.editor-frame:focus-within {
  border-color: color-mix(in srgb, var(--blue) 45%, var(--line));
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--blue) 12%, transparent);
}

.editor-frame.is-invalid {
  border-color: color-mix(in srgb, var(--red) 55%, var(--line));
}

.gutter {
  flex: none;
  min-width: 38px;
  max-height: 100%;
  overflow: hidden;
  border-right: 1px solid var(--line);
  background: color-mix(in srgb, var(--muted) 5%, var(--card));
  padding: 10px 8px 10px 0;
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 13px;
  line-height: 1.55;
  text-align: right;
  user-select: none;
}

.gutter-inner {
  display: flex;
  flex-direction: column;
}

.gutter-inner span {
  height: 1.55em;
  font-size: 13px;
}

.editor-input {
  flex: 1;
  min-width: 0;
  margin: 0;
  padding: 10px 12px;
  border: 0;
  outline: none;
  background: transparent;
  color: var(--ink);
  font-family: var(--font-mono);
  font-size: 13px;
  line-height: 1.55;
  resize: vertical;
  tab-size: 2;
  white-space: pre;
}

.editor-input::placeholder {
  color: var(--muted);
  opacity: 0.75;
}

.editor-input:disabled {
  cursor: not-allowed;
  opacity: 0.65;
}

.editor-error {
  margin: 0;
  color: var(--red);
  font-size: 12px;
  line-height: 1.5;
}
</style>
