<template>
  <div data-testid="ota-packages">
    <p v-if="actionMessage" class="action-banner is-success" role="status">
      {{ actionMessage }}
    </p>
    <p v-if="actionError" class="action-banner" role="alert">
      {{ actionError }}
    </p>

    <ListSurface>
      <template #toolbar>
        <span class="toolbar-count">共 {{ total }} 个升级包</span>
        <AppButton
          type="button"
          data-testid="ota-download-public-key"
          :disabled="publicKeyPending"
          @click="downloadPublicKey"
          size="sm"
        >
          {{ publicKeyPending ? "下载中…" : "下载公钥" }}
        </AppButton>
        <AppButton
          v-if="auth.can('device.ota.write')"
          type="button"
          data-testid="ota-open-upload"
          @click="openUpload"
          variant="primary" size="sm"
        >
          上传升级包
        </AppButton>
      </template>

      <div v-if="loading" class="table-state" role="status">正在加载升级包…</div>
      <p v-else-if="error" class="table-error" role="alert">
        <span>{{ error }}</span>
        <AppButton type="button" @click="loadPackages(true)" size="sm">重试</AppButton>
      </p>
      <EmptyState
        v-else-if="packages.length === 0"
        title="暂无升级包"
        description="上传签名升级包后即可创建升级任务。"
      />

      <div v-else class="table-scroll">
        <table class="data-table">
          <caption class="sr-only">升级包列表</caption>
          <thead>
            <tr>
              <th scope="col">名称</th>
              <th scope="col">版本</th>
              <th scope="col">大小</th>
              <th scope="col">SHA-256</th>
              <th scope="col">签名</th>
              <th scope="col">文件名</th>
              <th scope="col">创建时间</th>
              <th scope="col">状态</th>
              <th scope="col">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="pkg in packages" :key="pkg.id" data-testid="ota-package-row">
              <td class="name-cell" data-testid="ota-package-name">
                {{ pkg.name }}
                <button
                  type="button"
                  class="id-chip"
                  :aria-label="`复制升级包 ID ${pkg.id}`"
                  :title="`升级包 ID ${pkg.id}`"
                  data-testid="ota-package-copy-id"
                  @click="copyId(pkg.id)"
                >
                  #{{ pkg.id }}
                </button>
              </td>
              <td class="mono" data-testid="ota-package-version">{{ pkg.version }}</td>
              <td class="muted" data-testid="ota-package-size">
                {{ formatOtaBytes(pkg.size_bytes) }}
              </td>
              <td
                class="mono"
                :title="pkg.sha256"
                :aria-label="`SHA-256 ${pkg.sha256}`"
                data-testid="ota-package-sha"
              >
                {{ shortHex(pkg.sha256) }}
              </td>
              <td
                class="mono"
                :title="pkg.signature"
                :aria-label="`签名 ${pkg.signature}`"
                data-testid="ota-package-signature"
              >
                {{ shortHex(pkg.signature) }}
              </td>
              <td class="file-cell" data-testid="ota-package-file">{{ pkg.file_name }}</td>
              <td class="muted" data-testid="ota-package-created">
                {{ formatOtaTime(pkg.created_at) }}
              </td>
              <td>
                <StatusText
                  :label="pkg.status === 'ready' ? '就绪' : pkg.status"
                  :tone="pkg.status === 'ready' ? 'online' : 'neutral'"
                />
              </td>
              <td class="actions-cell">
                <AppButton
                  v-if="auth.can('device.ota.write')"
                  type="button"
                  :disabled="deletingId !== null"
                  :aria-label="`删除 ${pkg.name} ${pkg.version}`"
                  data-testid="ota-package-delete"
                  @click="removePackage(pkg)"
                  variant="danger" size="sm"
                >
                  {{ deletingId === pkg.id ? "删除中…" : "删除" }}
                </AppButton>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div v-if="!loading && !error && packages.length < total" class="load-more-row">
        <AppButton
          type="button"
          :disabled="loadingMore"
          data-testid="ota-packages-load-more"
          @click="loadMore"
          size="sm"
        >
          {{ loadingMore ? "加载中…" : `加载更多（${packages.length}/${total}）` }}
        </AppButton>
      </div>
    </ListSurface>

    <el-dialog
      v-model="uploadOpen"
      title="上传升级包"
      width="560px"
      :close-on-click-modal="false"
      :before-close="beforeUploadClose"
      data-testid="ota-upload-dialog"
      @closed="resetUpload"
    >
      <div class="ota-form">
        <div class="form-field">
          <label class="control-label" for="ota-upload-name">名称</label>
          <el-input
            id="ota-upload-name"
            v-model="uploadName"
            maxlength="128"
            placeholder="升级包名称"
            :disabled="Boolean(uploadSessionId) || uploading"
            data-testid="ota-upload-name"
          />
        </div>
        <div class="form-field">
          <label class="control-label" for="ota-upload-version">版本</label>
          <el-input
            id="ota-upload-version"
            v-model="uploadVersion"
            maxlength="64"
            placeholder="版本，例如 1.2.0"
            :disabled="Boolean(uploadSessionId) || uploading"
            data-testid="ota-upload-version"
          />
        </div>
        <div class="form-field">
          <label class="control-label" for="ota-upload-file">
            升级包文件
          </label>
          <input
            id="ota-upload-file"
            ref="fileInputEl"
            type="file"
            class="file-input"
            :disabled="Boolean(uploadSessionId) || uploading"
            data-testid="ota-upload-file"
            @change="onFileChange"
          />
          <p class="field-hint">
            支持 .bin、.zip 或任意文件；最大
            {{ formatOtaBytes(maxBytes) }}（{{ maxBytes }} 字节）。
          </p>
          <p v-if="uploadFile" class="field-hint" data-testid="ota-upload-file-info">
            {{ uploadFile.name }} · {{ formatOtaBytes(uploadFile.size) }}
          </p>
        </div>

        <p
          v-if="uploadSessionId && uploadFile"
          class="field-hint"
          data-testid="ota-upload-offset"
        >
          服务端已持久化 {{ formatOtaBytes(uploadOffset) }} /
          {{ formatOtaBytes(uploadFile.size) }}（{{ uploadPercent }}%）。
          失败后可从此偏移续传，无需重传已完成部分。
        </p>

        <div
          v-if="uploading || uploadPhase === 'failed'"
          class="progress-row"
          role="progressbar"
          :aria-valuenow="uploadProgress"
          aria-valuemin="0"
          aria-valuemax="100"
          data-testid="ota-upload-progress"
        >
          <div class="progress-track">
            <div
              class="progress-fill"
              :style="{ width: `${uploadProgress}%` }"
            />
          </div>
          <span class="progress-text">
            {{ uploadStage }} {{ uploadProgress }}%
          </span>
        </div>

        <p v-if="uploadError" class="form-error" role="alert" data-testid="ota-upload-error">
          {{ uploadError }}
        </p>
      </div>

      <template #footer>
        <el-button
          :disabled="cancelPending"
          data-testid="ota-upload-close"
          @click="closeUpload"
        >
          关闭
        </el-button>
        <el-button
          v-if="uploadSessionId"
          :disabled="cancelPending"
          data-testid="ota-upload-cancel"
          @click="cancelUpload"
        >
          取消上传
        </el-button>
        <el-button
          type="primary"
          :loading="uploading"
          :disabled="cancelPending"
          data-testid="ota-upload-submit"
          @click="submitUpload"
        >
          {{ uploadPrimaryLabel }}
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { AppButton } from "../../../components/ui";
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import ListSurface from "../../../components/common/ListSurface.vue";
import EmptyState from "../../../components/common/EmptyState.vue";
import StatusText from "../../../components/common/StatusText.vue";
import { confirmDestructive } from "../../../components/common/confirmAction";
import { useAuthStore } from "../../../stores/auth";
import {
  OTA_MAX_BYTES,
  otaApi,
  type Package,
} from "../../../api/ota";
import {
  apiErrorDetails,
  apiErrorStatus,
  errorMessage,
  isAbortError,
} from "../../../api/errors";
import {
  formatOtaBytes,
  formatOtaTime,
  shortHex,
} from "./presentation";

