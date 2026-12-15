<template>
  <div data-testid="device-credentials">
    <div class="tab-sections">
      <BentoCard variant="section" title="设备凭据">
        <template v-if="auth.can('device.credential.write')" #actions>
          <AppButton
            type="button"
            data-testid="open-create-credential"
            :disabled="pending || issuanceDisabled"
            @click="openCreate"
            variant="primary" size="md"
          >
            签发凭据
          </AppButton>
        </template>

        <p
          v-if="issuanceReason"
          class="disabled-note"
          role="status"
          data-testid="credential-disabled-reason"
        >
          {{ issuanceReason }}
        </p>

        <div
          v-if="loading"
          class="credentials-skeleton"
          role="status"
          data-testid="credentials-loading"
        >
          <span
            v-for="line in 4"
            :key="line"
            class="skeleton-bar"
            :style="{ width: ['90%', '76%', '84%', '64%'][line - 1] }"
          />
          <span class="sr-only">正在加载凭据</span>
        </div>

        <div
          v-else-if="error"
          class="inline-error"
          role="alert"
          data-testid="credentials-error"
        >
          <span>{{ error }}</span>
          <AppButton type="button" @click="$emit('retry')" size="md">
            重试
          </AppButton>
        </div>

        <template v-else>
          <div v-if="actionError" class="inline-error" role="alert">
            <span>{{ actionError }}</span>
          </div>

          <p
            v-if="credentials.length === 0"
            class="state-block"
            role="status"
            aria-live="polite"
            data-testid="credentials-empty"
          >
            暂无凭据
          </p>

          <div v-else class="table-scroll">
            <table class="data-table credential-table" data-testid="credential-table">
              <caption class="sr-only">设备凭据</caption>
              <thead>
                <tr>
                  <th scope="col">名称</th>
                  <th scope="col">类型</th>
                  <th scope="col">状态</th>
                  <th scope="col">过期时间</th>
                  <th scope="col">最后使用</th>
                  <th scope="col">创建时间</th>
                  <th scope="col">操作</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="credential in credentials"
                  :key="credential.id"
                  data-testid="credential-row"
                >
                  <td class="name-cell">{{ credential.name }}</td>
                  <td class="mono">{{ credential.type }}</td>
                  <td>
                    <span data-testid="credential-status">
                      <StatusText
                        :label="credentialStatusLabel(credential)"
                        :tone="credentialStatusTone(credential) as any"
                      />
                    </span>
                  </td>
                  <td class="muted">
                    {{
                      credential.expires_at
                        ? formatReadingTime(credential.expires_at)
                        : "永不过期"
                    }}
                  </td>
                  <td class="muted">
                    {{
                      credential.last_used_at
                        ? formatReadingTime(credential.last_used_at)
                        : "—"
                    }}
                  </td>
                  <td class="muted">
                    {{ formatReadingTime(credential.created_at) }}
                  </td>
                  <td>
                    <AppButton
                      v-if="
                        auth.can('device.credential.write') &&
                        !credential.revoked
                      "
                      type="button"
                      data-testid="revoke-credential"
                      :disabled="revokingId !== null || pending"
                      @click="confirmRevoke(credential)"
                      variant="danger" size="md"
                    >
                      撤销
                    </AppButton>
                    <span
                      v-else-if="auth.can('device.credential.write')"
                      class="muted"
                      >—</span
                    >
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </template>
      </BentoCard>
    </div>

    <el-dialog
      v-model="createOpen"
      title="签发凭据"
      width="480px"
      :close-on-click-modal="false"
      data-testid="credential-create-dialog"
    >
      <div class="credential-form">
        <div class="form-field">
          <label class="control-label" for="credential-name">名称</label>
          <el-input
            id="credential-name"
            v-model="name"
            placeholder="名称"
            data-testid="credential-name"
          />
        </div>
        <div class="form-field">
          <label class="control-label" for="credential-expires-at">
            过期时间（可选）
          </label>
          <el-date-picker
            id="credential-expires-at"
            v-model="expiresAt"
            class="expires-picker"
            type="datetime"
            placeholder="留空表示永不过期"
            value-format="YYYY-MM-DDTHH:mm:ssZ"
            data-testid="credential-expires-at"
          />
        </div>
        <p v-if="formError" class="form-error" role="alert">
          {{ formError }}
        </p>
      </div>

      <template #footer>
        <el-button @click="createOpen = false">取消</el-button>
        <el-button
          type="primary"
          :loading="saving"
          data-testid="save-credential"
          @click="submit"
        >
          签发
        </el-button>
      </template>
    </el-dialog>

    <el-dialog
      :model-value="secretOpen"
      title="凭据已签发"
      width="480px"
      :close-on-click-modal="false"
      :show-close="false"
      destroy-on-close
      data-testid="credential-secret-modal"
      @update:model-value="onSecretVisibility"
      @closed="clearSecret"
    >
      <div class="secret-body">
        <p
          class="secret-warning"
          role="alert"
          data-testid="credential-secret-warning"
        >
          凭据密钥仅显示一次，请立即保存。关闭后将无法再次查看。
        </p>
        <div class="secret-row">
          <code
            ref="secretEl"
            class="secret-value mono"
            data-testid="credential-secret"
            >{{ secret }}</code
          >
          <AppButton
            type="button"
            data-testid="copy-secret"
            @click="copySecret"
            size="md"
          >
            {{ copied ? "已复制" : "复制" }}
          </AppButton>
        </div>
        <p v-if="copyError" class="form-error" role="alert">{{ copyError }}</p>
      </div>

      <template #footer>
        <el-button type="primary" data-testid="secret-saved" @click="closeSecret">
          我已保存
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { AppButton } from "../../../components/ui";
import { computed, onBeforeUnmount, ref, watch } from "vue";
import BentoCard from "../../../components/bento/BentoCard.vue";
import StatusText from "../../../components/common/StatusText.vue";
import { confirmDestructive } from "../../../components/common/confirmAction";
import { useAuthStore } from "../../../stores/auth";
import type {
  CreatedCredential,
  Credential,
  CredentialCreateBody,
} from "../../../api/d2";
import {
  credentialStatusLabel,
  credentialStatusTone,
  formatReadingTime,
} from "../useDeviceDetail";

