<template>
  <div data-testid="device-certificates">
    <div class="tab-sections">
      <BentoCard variant="section" title="设备证书">
        <template #actions>
          <span
            v-if="certificatesReady"
            class="count-chip"
            :aria-label="`证书数量 ${certificates.length}`"
            data-testid="certificates-count"
          >
            共 {{ certificates.length }} 张
          </span>
          <AppButton
            type="button"
            data-testid="download-ca"
            :disabled="caPending"
            @click="downloadCa"
            size="md"
          >
            {{ caPending ? "下载中…" : "下载 CA" }}
          </AppButton>
          <AppButton
            v-if="auth.can('device.certificate.write')"
            ref="headerIssueEl"
            type="button"
            data-testid="open-issue-certificate"
            :disabled="pending || issuanceDisabled"
            @click="openIssue"
            variant="primary" size="md"
          >
            签发证书
          </AppButton>
        </template>

        <p
          v-if="issuanceReason"
          class="disabled-note"
          role="status"
          data-testid="certificate-disabled-reason"
        >
          {{ issuanceReason }}
        </p>

        <div
          v-if="loading"
          class="certificates-skeleton"
          role="status"
          data-testid="certificates-loading"
        >
          <span
            v-for="line in 4"
            :key="line"
            class="skeleton-bar"
            :style="{ width: ['90%', '76%', '84%', '64%'][line - 1] }"
          />
          <span class="sr-only">正在加载证书</span>
        </div>

        <div
          v-else-if="error"
          class="inline-error"
          role="alert"
          data-testid="certificates-error"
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
            v-if="certificates.length === 0"
            class="state-block"
            role="status"
            aria-live="polite"
            data-testid="certificates-empty"
          >
            暂无设备证书
          </p>

          <div v-else class="table-scroll">
            <table class="data-table certificate-table" data-testid="certificate-table">
              <caption class="sr-only">设备证书</caption>
              <thead>
                <tr>
                  <th scope="col">名称</th>
                  <th scope="col">证书 CN</th>
                  <th scope="col">序列号</th>
                  <th scope="col">SHA-256 指纹</th>
                  <th scope="col">有效期</th>
                  <th scope="col">状态</th>
                  <th scope="col">操作</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="certificate in certificates"
                  :key="certificate.id"
                  data-testid="certificate-row"
                >
                  <td class="name-cell">{{ certificate.name }}</td>
                  <td class="mono cn-cell" :title="certificate.subject_cn">
                    {{ certificate.subject_cn }}
                  </td>
                  <td
                    class="mono"
                    :title="certificate.serial"
                    :aria-label="`序列号 ${certificate.serial}`"
                    data-testid="certificate-serial"
                  >
                    {{ shortHex(certificate.serial) }}
                  </td>
                  <td
                    class="mono"
                    :title="certificate.fingerprint_sha256"
                    :aria-label="`SHA-256 指纹 ${certificate.fingerprint_sha256}`"
                    data-testid="certificate-fingerprint"
                  >
                    {{ shortHex(certificate.fingerprint_sha256, 16) }}
                  </td>
                  <td
                    class="muted validity-cell"
                    data-testid="certificate-validity"
                  >
                    {{ formatCertificateTime(certificate.not_before) }}
                    <span aria-hidden="true">→</span>
                    {{ formatCertificateTime(certificate.not_after) }}
                  </td>
                  <td>
                    <span data-testid="certificate-status">
                      <StatusText
                        :label="certificateStatusLabel(certificate.status)"
                        :tone="certificateStatusTone(certificate.status) as any"
                      />
                    </span>
                    <span
                      v-if="deviceAuthWarning"
                      class="device-hint"
                      data-testid="certificate-device-hint"
                    >
                      {{ deviceAuthWarning }}
                    </span>
                  </td>
                  <td>
                    <div
                      v-if="
                        auth.can('device.certificate.write') &&
                        (canRotateCertificate(certificate.status) ||
                          canRevokeCertificate(certificate.status))
                      "
                      class="row-actions"
                    >
                      <AppButton
                        v-if="canRotateCertificate(certificate.status)"
                        type="button"
                        data-testid="rotate-certificate"
                        :disabled="pending || issuanceDisabled"
                        :title="issuanceDisabled ? issuanceReason : undefined"
                        @click="openRotate(certificate)"
                        size="md"
                      >
                        轮换
                      </AppButton>
                      <AppButton
                        v-if="canRevokeCertificate(certificate.status)"
                        type="button"
                        data-testid="revoke-certificate"
                        :disabled="pending"
                        @click="openRevoke(certificate)"
                        variant="danger" size="md"
                      >
                        吊销
                      </AppButton>
                    </div>
                    <span
                      v-else-if="auth.can('device.certificate.write')"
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
      v-model="issueOpen"
      title="签发证书"
      width="480px"
      :close-on-click-modal="false"
      data-testid="certificate-issue-form"
      @closed="resetIssueForm"
    >
      <div class="certificate-form">
        <div class="form-field">
          <label class="control-label" for="certificate-name">名称</label>
          <el-input
            id="certificate-name"
            v-model="issueName"
            maxlength="64"
            placeholder="default"
            data-testid="certificate-name"
          />
        </div>
        <div class="form-field">
          <label class="control-label" for="certificate-validity-days">
            有效期（天）
          </label>
          <el-input-number
            id="certificate-validity-days"
            v-model="issueDays"
            class="days-input"
            :min="1"
            :max="3650"
            :step="1"
            step-strictly
            controls-position="right"
            data-testid="certificate-validity-days"
          />
          <p class="field-hint">1–3650 天，默认 365 天。</p>
        </div>
        <p v-if="formError" class="form-error" role="alert">{{ formError }}</p>
      </div>

      <template #footer>
        <el-button @click="issueOpen = false">取消</el-button>
        <el-button
          type="primary"
          :loading="saving"
          data-testid="save-certificate"
          @click="submitIssue"
        >
          签发
        </el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="rotateOpen"
      title="轮换证书"
      width="480px"
      :close-on-click-modal="false"
      data-testid="certificate-rotate-form"
      @closed="resetRotateForm"
    >
      <div class="certificate-form">
        <p class="rotate-note">
          新证书签发后，旧证书「{{ rotateTarget?.name ?? "" }}」默认继续有效，
          便于设备在重叠窗口内切换。勾选下方选项可同时吊销旧证书。
        </p>
        <div class="form-field">
          <label class="control-label" for="rotate-certificate-name">
            新证书名称
          </label>
          <el-input
            id="rotate-certificate-name"
            v-model="rotateName"
            maxlength="64"
            data-testid="rotate-certificate-name"
          />
        </div>
        <div class="form-field">
          <label class="control-label" for="rotate-certificate-validity-days">
            有效期（天）
          </label>
          <el-input-number
            id="rotate-certificate-validity-days"
            v-model="rotateDays"
            class="days-input"
            :min="1"
            :max="3650"
            :step="1"
            step-strictly
            controls-position="right"
            data-testid="rotate-certificate-validity-days"
          />
        </div>
        <el-checkbox v-model="rotateRevokeOld" data-testid="rotate-revoke-old">
          同时吊销旧证书
        </el-checkbox>
        <p v-if="formError" class="form-error" role="alert">{{ formError }}</p>
      </div>

      <template #footer>
        <el-button @click="rotateOpen = false">取消</el-button>
        <el-button
          type="primary"
          :loading="saving"
          data-testid="save-rotated-certificate"
          @click="submitRotate"
        >
          轮换
        </el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="revokeOpen"
      title="吊销证书"
      width="480px"
      :close-on-click-modal="false"
      data-testid="certificate-revoke-form"
      @closed="resetRevokeForm"
    >
      <div class="certificate-form">
        <p class="revoke-note">
          吊销后使用该证书的设备将无法继续建立新的连接。
        </p>
        <div class="form-field">
          <label class="control-label" for="revoke-reason">
            原因（可选）
          </label>
          <el-input
            id="revoke-reason"
            v-model="revokeReason"
            type="textarea"
            :rows="2"
            maxlength="255"
            show-word-limit
            placeholder="例如：设备已更换"
            data-testid="revoke-reason"
          />
        </div>
        <p v-if="formError" class="form-error" role="alert">{{ formError }}</p>
      </div>

      <template #footer>
        <el-button @click="revokeOpen = false">取消</el-button>
        <el-button
          type="danger"
          :loading="revoking"
          data-testid="confirm-revoke-certificate"
          @click="submitRevoke"
        >
          吊销
        </el-button>
      </template>
    </el-dialog>

    <CertificateIssueDialog
      :model-value="issuedOpen"
      :issued="issued"
      @update:model-value="onIssuedVisibility"
      @closed="onIssuedClosed"
    />
  </div>