const PAGE_SIZE = 50;
const DEFAULT_CHUNK_BYTES = 8 * 1024 * 1024;

const packages = ref<Package[]>([]);
const total = ref(0);
const loading = ref(true);
const auth = useAuthStore();
const loadingMore = ref(false);
const error = ref("");
const actionMessage = ref("");
const actionError = ref("");
const deletingId = ref<number | null>(null);
const publicKeyPending = ref(false);
const maxBytes = ref(OTA_MAX_BYTES);

const uploadOpen = ref(false);
const uploadName = ref("");
const uploadVersion = ref("");
const uploadFile = ref<File | null>(null);
const uploading = ref(false);
const uploadOffset = ref(0);
const uploadStage = ref("");
const uploadError = ref("");
const uploadSessionId = ref<string | null>(null);
const uploadChunkSize = ref(DEFAULT_CHUNK_BYTES);
const uploadPhase = ref<"idle" | "uploading" | "failed">("idle");
const cancelPending = ref(false);
const fileInputEl = ref<HTMLInputElement | null>(null);

const uploadProgress = computed(() => {
  const size = uploadFile.value?.size ?? 0;
  if (size <= 0) return 0;
  return Math.min(100, Math.round((uploadOffset.value / size) * 100));
});
const uploadPercent = uploadProgress;
const uploadPrimaryLabel = computed(() => {
  if (uploading.value) return "上传中…";
  if (!uploadSessionId.value) return "上传";
  if (uploadFile.value && uploadOffset.value >= uploadFile.value.size) {
    return "重试完成";
  }
  return "重试续传";
});

