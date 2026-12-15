<template>
  <div class="api-keys-page">
    <PageHeader
      title="API Key"
      description="为自动化客户端签发 API Key，查看已有密钥并吊销不再使用的密钥。密钥只在签发时显示一次。"
    >
      <template v-if="auth.can('iam.api_key.write')" #actions>
        <el-button
          type="primary"
          data-testid="open-create-api-key"
          @click="createOpen = true"
        >
          新建 API Key
        </el-button>
      </template>
    </PageHeader>

    <p v-if="actionMessage" class="action-banner is-success" role="status">
      {{ actionMessage }}
    </p>
    <p v-if="actionError" class="action-banner" role="alert">
      {{ actionError }}
    </p>

    <ListSurface>
      <div v-if="loading" class="table-state" role="status">正在加载 API Key…</div>
      <p v-else-if="error" class="table-error" role="alert">
        <span>{{ error }}</span>
        <AppButton type="button" @click="loadKeys" size="sm">重试</AppButton>
      </p>
      <EmptyState
        v-else-if="keys.length === 0"
        title="暂无 API Key"
        description="为自动化客户端创建密钥后即可调用平台 API。"
      />

      <div v-else class="table-scroll">
        <table class="data-table">
          <caption class="sr-only">API Key 列表</caption>
          <thead>
            <tr>
              <th scope="col">名称</th>
              <th scope="col">前缀</th>
              <th scope="col">权限范围</th>
              <th scope="col">过期时间</th>
              <th scope="col">状态</th>
              <th scope="col">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="apiKey in paged" :key="apiKey.id" data-testid="api-key-row">
              <td class="key-name">{{ apiKey.name }}</td>
              <td class="mono key-prefix" data-testid="api-key-prefix">
                {{ apiKey.prefix }}
              </td>
              <td>
                <div
                  v-if="apiKey.scopes.length"
                  class="scope-chips"
                  data-testid="api-key-scopes"
                >
                  <code
                    v-for="scope in visibleScopes(apiKey)"
                    :key="scope"
                    class="scope-chip"
                  >
                    {{ scope }}
                  </code>
                  <span
                    v-if="hiddenScopeCount(apiKey) > 0"
                    class="scope-chip scope-more"
                    role="note"
                    tabindex="0"
                    :title="hiddenScopes(apiKey).join('、')"
                    :aria-label="hiddenScopeLabel(apiKey)"
                  >
                    +{{ hiddenScopeCount(apiKey) }}
                  </span>
                </div>
                <span v-else class="muted">无权限</span>
              </td>
              <td class="muted" data-testid="api-key-expires">
                {{ formatTime(apiKey.expires_at) }}
              </td>
              <td>
                <span data-testid="api-key-status">
                  <StatusText :label="statusLabel(apiKey)" :tone="statusTone(apiKey)" />
                </span>
              </td>
              <td class="actions-cell">
                <AppButton
                  v-if="auth.can('iam.api_key.write') && !apiKey.revoked"
                  type="button"
                  :disabled="revokingId !== null"
                  :aria-label="
                    revokingId === apiKey.id
                      ? `撤销中…${apiKey.name}`
                      : `撤销 ${apiKey.name}`
                  "
                  @click="revoke(apiKey)"
                  variant="danger" size="sm"
                >
                  {{ revokingId === apiKey.id ? "撤销中" : "撤销" }}
                </AppButton>
                <span v-else-if="auth.can('iam.api_key.write')" class="muted">—</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <template #footer>
        <span class="footer-count">共 {{ keys.length }} 个密钥</span>
        <PaginationBar
          v-if="keys.length > pageSize"
          hide-summary
          :page="page"
          :page-size="pageSize"
          :total="keys.length"
          @update:page="setPage"
          @update:page-size="setPageSize"
        />
      </template>
    </ListSurface>

    <el-dialog
      v-model="createOpen"
      title="新建 API Key"
      width="720px"
      :close-on-click-modal="false"
      destroy-on-close
      :before-close="beforeCreateClose"
      data-testid="api-key-create-dialog"
      @closed="onCreateClosed"
    >
      <el-form label-width="88px" @submit.prevent>
        <el-form-item label="名称" :error="nameError">
          <el-input
            v-model="formName"
            placeholder="名称"
            maxlength="128"
            autocomplete="off"
            data-testid="api-key-name"
            @input="clearErrors"
          />
        </el-form-item>

        <el-form-item label="权限范围">
          <div class="scope-field">
            <PermissionPicker v-model="scopes" />
            <p
              v-if="scopes.length === 0"
              class="scope-hint"
              role="status"
              data-testid="api-key-empty-scope-hint"
            >
              未选择权限：该 Key 将没有任何权限，无法调用任何接口。
            </p>
          </div>
        </el-form-item>

        <el-form-item label="过期时间">
          <el-date-picker
            id="api-key-expires-at"
            v-model="expiresAt"
            class="expires-picker"
            type="datetime"
            placeholder="留空表示永不过期"
            value-format="YYYY-MM-DDTHH:mm:ssZ"
            data-testid="api-key-expires-at"
          />
        </el-form-item>

        <p v-if="formError" class="form-error" role="alert">
          {{ formError }}
        </p>
      </el-form>

      <template #footer>
        <el-button :disabled="saving" @click="closeCreate">取消</el-button>
        <el-button
          type="primary"
          :loading="saving"
          data-testid="api-key-save"
          @click="save"
        >
          保存
        </el-button>
      </template>
    </el-dialog>

    <OneTimeSecretDialog
      :model-value="secretOpen"
      title="API Key 已创建"
      :secret="createdKey"
      :prefix="createdPrefix"
      warning="API Key 仅显示一次，请立即保存"
      @update:model-value="onSecretVisibility"
      @close="clearSecret"
      @closed="restoreCreateFocus"
    />
  </div>