</template>

<script setup lang="ts">
import { AppButton } from "../../../components/ui";
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import BentoCard from "../../../components/bento/BentoCard.vue";
import StatusText from "../../../components/common/StatusText.vue";
import { confirmDestructive } from "../../../components/common/confirmAction";
import { useAuthStore } from "../../../stores/auth";
import type {
  Certificate,
  CertificateIssueBody,
  CertificateRotateBody,
  IssuedCertificate,
} from "../../../api/certificates";
import {
  canRevokeCertificate,
  canRotateCertificate,
  certificateStatusLabel,
  certificateStatusTone,
  formatCertificateTime,
} from "../useDeviceDetail";
import CertificateIssueDialog from "./CertificateIssueDialog.vue";

const props = withDefaults(
  defineProps<{
    deviceId: number;
    lifecycleStatus?: string;
    certificates: Certificate[];
    loading?: boolean;
    error?: string;
    pending?: boolean;
  }>(),
  { lifecycleStatus: "active", loading: false, error: "", pending: false },
);

const emit = defineEmits<{
  (
    event: "issue",
    body: CertificateIssueBody,
    done: (error: string, result?: IssuedCertificate) => void,
  ): void;
  (
    event: "rotate",
    certificateId: number,
    body: CertificateRotateBody,
    done: (error: string, result?: IssuedCertificate) => void,
  ): void;
  (
    event: "revoke",
    certificate: Certificate,
    reason: string | undefined,
    done: (error: string) => void,
  ): void;
  (event: "download-ca", done: (error: string, pem?: string) => void): void;
  (event: "retry"): void;
}>();