let listController: AbortController | null = null;
let uploadAbort: AbortController | null = null;
let disposed = false;

async function loadPackages(reset = true): Promise<void> {
  if (!reset && (loading.value || loadingMore.value)) return;
  listController?.abort();
  const controller = new AbortController();
  listController = controller;
  if (reset) {
    loading.value = true;
  } else {
    loadingMore.value = true;
  }
  error.value = "";
  try {
    const page = await otaApi.listPackages(
      {
        limit: PAGE_SIZE,
        offset: reset ? 0 : packages.value.length,
      },
      controller.signal,
    );
    if (controller.signal.aborted || listController !== controller) return;
    packages.value = reset
      ? page.items
      : [...packages.value, ...page.items];
    total.value = page.total;
  } catch (reason) {
    if (isAbortError(reason) || controller.signal.aborted) return;
    if (apiErrorStatus(reason) === 403) {
      error.value = "无权访问 OTA 升级包（403）";
    } else {
      error.value = `升级包加载失败：${errorMessage(reason)}`;
    }
  } finally {
    if (listController === controller) {
      loading.value = false;
      loadingMore.value = false;
    }
  }
}

function loadMore(): void {
  void loadPackages(false);
}

function copyId(id: number): void {
  const clip = navigator.clipboard;
  if (!clip) return;
  void clip
    .writeText(String(id))
    .then(() => {
      actionMessage.value = `已复制 ID ${id}`;
    })
    .catch(() => {
      actionError.value = `无法复制 ID ${id}`;
    });
}

function clearBanners(): void {
  actionMessage.value = "";
  actionError.value = "";
}

function openUpload(): void {
  clearBanners();
  resetUpload();
  uploadOpen.value = true;
}

function resetUpload(): void {
  uploadName.value = "";
  uploadVersion.value = "";
  uploadFile.value = null;
  uploading.value = false;
  uploadOffset.value = 0;
  uploadStage.value = "";
  uploadError.value = "";
  uploadSessionId.value = null;
  uploadChunkSize.value = DEFAULT_CHUNK_BYTES;
  uploadPhase.value = "idle";
  cancelPending.value = false;
  if (fileInputEl.value) fileInputEl.value.value = "";
}

/**
 * Explicit cancel: abort any in-flight chunk/complete request and delete the
 * server session. A failed upload is never deleted automatically, so the user
 * can resume instead.
 */
async function cancelUpload(): Promise<void> {
  if (cancelPending.value) return;
  cancelPending.value = true;
  uploadAbort?.abort();
  uploadAbort = null;
  const sessionId = uploadSessionId.value;
  uploadSessionId.value = null;
  uploading.value = false;
  uploadOffset.value = 0;
  uploadStage.value = "";
  uploadPhase.value = "idle";
  uploadError.value = "";
  if (sessionId) {
    try {
      await otaApi.abortUpload(sessionId);
    } catch {
      // Already gone or the abort won the race; nothing else to clean up.
    }
  }
  if (fileInputEl.value) fileInputEl.value.value = "";
  cancelPending.value = false;
  uploadOpen.value = false;
}

function closeUpload(): void {
  if (uploading.value || uploadSessionId.value) {
    void cancelUpload();
    return;
  }
  uploadOpen.value = false;
}

function beforeUploadClose(done: () => void): void {
  if (uploading.value || uploadSessionId.value) {
    void cancelUpload().finally(done);
    return;
  }
  done();
}

function onFileChange(event: Event): void {
  const input = event.target;
  if (!(input instanceof HTMLInputElement)) return;
  const file = input.files?.[0] ?? null;
  uploadFile.value = file;
  uploadError.value = "";
  if (file && !uploadName.value.trim()) {
    uploadName.value = file.name.replace(/\.[^.]+$/, "");
  }
}