</template>

<script setup lang="ts">
import { AppButton } from "../../components/ui";
import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import StatusText from "../../components/common/StatusText.vue";
import OneTimeSecretDialog from "../../components/common/OneTimeSecretDialog.vue";
import PageHeader from "../../components/common/PageHeader.vue";
import ListSurface from "../../components/common/ListSurface.vue";
import PaginationBar from "../../components/common/PaginationBar.vue";
import { useClientPager } from "../../composables/useClientPager";
import EmptyState from "../../components/common/EmptyState.vue";
import PermissionPicker from "../../components/common/PermissionPicker.vue";
import { confirmDestructive } from "../../components/common/confirmAction";
import { apiKeysApi, type ApiKey } from "../../api/d3";
import { useAuthStore } from "../../stores/auth";
import {
  apiErrorStatus,
  errorMessage,
  isAbortError,
} from "../../api/errors";

/* At most three exact scope strings per row; the remainder collapses into a
   `+N` chip whose accessible label lists the hidden strings. Nothing is
   summarised or shortened. */
const MAX_SCOPE_CHIPS = 3;

const keys = ref<ApiKey[]>([]);
const { page, pageSize, paged, setPage, setPageSize } = useClientPager(keys, 50);
const loading = ref(true);
const error = ref("");
const auth = useAuthStore();
const actionMessage = ref("");
const actionError = ref("");
const revokingId = ref<number | null>(null);

const createOpen = ref(false);
const formName = ref("");
const scopes = ref<string[]>([]);
const expiresAt = ref<string | null>("");
const nameError = ref("");
const formError = ref("");
const saving = ref(false);

const secretOpen = ref(false);
const createdKey = ref("");
const createdPrefix = ref("");
const pendingSecretOpen = ref(false);

const CREATE_TRIGGER_SELECTOR = '[data-testid="open-create-api-key"]';

let listController: AbortController | null = null;

function visibleScopes(apiKey: ApiKey): string[] {
  return apiKey.scopes.slice(0, MAX_SCOPE_CHIPS);
}

function hiddenScopes(apiKey: ApiKey): string[] {
  return apiKey.scopes.slice(MAX_SCOPE_CHIPS);
}