const headerIssueEl = ref<HTMLButtonElement | null>(null);

const issueOpen = ref(false);
const issueName = ref("default");
const issueDays = ref(365);

const rotateOpen = ref(false);
const rotateTarget = ref<Certificate | null>(null);
const rotateName = ref("");
const rotateDays = ref(365);
const rotateRevokeOld = ref(false);

const revokeOpen = ref(false);
const revokeTarget = ref<Certificate | null>(null);
const revokeReason = ref("");

const issued = ref<IssuedCertificate | null>(null);
const issuedOpen = ref(false);
let issuedTrigger: HTMLElement | null = null;

const formError = ref("");
const actionError = ref("");
const saving = ref(false);
const revoking = ref(false);
const caPending = ref(false);
const auth = useAuthStore();

let disposed = false;

const certificatesReady = computed(
  () => !props.loading && !props.error && props.certificates.length > 0,
);

/** Issuance and rotation are rejected for disabled and retired devices. */
const issuanceReason = computed(() => {
  switch (props.lifecycleStatus) {
    case "pre_registered":
    case "active":
      return "";
    case "disabled":
      return "已停用设备不可签发或轮换证书";
    case "retired":
      return "已退役设备不可签发或轮换证书";
    default:
      return "设备状态未知，暂不可签发或轮换证书";
  }
});

const issuanceDisabled = computed(() => Boolean(issuanceReason.value));

/**
 * Devices that are disabled or retired cannot complete MQTT auth even when a
 * certificate row is still valid; say so on every row without rewriting the
 * certificate's own lifecycle status.
 */
const deviceAuthWarning = computed(() => {
  switch (props.lifecycleStatus) {
    case "disabled":
      return "设备已停用，证书不会被认证";
    case "retired":
      return "设备已退役，证书不会被认证";
    default:
      return "";
  }
});