const props = withDefaults(
  defineProps<{
    deviceId: number;
    lifecycleStatus?: string;
    credentials: Credential[];
    loading?: boolean;
    error?: string;
    pending?: boolean;
  }>(),
  { lifecycleStatus: "active", loading: false, error: "", pending: false },
);

const emit = defineEmits<{
  (
    event: "create",
    body: CredentialCreateBody,
    done: (error: string, result?: CreatedCredential) => void,
  ): void;
  (event: "revoke", credential: Credential, done: (error: string) => void): void;
  (event: "retry"): void;
}>();

const createOpen = ref(false);
const name = ref("default");
const expiresAt = ref<string | null>("");
const formError = ref("");
const saving = ref(false);
const actionError = ref("");
const revokingId = ref<number | null>(null);
const auth = useAuthStore();

/** Issuance is rejected for disabled and retired devices. */
const issuanceReason = computed(() => {
  switch (props.lifecycleStatus) {
    case "pre_registered":
    case "active":
      return "";
    case "disabled":
      return "已停用设备不可签发凭据";
    case "retired":
      return "已退役设备不可签发凭据";
    default:
      return "设备状态未知，暂不可签发凭据";
  }
});

const issuanceDisabled = computed(() => Boolean(issuanceReason.value));

/**
 * The plaintext secret lives only in this ref until the modal closes. It is
 * never placed in Pinia or browser storage, never logged, and never rendered
 * in the credential list.
 */
const secret = ref("");
const secretOpen = ref(false);
const copied = ref(false);
const copyError = ref("");
const secretEl = ref<HTMLElement | null>(null);
let copyTimer: ReturnType<typeof setTimeout> | null = null;
/** Ignore late callbacks once this component no longer exists. */
let disposed = false;

watch(
  () => props.deviceId,
  () => resetLocalState(),
);

onBeforeUnmount(() => {
  disposed = true;
  if (copyTimer !== null) clearTimeout(copyTimer);
});

function resetLocalState(): void {
  createOpen.value = false;
  secretOpen.value = false;
  secret.value = "";
  copied.value = false;
  copyError.value = "";
  formError.value = "";
  actionError.value = "";
  saving.value = false;
  revokingId.value = null;
}

function openCreate(): void {
  if (issuanceDisabled.value || props.pending) return;
  name.value = "default";
  expiresAt.value = "";
  formError.value = "";
  actionError.value = "";
  createOpen.value = true;
}

function submit(): void {
  if (saving.value || props.pending || issuanceDisabled.value) return;
  const trimmed = name.value.trim();
  if (!trimmed) {
    formError.value = "请输入凭据名称";
    return;
  }
  formError.value = "";
  saving.value = true;
  // Bind this attempt to the device it was started for: a late callback after
  // a param-only navigation must never open device A's secret on device B.
  const submitDeviceId = props.deviceId;
  emit(
    "create",
    {
      name: trimmed,
      expires_at: expiresAt.value ? expiresAt.value : null,
    },
    (error: string, result?: CreatedCredential) => {
      if (disposed || props.deviceId !== submitDeviceId) return;
      saving.value = false;
      if (error) {
        formError.value = error;
        return;
      }
      // An aborted attempt settles with no error and no result; say nothing.
      if (!result) return;
      if (!result.secret) {
        formError.value = "签发失败：未返回凭据密钥";
        return;
      }
      createOpen.value = false;
      copied.value = false;
      copyError.value = "";
      secret.value = result.secret;
      secretOpen.value = true;
    },
  );
}