function validate(): string {
  if (!uploadName.value.trim()) return "请输入升级包名称";
  if (!uploadVersion.value.trim()) return "请输入版本";
  if (!uploadFile.value) return "请选择升级包文件";
  if (uploadFile.value.size <= 0) return "升级包文件不能为空";
  if (uploadFile.value.size > maxBytes.value) {
    return `升级包超过最大大小 ${formatOtaBytes(maxBytes.value)}`;
  }
  return "";
}

async function submitUpload(): Promise<void> {
  if (uploading.value) return;
  clearBanners();
  const invalid = validate();
  if (invalid) {
    uploadError.value = invalid;
    return;
  }
  const file = uploadFile.value;
  if (!file) return;

  uploadError.value = "";
  uploading.value = true;
  uploadPhase.value = "uploading";
  uploadAbort = new AbortController();
  const signal = uploadAbort.signal;

  try {
    if (!uploadSessionId.value) {
      uploadStage.value = "创建上传会话";
      const session = await otaApi.createUpload(
        {
          name: uploadName.value.trim(),
          version: uploadVersion.value.trim(),
          size_bytes: file.size,
          file_name: file.name || undefined,
        },
        signal,
      );
      if (signal.aborted || disposed) {
        void otaApi.abortUpload(session.upload_id).catch(() => undefined);
        return;
      }
      uploadSessionId.value = session.upload_id;
      uploadChunkSize.value = Math.max(1, session.max_chunk_bytes);
      uploadOffset.value = 0;
    } else {
      // Resume from the server's durable offset instead of assuming one.
      uploadStage.value = "恢复上传会话";
      const state = await otaApi.getUpload(uploadSessionId.value, signal);
      if (signal.aborted || disposed) return;
      if (state.status !== "uploading") {
        uploadSessionId.value = null;
        throw new Error("上传会话已结束，请重新开始");
      }
      uploadOffset.value = state.received_bytes;
    }

    const sessionId = uploadSessionId.value;
    if (!sessionId) throw new Error("上传会话不存在");

    uploadStage.value = "上传中";
    while (uploadOffset.value < file.size) {
      const offset = uploadOffset.value;
      const end = Math.min(offset + uploadChunkSize.value, file.size);
      const chunk = file.slice(offset, end);
      const result = await otaApi.putUploadChunk(
        sessionId,
        offset,
        chunk,
        (loaded) => {
          if (disposed) return;
          uploadOffset.value = Math.min(file.size, offset + loaded);
        },
        signal,
      );
      if (signal.aborted || disposed) return;
      if (result.received_bytes <= offset) {
        throw new Error("上传进度未推进");
      }
      uploadOffset.value = result.received_bytes;
    }

    uploadStage.value = "完成";
    const created = await otaApi.completeUpload(sessionId, signal);
    if (signal.aborted || disposed) return;
    uploadPhase.value = "idle";
    uploadSessionId.value = null;
    actionMessage.value = `已上传升级包 ${created.name} ${created.version}`;
    resetUpload();
    uploadOpen.value = false;
    await loadPackages();
  } catch (reason) {
    if (isAbortError(reason) || signal.aborted) return;
    // Keep the session id and durable offset so the user can resume or retry
    // completion without re-uploading bytes.
    uploadPhase.value = "failed";
    uploadError.value =
      `上传失败：${errorMessage(reason)}。可重试续传或重试完成，` +
      "或点击「取消上传」删除会话。";
  } finally {
    uploading.value = false;
    if (uploadAbort?.signal === signal) uploadAbort = null;
    if (!disposed && uploadPhase.value !== "failed") uploadStage.value = "";
  }
}

async function removePackage(pkg: Package): Promise<void> {
  if (deletingId.value !== null) return;
  clearBanners();
  const confirmed = await confirmDestructive(
    `确定删除升级包「${pkg.name} ${pkg.version}」？删除后无法恢复。`,
    "删除升级包",
    { confirmButtonText: "删除", cancelButtonText: "取消" },
  );
  if (!confirmed || disposed) return;
  deletingId.value = pkg.id;
  try {
    await otaApi.deletePackage(pkg.id);
    if (disposed) return;
    actionMessage.value = `已删除升级包 ${pkg.name} ${pkg.version}`;
    await loadPackages();
  } catch (reason) {
    if (isAbortError(reason)) return;
    if (apiErrorStatus(reason) === 409) {
      const jobs = apiErrorDetails(reason)?.jobs;
      actionError.value =
        typeof jobs === "number"
          ? `升级包仍被 ${jobs} 个升级任务引用，无法删除`
          : "升级包仍被升级任务引用，无法删除";
    } else {
      actionError.value = `删除失败：${errorMessage(reason)}`;
    }
  } finally {
    if (!disposed) deletingId.value = null;
  }
}

