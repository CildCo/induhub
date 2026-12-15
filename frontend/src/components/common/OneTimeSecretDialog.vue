<template>
  <el-dialog
    :model-value="modelValue"
    :title="title"
    width="560px"
    :close-on-click-modal="false"
    destroy-on-close
    @update:model-value="onDialogUpdate"
    @opened="onOpened"
    @closed="onClosed"
  >
    <div class="secret-body">
      <p v-if="prefix" class="secret-prefix">
        <span class="field-label">前缀</span>
        <code class="mono">{{ prefix }}</code>
      </p>

      <label class="field-label" :for="secretId">一次性密钥</label>
      <input
        :id="secretId"
        ref="secretInputEl"
        class="secret-input mono"
        :value="secret"
        readonly
        autocomplete="off"
        autocapitalize="off"
        spellcheck="false"
        data-testid="one-time-secret"
        @focus="onSecretFocus"
      />

      <p class="warning" role="alert">
        <IndustrialIcon name="alert" :size="16" />
        <span>{{ warning }}</span>
      </p>

      <p v-if="copyError" class="copy-error" role="alert">{{ copyError }}</p>
    </div>

    <template #footer>
      <el-button @click="close">关闭</el-button>
      <el-button type="primary" :disabled="!secret" @click="copySecret">
        {{ copied ? "已复制" : "复制密钥" }}
      </el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { onBeforeUnmount, ref, useId, watch } from "vue";
import IndustrialIcon from "../icons/IndustrialIcon.vue";

/**
 * One-time secret surface (API keys and similar credentials).
 *
 * The secret is rendered only while the dialog is open, copied through the
 * clipboard API with a selection fallback, and never logged or written to
 * storage. The parent owns the secret and clears it when the dialog closes.
 */
const props = withDefaults(
  defineProps<{
    modelValue: boolean;
    title: string;
    secret: string;
    prefix?: string;
    warning?: string;
  }>(),
  {
    prefix: "",
    warning: "此密钥仅显示一次，请立即保存，关闭后无法再次查看。",
  },
);

const emit = defineEmits<{
  (event: "update:modelValue", value: boolean): void;
  (event: "close"): void;
  (event: "closed"): void;
}>();

const secretId = useId();
const secretInputEl = ref<HTMLInputElement | null>(null);
const copied = ref(false);
const copyError = ref("");

let resetTimer: ReturnType<typeof setTimeout> | null = null;

watch(
  () => props.secret,
  () => {
    copied.value = false;
    copyError.value = "";
  },
);

watch(
  () => props.modelValue,
  (open) => {
    if (!open) resetCopyState();
  },
);

onBeforeUnmount(() => {
  if (resetTimer !== null) clearTimeout(resetTimer);
});

function resetCopyState(): void {
  copied.value = false;
  copyError.value = "";
  if (resetTimer !== null) {
    clearTimeout(resetTimer);
    resetTimer = null;
  }
}

function onDialogUpdate(value: boolean): void {
  if (!value) close();
}

function close(): void {
  emit("update:modelValue", false);
  emit("close");
}

function onClosed(): void {
  resetCopyState();
  emit("closed");
}

function onOpened(): void {
  // Put the one-time value in front of the user with the text selected so a
  // manual copy is possible even when the clipboard API is unavailable.
  secretInputEl.value?.focus();
  secretInputEl.value?.select();
}

function onSecretFocus(event: FocusEvent): void {
  const target = event.target;
  if (target instanceof HTMLInputElement) target.select();
}

async function copySecret(): Promise<void> {
  if (!props.secret) return;
  copyError.value = "";

  let ok = false;
  if (navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(props.secret);
      ok = true;
    } catch {
      // Clipboard permissions can reject even when the API exists; the
      // selection fallback below still gives the user a working path.
      ok = false;
    }
  }
  if (!ok) ok = fallbackCopy();

  if (!ok) {
    copied.value = false;
    copyError.value = "复制失败，请选中密钥后手动复制。";
    return;
  }

  copied.value = true;
  if (resetTimer !== null) clearTimeout(resetTimer);
  resetTimer = setTimeout(() => {
    copied.value = false;
    resetTimer = null;
  }, 2000);
}

/** Selection-based fallback for browsers without the async clipboard API. */
function fallbackCopy(): boolean {
  const textarea = document.createElement("textarea");
  textarea.value = props.secret;
  textarea.setAttribute("readonly", "");
  textarea.style.position = "fixed";
  textarea.style.top = "-9999px";
  textarea.style.opacity = "0";
  document.body.appendChild(textarea);
  textarea.select();
  textarea.setSelectionRange(0, textarea.value.length);
  let ok = false;
  try {
    ok = document.execCommand("copy");
  } catch {
    ok = false;
  }
  document.body.removeChild(textarea);
  return ok;
}
</script>

<style scoped>
.secret-body {
  display: grid;
  gap: var(--space-3);
}

.secret-prefix {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: var(--space-2);
  margin: 0;
}

.secret-prefix code {
  padding: 2px 8px;
  border: 1px solid var(--line);
  border-radius: 6px;
  background: color-mix(in srgb, var(--muted) 6%, var(--card));
  font-size: 12px;
}

.field-label {
  color: var(--ink);
  font-size: 12px;
  font-weight: 600;
}

.secret-input {
  width: 100%;
  padding: 9px 12px;
  border: 1px solid var(--line);
  border-radius: 10px;
  background: color-mix(in srgb, var(--muted) 5%, var(--card));
  color: var(--ink);
  font-size: 12px;
  line-height: 1.6;
  overflow-wrap: anywhere;
}

.secret-input:focus-visible {
  outline: 2px solid var(--blue);
  outline-offset: 1px;
}

.warning {
  display: flex;
  align-items: flex-start;
  gap: var(--space-2);
  margin: 0;
  padding: 9px 11px;
  border: 1px solid color-mix(in srgb, var(--amber) 35%, var(--line));
  border-radius: 10px;
  background: color-mix(in srgb, var(--amber) 8%, var(--card));
  color: var(--amber);
  font-size: 12px;
  line-height: 1.5;
}

.copy-error {
  margin: 0;
  color: var(--red);
  font-size: 12px;
  line-height: 1.5;
}
</style>