watch(
  () => props.deviceId,
  () => resetLocalState(),
);

onBeforeUnmount(() => {
  disposed = true;
  // Drop the one-time material if the page unmounts while it is on screen.
  issued.value = null;
  issuedOpen.value = false;
  issuedTrigger = null;
});

function resetLocalState(): void {
  issueOpen.value = false;
  rotateOpen.value = false;
  revokeOpen.value = false;
  issuedOpen.value = false;
  issued.value = null;
  issuedTrigger = null;
  rotateTarget.value = null;
  revokeTarget.value = null;
  revokeReason.value = "";
  formError.value = "";
  actionError.value = "";
  saving.value = false;
  revoking.value = false;
  caPending.value = false;
}

function rememberTrigger(): void {
  const active = document.activeElement;
  issuedTrigger = active instanceof HTMLElement ? active : headerIssueEl.value;
}

function shortHex(value: string, length = 12): string {
  return value.length > length ? `${value.slice(0, length)}…` : value;
}

function openIssue(): void {
  if (issuanceDisabled.value || props.pending) return;
  rememberTrigger();
  issueName.value = "default";
  issueDays.value = 365;
  formError.value = "";
  actionError.value = "";
  issueOpen.value = true;
}

function resetIssueForm(): void {
  issueName.value = "default";
  issueDays.value = 365;
  formError.value = "";
  saving.value = false;
}

function validateName(value: string): string | null {
  const trimmed = value.trim();
  if (!trimmed) return "请输入证书名称";
  if (trimmed.length > 64) return "证书名称不能超过 64 个字符";
  return null;
}

function validateDays(value: number): string | null {
  if (!Number.isInteger(value) || value < 1 || value > 3650) {
    return "有效期天数必须在 1 到 3650 之间";
  }
  return null;
}

function submitIssue(): void {
  if (saving.value || props.pending || issuanceDisabled.value) return;
  const nameError = validateName(issueName.value);
  const daysError = validateDays(issueDays.value);
  if (nameError || daysError) {
    formError.value = nameError ?? daysError ?? "";
    return;
  }
  formError.value = "";
  saving.value = true;
  const submitDeviceId = props.deviceId;
  emit(
    "issue",
    {
      name: issueName.value.trim(),
      validity_days: issueDays.value,
    },
    (error: string, result?: IssuedCertificate) => {
      if (disposed || props.deviceId !== submitDeviceId) return;
      saving.value = false;
      if (error) {
        formError.value = error;
        return;
      }
      // An aborted attempt settles with no error and no result; say nothing.
      if (!result) return;
      if (!result.certificate_pem || !result.private_key_pem) {
        formError.value = "签发失败：未返回证书或私钥";
        return;
      }
      issueOpen.value = false;
      issued.value = result;
      issuedOpen.value = true;
    },
  );
}

function openRotate(certificate: Certificate): void {
  if (props.pending || issuanceDisabled.value) return;
  rememberTrigger();
  rotateTarget.value = certificate;
  rotateName.value = certificate.name;
  rotateDays.value = 365;
  rotateRevokeOld.value = false;
  formError.value = "";
  actionError.value = "";
  rotateOpen.value = true;
}

function resetRotateForm(): void {
  rotateTarget.value = null;
  rotateName.value = "";
  rotateDays.value = 365;
  rotateRevokeOld.value = false;
  formError.value = "";
  saving.value = false;
}

function submitRotate(): void {
  const target = rotateTarget.value;
  if (!target || saving.value || props.pending) return;
  const nameError = validateName(rotateName.value);
  const daysError = validateDays(rotateDays.value);
  if (nameError || daysError) {
    formError.value = nameError ?? daysError ?? "";
    return;
  }
  formError.value = "";
  saving.value = true;
  const submitDeviceId = props.deviceId;
  emit(
    "rotate",
    target.id,
    {
      name: rotateName.value.trim(),
      validity_days: rotateDays.value,
      revoke_old: rotateRevokeOld.value,
    },
    (error: string, result?: IssuedCertificate) => {
      if (disposed || props.deviceId !== submitDeviceId) return;
      saving.value = false;
      if (error) {
        formError.value = error;
        return;
      }
      if (!result) return;
      if (!result.certificate_pem || !result.private_key_pem) {
        formError.value = "轮换失败：未返回证书或私钥";
        return;
      }
      rotateOpen.value = false;
      issued.value = result;
      issuedOpen.value = true;
    },
  );
}