function hiddenScopeCount(apiKey: ApiKey): number {
  return Math.max(0, apiKey.scopes.length - MAX_SCOPE_CHIPS);
}

function hiddenScopeLabel(apiKey: ApiKey): string {
  return `另有 ${hiddenScopeCount(apiKey)} 项权限：${hiddenScopes(apiKey).join("、")}`;
}

/** Parse a backend timestamp, treating a zone-less value as UTC. */
function parseBackendTime(raw: string): Date {
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/.test(raw);
  return new Date(hasZone ? raw : `${raw}Z`);
}

function formatTime(raw: string | null): string {
  if (!raw) return "永不过期";
  const date = parseBackendTime(raw);
  if (Number.isNaN(date.getTime())) return raw;
  return date.toLocaleString("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

function isExpired(apiKey: ApiKey): boolean {
  if (!apiKey.expires_at) return false;
  const expiry = parseBackendTime(apiKey.expires_at);
  return !Number.isNaN(expiry.getTime()) && expiry.getTime() <= Date.now();
}

function statusLabel(apiKey: ApiKey): string {
  if (apiKey.revoked) return "已撤销";
  if (isExpired(apiKey)) return "已过期";
  return "有效";
}

function statusTone(apiKey: ApiKey): "online" | "warning" | "error" {
  if (apiKey.revoked) return "error";
  if (isExpired(apiKey)) return "warning";
  return "online";
}

async function loadKeys(): Promise<void> {
  listController?.abort();
  const controller = new AbortController();
  listController = controller;
  loading.value = true;
  error.value = "";
  try {
    const items = await apiKeysApi.list(controller.signal);
    if (controller.signal.aborted || listController !== controller) return;
    keys.value = items;
  } catch (reason) {
    if (isAbortError(reason) || controller.signal.aborted) return;
    if (apiErrorStatus(reason) === 403) {
      error.value = "无权访问此功能（403）";
    } else {
      error.value = `API Key 加载失败：${errorMessage(reason)}`;
    }
  } finally {
    if (listController === controller) {
      loading.value = false;
    }
  }
}

function clearErrors(): void {
  nameError.value = "";
  formError.value = "";
}

function clearActionBanners(): void {
  actionMessage.value = "";
  actionError.value = "";
}

function resetForm(): void {
  formName.value = "";
  scopes.value = [];
  expiresAt.value = "";
  clearErrors();
  saving.value = false;
}

function closeCreate(): void {
  if (saving.value) return;
  pendingSecretOpen.value = false;
  clearSecret();
  createOpen.value = false;
}

/** Keep the create dialog open until an in-flight issuance settles. */
function beforeCreateClose(done: () => void): void {
  if (saving.value) return;
  done();
}

function clearSecret(): void {
  createdKey.value = "";
  createdPrefix.value = "";
  pendingSecretOpen.value = false;
}

function restoreCreateFocus(): void {
  const trigger = document.querySelector<HTMLElement>(CREATE_TRIGGER_SELECTOR);
  trigger?.focus();
}

function onSecretVisibility(value: boolean): void {
  secretOpen.value = value;
}

/**
 * Open the one-time dialog only after the create dialog has finished closing.
 * Element Plus restores focus to the create trigger on `closed`; opening the
 * secret dialog earlier would replace that focus before it settles.
 */
function onCreateClosed(): void {
  if (!pendingSecretOpen.value) {
    // X/Esc/cancel on a form without an issued key must leave nothing behind.
    clearSecret();
    return;
  }
  pendingSecretOpen.value = false;
  secretOpen.value = true;
}

watch(createOpen, (isOpen) => {
  if (isOpen) {
    // A fresh form must never inherit a key from an earlier issuance.
    pendingSecretOpen.value = false;
    clearSecret();
    resetForm();
    clearActionBanners();
  }
});

watch(secretOpen, (isOpen) => {
  if (!isOpen) clearSecret();
});

watch(scopes, clearActionBanners);
watch(expiresAt, clearActionBanners);

function validate(): boolean {
  clearErrors();
  if (!formName.value.trim()) {
    nameError.value = "请输入名称";
    return false;
  }
  return true;
}

async function save(): Promise<void> {
  if (saving.value || !validate()) return;
  const name = formName.value.trim();
  clearActionBanners();
  saving.value = true;
  try {
    const created = await apiKeysApi.create({
      name,
      scopes: scopes.value,
      expires_at: expiresAt.value ? expiresAt.value : null,
    });
    // The plaintext key exists only in this one-time surface. It is never
    // put in the list array, a message, storage or the console.
    createdKey.value = created.key;
    createdPrefix.value = created.prefix;
    if (createOpen.value) {
      // Normal path: let the create dialog close first so Element Plus can
      // restore focus to the trigger, then open the secret from `closed`.
      pendingSecretOpen.value = true;
      createOpen.value = false;
    } else {
      // The dialog was already closed while the request was in flight (for
      // example by a caller that bypassed before-close): the key still
      // exists, so reveal it immediately instead of leaving it stranded.
      pendingSecretOpen.value = false;
      secretOpen.value = true;
    }
    actionMessage.value = `已创建 API Key ${name}`;
    await loadKeys();
  } catch (reason) {
    const status = apiErrorStatus(reason);
    const message = errorMessage(reason);
    if (status === 403) {
      formError.value = message.includes("超出当前用户权限")
        ? `不能签发超过自身权限的 Key：${message}`
        : "无权签发 API Key（403）";
    } else {
      formError.value = `保存失败：${message}`;
    }
  } finally {
    saving.value = false;
  }
}

async function revoke(apiKey: ApiKey): Promise<void> {
  if (revokingId.value !== null) return;
  const confirmed = await confirmDestructive(
    `确定撤销 API Key「${apiKey.name}」？使用该 Key 的客户端将立即失去访问权限。`,
    "撤销 API Key",
    { confirmButtonText: "撤销", cancelButtonText: "取消" },
  );
  if (!confirmed) return;
  revokingId.value = apiKey.id;
  actionMessage.value = "";
  actionError.value = "";
  try {
    await apiKeysApi.revoke(apiKey.id);
    actionMessage.value = `已撤销 API Key ${apiKey.name}`;
    await loadKeys();
  } catch (reason) {
    if (apiErrorStatus(reason) === 403) {
      actionError.value = "无权撤销 API Key（403）";
    } else {
      actionError.value = `撤销失败：${errorMessage(reason)}`;
    }
  } finally {
    revokingId.value = null;
  }
}

onMounted(loadKeys);

onBeforeUnmount(() => {
  listController?.abort();
  pendingSecretOpen.value = false;
  clearSecret();
});
</script>

<style scoped>
.api-keys-page {
  display: flex;
  flex-direction: column;
  gap: var(--page-gap);
}

.action-banner {
  margin: 0;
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

.table-scroll {
  overflow-x: auto;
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

.key-name {
  color: var(--ink);
  font-weight: 600;
}

.key-prefix {
  color: var(--muted);
  white-space: nowrap;
}

.scope-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  padding: 6px 0;
}

.scope-chip {
  padding: 2px 8px;
  border: 1px solid var(--line);
  border-radius: 999px;
  background: var(--surface-muted);
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  white-space: nowrap;
}

.scope-more {
  cursor: help;
  background: var(--blue-soft);
  color: var(--blue);
}

.scope-more:focus-visible {
  outline: 2px solid var(--blue);
  outline-offset: 1px;
}

.actions-cell {
  text-align: right;
  white-space: nowrap;
}

.scope-field {
  display: grid;
  gap: var(--space-2);
  width: 100%;
  min-width: 0;
}

.scope-hint {
  margin: 0;
  color: var(--muted);
  font-size: var(--text-sm);
  line-height: 1.5;
}

.expires-picker {
  width: 100%;
}

.form-error {
  margin: 4px 0 0;
  color: var(--red);
  font-size: var(--text-sm);
  line-height: 1.5;
}
</style>