function onSecretVisibility(value: boolean): void {
  if (value) return;
  closeSecret();
}

function closeSecret(): void {
  secretOpen.value = false;
  clearSecret();
}

/** Dropping the ref is what makes the secret unrecoverable from the page. */
function clearSecret(): void {
  secret.value = "";
  copied.value = false;
  copyError.value = "";
  if (copyTimer !== null) {
    clearTimeout(copyTimer);
    copyTimer = null;
  }
}

async function copySecret(): Promise<void> {
  if (!secret.value) return;
  copyError.value = "";
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(secret.value);
      if (disposed) return;
      markCopied();
      return;
    }
  } catch {
    // Clipboard API missing or permission denied: fall through to selection.
  }
  if (disposed || !secret.value) return;
  selectSecret();
  try {
    if (document.execCommand("copy")) {
      markCopied();
      return;
    }
  } catch {
    // Older engines can refuse execCommand; keep the selection visible.
  }
  copyError.value = "已选中，请按 Ctrl+C 复制";
}

function selectSecret(): void {
  if (!secretEl.value) return;
  const selection = window.getSelection();
  if (!selection) return;
  const range = document.createRange();
  range.selectNodeContents(secretEl.value);
  selection.removeAllRanges();
  selection.addRange(range);
}

function markCopied(): void {
  copied.value = true;
  if (copyTimer !== null) clearTimeout(copyTimer);
  copyTimer = setTimeout(() => {
    copied.value = false;
    copyTimer = null;
  }, 2000);
}

async function confirmRevoke(credential: Credential): Promise<void> {
  if (revokingId.value !== null) return;
  const revokeDeviceId = props.deviceId;
  const confirmed = await confirmDestructive(
    `确定撤销凭据「${credential.name}」？使用该密钥的设备将无法继续认证。`,
    "撤销凭据",
    {
      confirmButtonText: "撤销",
      cancelButtonText: "关闭",
    },
  );
  if (!confirmed) return;
  // The confirmation is async; the device may have changed while it was open.
  if (disposed || props.deviceId !== revokeDeviceId) return;
  revokingId.value = credential.id;
  actionError.value = "";
  emit("revoke", credential, (error: string) => {
    if (disposed || props.deviceId !== revokeDeviceId) return;
    revokingId.value = null;
    if (error) actionError.value = error;
  });
}
</script>

<style scoped>
.tab-sections {
  display: grid;
  gap: var(--space-4);
}

.credentials-skeleton {
  display: grid;
  gap: 10px;
  padding: 4px 0;
}

.skeleton-bar {
  display: block;
  height: 14px;
  border-radius: 7px;
  background: var(--surface-muted);
}

.state-block {
  margin: 0;
  padding: 26px 0;
  color: var(--muted);
  font-size: 12px;
  text-align: center;
}

.inline-error {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-bottom: 12px;
  padding: 10px 12px;
  border: 1px solid color-mix(in srgb, var(--red) 25%, var(--line));
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--red) 5%, var(--card));
  color: var(--red);
  font-size: 12px;
  line-height: 1.5;
}

.disabled-note {
  margin: 0 0 12px;
  padding: 9px 12px;
  border: 1px solid color-mix(in srgb, var(--amber) 32%, var(--line));
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--amber) 7%, var(--card));
  color: var(--amber);
  font-size: 12px;
  font-weight: 600;
  line-height: 1.5;
}

.table-scroll {
  overflow-x: auto;
}

.credential-table {
  min-width: 780px;
}

.credential-table td {
  height: auto;
  padding: 9px 14px;
  vertical-align: top;
}

.name-cell {
  color: var(--ink);
  font-weight: 600;
  white-space: nowrap;
}

.credential-form {
  display: grid;
  gap: 12px;
}

.form-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.control-label {
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
}

.expires-picker {
  width: 100%;
}

.form-error {
  margin: 0;
  padding: 8px 11px;
  border: 1px solid color-mix(in srgb, var(--red) 25%, var(--line));
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--red) 5%, var(--card));
  color: var(--red);
  font-size: 12px;
  line-height: 1.5;
}

.secret-body {
  display: grid;
  gap: 12px;
}

.secret-warning {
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

.secret-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.secret-value {
  flex: 1 1 240px;
  min-width: 0;
  padding: 9px 11px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--surface-muted);
  color: var(--ink);
  font-size: 12px;
  overflow-wrap: anywhere;
  user-select: all;
}

.mono {
  font-family: var(--font-mono);
}

.muted {
  color: var(--muted);
  white-space: nowrap;
}

.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  white-space: nowrap;
  border: 0;
  clip: rect(0 0 0 0);
  clip-path: inset(50%);
}
</style>