function openRevoke(certificate: Certificate): void {
  if (props.pending) return;
  revokeTarget.value = certificate;
  revokeReason.value = "";
  formError.value = "";
  actionError.value = "";
  revokeOpen.value = true;
}

function resetRevokeForm(): void {
  revokeTarget.value = null;
  revokeReason.value = "";
  formError.value = "";
  revoking.value = false;
}

async function submitRevoke(): Promise<void> {
  const target = revokeTarget.value;
  if (!target || revoking.value || props.pending) return;
  const reason = revokeReason.value.trim();
  if (reason.length > 255) {
    formError.value = "吊销原因不能超过 255 个字符";
    return;
  }
  formError.value = "";
  const revokeDeviceId = props.deviceId;
  const confirmed = await confirmDestructive(
    `确定吊销证书「${target.name}」？使用该证书的设备将无法继续建立新的连接。`,
    "吊销证书",
    {
      confirmButtonText: "吊销",
      cancelButtonText: "关闭",
    },
  );
  if (!confirmed) return;
  // The confirmation is async; the device may have changed while it was open.
  if (disposed || props.deviceId !== revokeDeviceId) return;
  revoking.value = true;
  emit("revoke", target, reason || undefined, (error: string) => {
    if (disposed || props.deviceId !== revokeDeviceId) return;
    revoking.value = false;
    if (error) {
      formError.value = error;
      return;
    }
    revokeOpen.value = false;
    revokeReason.value = "";
  });
}

function onIssuedVisibility(value: boolean): void {
  if (value) return;
  // Drop the PEM as soon as the close starts, before the leave transition.
  issued.value = null;
  issuedOpen.value = false;
}

function onIssuedClosed(): void {
  issued.value = null;
  issuedOpen.value = false;
  const trigger = issuedTrigger?.isConnected
    ? issuedTrigger
    : headerIssueEl.value;
  issuedTrigger = null;
  void nextTick(() => trigger?.focus());
}

function downloadCa(): void {
  if (caPending.value) return;
  const downloadDeviceId = props.deviceId;
  caPending.value = true;
  actionError.value = "";
  emit("download-ca", (error: string, pem?: string) => {
    if (disposed || props.deviceId !== downloadDeviceId) return;
    caPending.value = false;
    if (error) {
      actionError.value = error;
      return;
    }
    if (!pem) {
      actionError.value = "下载失败：未收到 CA 证书";
      return;
    }
    const blob = new Blob([pem], { type: "application/x-pem-file" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "ca.crt";
    anchor.style.display = "none";
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    setTimeout(() => URL.revokeObjectURL(url), 0);
  });
}
</script>

<style scoped>
.tab-sections {
  display: grid;
  gap: var(--space-4);
}

.certificates-skeleton {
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

.count-chip {
  padding: 2px 8px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--surface-muted);
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: var(--text-xs);
}

.table-scroll {
  overflow-x: auto;
}

.certificate-table {
  min-width: 1040px;
}

.certificate-table td {
  height: auto;
  padding: 9px 14px;
  vertical-align: top;
}

.name-cell {
  color: var(--ink);
  font-weight: 600;
  white-space: nowrap;
}

.cn-cell {
  max-width: 220px;
  overflow-wrap: anywhere;
}

.validity-cell {
  white-space: nowrap;
}

.device-hint {
  display: block;
  margin-top: 4px;
  color: var(--amber);
  font-size: 12px;
  line-height: 1.4;
  white-space: normal;
}

.certificate-form {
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

.field-hint {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
}

.days-input {
  width: 100%;
}

.rotate-note,
.revoke-note {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.55;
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