async function downloadPublicKey(): Promise<void> {
  if (publicKeyPending.value) return;
  clearBanners();
  publicKeyPending.value = true;
  try {
    const key = await otaApi.getPublicKey();
    if (disposed) return;
    const blob = new Blob([key.public_key_pem], {
      type: "application/x-pem-file",
    });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "ota-public-key.pem";
    anchor.style.display = "none";
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    setTimeout(() => URL.revokeObjectURL(url), 0);
  } catch (reason) {
    if (isAbortError(reason)) return;
    if (apiErrorStatus(reason) === 503) {
      actionError.value = "OTA 签名服务不可用（503），请联系管理员配置签名密钥";
    } else {
      actionError.value = `下载公钥失败：${errorMessage(reason)}`;
    }
  } finally {
    if (!disposed) publicKeyPending.value = false;
  }
}

onMounted(async () => {
  void loadPackages();
  try {
    const status = await otaApi.getStatus();
    if (!disposed && status.max_bytes > 0) {
      maxBytes.value = status.max_bytes;
    }
  } catch {
    // The backend default is used until the status call succeeds.
  }
});

onBeforeUnmount(() => {
  disposed = true;
  listController?.abort();
  uploadAbort?.abort();
});
</script>

<style scoped>
.action-banner {
  margin: 0 0 12px;
  padding: 9px 14px;
  border: 1px solid color-mix(in srgb, var(--red) 28%, var(--line));
  border-radius: var(--radius);
  background: color-mix(in srgb, var(--red) 5%, var(--card));
  color: var(--red);
  font-size: var(--text-sm);
}

.action-banner.is-success {
  border-color: color-mix(in srgb, var(--green) 30%, var(--line));
  background: color-mix(in srgb, var(--green) 6%, var(--card));
  color: var(--green);
}

.toolbar-count {
  margin-left: auto;
  color: var(--muted);
  font-size: var(--text-xs);
  white-space: nowrap;
}

.table-state {
  padding: 18px 16px;
  color: var(--muted);
  font-size: var(--text-sm);
}

.table-error {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  margin: 0;
  padding: 9px 16px;
  border-bottom: 1px solid color-mix(in srgb, var(--red) 20%, var(--line));
  background: color-mix(in srgb, var(--red) 6%, var(--card));
  color: var(--red);
  font-size: var(--text-sm);
}

.id-chip {
  margin-left: 6px;
  padding: 1px 7px;
  border: 1px solid var(--line);
  border-radius: 999px;
  background: var(--card);
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: var(--text-xs);
}

.id-chip:hover {
  border-color: color-mix(in srgb, var(--blue) 30%, var(--line));
  color: var(--blue);
}

.load-more-row {
  display: flex;
  justify-content: center;
  padding: 12px 16px;
}

.table-scroll {
  overflow-x: auto;
}

.name-cell {
  color: var(--ink);
  font-weight: 600;
  white-space: nowrap;
}

.file-cell {
  max-width: 220px;
  overflow-wrap: anywhere;
}

.actions-cell {
  text-align: right;
  white-space: nowrap;
}

.ota-form {
  display: grid;
  gap: 14px;
}

.form-field {
  display: flex;
  flex-direction: column;
  gap: 5px;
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
  line-height: 1.5;
}

.file-input {
  padding: 7px 10px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--card);
  color: var(--ink);
  font-size: 12px;
}

.progress-row {
  display: grid;
  gap: 6px;
}

.progress-track {
  height: 8px;
  overflow: hidden;
  border-radius: 999px;
  background: color-mix(in srgb, var(--muted) 14%, #ffffff);
}

.progress-fill {
  height: 100%;
  border-radius: inherit;
  background: var(--blue);
  transition: width 0.15s ease;
}

.progress-text {
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 12px;
}

.form-error {
  margin: 0;
  padding: 8px 11px;
  border: 1px solid color-mix(in srgb, var(--red) 25%, var(--line));
  border-radius: 9px;
  background: color-mix(in srgb, var(--red) 5%, #ffffff);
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
