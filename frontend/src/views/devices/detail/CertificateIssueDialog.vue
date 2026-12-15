<template>
  <el-dialog
    :model-value="modelValue"
    title="证书已签发"
    width="640px"
    :close-on-click-modal="false"
    :show-close="false"
    destroy-on-close
    data-testid="certificate-issued-dialog"
    @update:model-value="onDialogUpdate"
    @opened="onOpened"
    @closed="onClosed"
  >
    <div v-if="issued" class="issued-body">
      <p
        class="issued-warning"
        role="alert"
        data-testid="issued-private-key-warning"
      >
        私钥仅显示一次，请立即保存。关闭后将无法再次查看。
      </p>

      <section class="pem-section">
        <div class="pem-head">
          <h3 class="pem-title">证书 PEM</h3>
          <AppButton
            type="button"
            data-testid="copy-certificate-pem"
            @click="copy(issued.certificate_pem, 'certificate')"
            size="md"
          >
            {{ copiedField === "certificate" ? "已复制" : "复制证书" }}
          </AppButton>
        </div>
        <pre
          class="pem-block mono"
          tabindex="0"
          aria-label="证书 PEM，只读"
          data-testid="issued-certificate-pem"
          >{{ issued.certificate_pem }}</pre
        >
      </section>

      <section class="pem-section">
        <div class="pem-head">
          <h3 class="pem-title">私钥 PEM</h3>
          <AppButton
            type="button"
            data-testid="copy-private-key-pem"
            @click="copy(issued.private_key_pem, 'privateKey')"
            variant="danger" size="md"
          >
            {{ copiedField === "privateKey" ? "已复制" : "复制私钥" }}
          </AppButton>
        </div>
        <pre
          class="pem-block mono private-key"
          tabindex="0"
          aria-label="私钥 PEM，只读"
          data-testid="issued-private-key-pem"
          >{{ issued.private_key_pem }}</pre
        >
      </section>

      <p v-if="copyError" class="copy-error" role="alert">{{ copyError }}</p>
    </div>

    <template #footer>
      <el-button
        id="certificate-saved-button"
        type="primary"
        data-testid="certificate-saved"
        @click="close"
      >
        我已保存
      </el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { AppButton } from "../../../components/ui";
import { onBeforeUnmount, ref } from "vue";
import type { IssuedCertificate } from "../../../api/certificates";

/**
 * One-time display for an issued certificate and its private key.
 *
 * Both PEMs come from the single create/rotate response and live only in the
 * parent's `issued` prop; this component never copies them into storage or
 * logs them. The parent drops `issued` when the dialog closes, on a device
 * change, or on unmount, which removes the key material from the page.
 */
const props = defineProps<{
  modelValue: boolean;
  issued: IssuedCertificate | null;
}>();

const emit = defineEmits<{
  (event: "update:modelValue", value: boolean): void;
  (event: "closed"): void;
}>();

const copiedField = ref<"certificate" | "privateKey" | null>(null);
const copyError = ref("");
let copyTimer: ReturnType<typeof setTimeout> | null = null;

onBeforeUnmount(() => {
  if (copyTimer !== null) clearTimeout(copyTimer);
  copiedField.value = null;
  copyError.value = "";
});

function onDialogUpdate(value: boolean): void {
  if (!value) close();
}

function close(): void {
  emit("update:modelValue", false);
}

function onOpened(): void {
  // The focus trap inside the dialog already handles Tab; move initial focus
  // to the acknowledgement button so keyboard users are not left on the body.
  document.getElementById("certificate-saved-button")?.focus();
}

function onClosed(): void {
  copiedField.value = null;
  copyError.value = "";
  if (copyTimer !== null) {
    clearTimeout(copyTimer);
    copyTimer = null;
  }
  emit("closed");
}

async function copy(
  text: string,
  field: "certificate" | "privateKey",
): Promise<void> {
  if (!text) return;
  copyError.value = "";
  let ok = false;
  if (navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text);
      ok = true;
    } catch {
      // Permission denied or insecure context: fall through to selection copy.
      ok = false;
    }
  }
  if (!ok) ok = fallbackCopy(text);
  if (!ok) {
    copyError.value = "复制失败，请选中内容后手动复制。";
    return;
  }
  copiedField.value = field;
  if (copyTimer !== null) clearTimeout(copyTimer);
  copyTimer = setTimeout(() => {
    copiedField.value = null;
    copyTimer = null;
  }, 2000);
}

function fallbackCopy(text: string): boolean {
  const textarea = document.createElement("textarea");
  textarea.value = text;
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
.issued-body {
  display: grid;
  gap: 14px;
}

.issued-warning {
  margin: 0;
  padding: 9px 11px;
  border: 1px solid color-mix(in srgb, var(--amber) 32%, var(--line));
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--amber) 7%, var(--card));
  color: var(--amber);
  font-size: 12px;
  font-weight: 600;
  line-height: 1.55;
}

.pem-section {
  display: grid;
  gap: 6px;
}

.pem-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.pem-title {
  margin: 0;
  color: var(--ink);
  font-size: 12px;
  font-weight: 600;
}

.pem-block {
  max-height: 190px;
  margin: 0;
  padding: 10px 12px;
  overflow: auto;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--surface-muted);
  color: var(--ink);
  font-size: 12px;
  line-height: 1.5;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
  user-select: all;
}

.pem-block:focus-visible {
  outline: 2px solid var(--blue);
  outline-offset: 1px;
}

.private-key {
  border-color: color-mix(in srgb, var(--amber) 30%, var(--line));
}

.copy-error {
  margin: 0;
  color: var(--red);
  font-size: 12px;
  line-height: 1.5;
}

.mono {
  font-family: var(--font-mono);
}
</style>
