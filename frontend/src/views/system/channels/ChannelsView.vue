<template>
  <div class="channels-page" data-testid="channels-page">
    <PageHeader
      title="通知渠道"
      description="配置 webhook 或邮件渠道。凭据加密保存，列表仅显示脱敏摘要。"
    />

    <p v-if="actionMessage" class="banner is-success" role="status">
      {{ actionMessage }}
    </p>
    <p v-if="actionError" class="banner" role="alert" data-testid="channels-action-error">
      {{ actionError }}
    </p>
    <p
      v-if="testResult"
      class="banner"
      :class="testResult.sent ? 'is-success' : ''"
      role="status"
      data-testid="channel-test-result"
    >
      渠道「{{ testResult.name }}」测试：
      {{ testResult.sent ? "发送成功" : `失败 — ${testResult.error ?? "未知错误"}` }}
    </p>

    <ListSurface>
      <template #toolbar>
        <el-select
          v-model="filterType"
          class="toolbar-select"
          aria-label="按类型筛选"
          data-testid="channel-filter-type"
          @change="applyFilters"
        >
          <el-option label="全部类型" value="" />
          <el-option label="Webhook" value="webhook" />
          <el-option label="邮件" value="email" />
        </el-select>
        <AppButton
          type="button"
          :disabled="loading"
          @click="loadChannels"
          size="sm"
        >
          刷新
        </AppButton>
        <AppButton
          v-if="auth.can('notification.channel.write')"
          type="button"
          data-testid="channel-open-create"
          @click="openCreate"
          variant="primary" size="sm"
        >
          新建渠道
        </AppButton>
      </template>

      <div v-if="loading" class="table-state" role="status">正在加载通知渠道…</div>
      <p v-else-if="error" class="table-error" role="alert">
        <span>{{ error }}</span>
        <AppButton type="button" @click="loadChannels" size="sm">重试</AppButton>
      </p>
      <EmptyState
        v-else-if="channels.length === 0"
        title="暂无通知渠道"
        description="创建 webhook 或邮件渠道后，规则告警会按重试与退避策略投递。"
      />

      <template v-else>
        <div class="table-scroll">
          <table class="data-table">
            <caption class="sr-only">通知渠道列表</caption>
            <thead>
              <tr>
                <th scope="col">名称</th>
                <th scope="col">类型</th>
                <th scope="col">启用</th>
                <th scope="col">摘要</th>
                <th scope="col">创建时间</th>
                <th scope="col">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="channel in channels" :key="channel.id" data-testid="channel-row">
                <td class="name-cell" data-testid="channel-row-name">
                  {{ channel.name }}
                  <span class="mono muted">#{{ channel.id }}</span>
                </td>
                <td data-testid="channel-row-type">
                  {{ channel.type === "webhook" ? "Webhook" : "邮件" }}
                </td>
                <td data-testid="channel-row-enabled">
                  <StatusText
                    :label="channel.enabled ? '已启用' : '已停用'"
                    :tone="channel.enabled ? 'online' : 'neutral'"
                  />
                </td>
                <td class="summary-cell" data-testid="channel-row-summary">
                  {{ summaryText(channel) }}
                </td>
                <td class="muted">{{ formatTime(channel.created_at) }}</td>
                <td class="actions-cell">
                  <div class="row-actions">
                    <AppButton
                      v-if="auth.can('notification.channel.write')"
                      type="button"
                      data-testid="channel-edit"
                      @click="openEdit(channel)"
                      size="sm"
                    >
                      编辑
                    </AppButton>
                    <AppButton
                      v-if="auth.can('notification.channel.write')"
                      type="button"
                      data-testid="channel-test"
                      :disabled="testingId !== null"
                      @click="testChannel(channel)"
                      size="sm"
                    >
                      {{ testingId === channel.id ? "测试中…" : "测试" }}
                    </AppButton>
                    <AppButton
                      v-if="auth.can('notification.channel.write')"
                      type="button"
                      data-testid="channel-toggle"
                      :disabled="togglingId !== null"
                      @click="toggleChannel(channel)"
                      size="sm"
                    >
                      {{ togglingId === channel.id ? "保存中…" : channel.enabled ? "停用" : "启用" }}
                    </AppButton>
                    <AppButton
                      v-if="auth.can('notification.channel.write')"
                      type="button"
                      data-testid="channel-delete"
                      :disabled="deletingId !== null"
                      @click="removeChannel(channel)"
                      variant="danger" size="sm"
                    >
                      {{ deletingId === channel.id ? "删除中…" : "删除" }}
                    </AppButton>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <PaginationBar
          :page="page"
          :page-size="pageSize"
          :total="total"
          unit="个渠道"
          @update:page="changePage"
          @update:page-size="changePageSize"
        />
      </template>
    </ListSurface>

    <el-dialog
      v-model="formOpen"
      :title="editing ? '编辑通知渠道' : '新建通知渠道'"
      width="640px"
      :close-on-click-modal="false"
      data-testid="channel-form-dialog"
      @closed="resetForm"
    >
      <div class="channel-form">
        <p
          v-if="formError"
          class="form-error"
          role="alert"
          data-testid="channel-form-error"
        >
          {{ formError }}
        </p>
        <label class="field">
          <span class="field-label">名称</span>
          <el-input
            v-model="formName"
            maxlength="128"
            data-testid="channel-name"
          />
        </label>
        <label class="field">
          <span class="field-label">类型</span>
          <el-select
            v-model="formType"
            :disabled="editing !== null"
            data-testid="channel-type"
          >
            <el-option label="Webhook" value="webhook" />
            <el-option label="邮件" value="email" />
          </el-select>
        </label>
        <label class="field inline">
          <el-switch v-model="formEnabled" data-testid="channel-enabled" />
          <span class="field-label">启用</span>
        </label>

        <p v-if="editing" class="encrypted-note">
          配置已加密，留空保持原值。修改 URL/收件人或请求头时，请重新填写完整的非密配置；
          请求头、收件人和凭据不会回显。请求方法与邮件主题会在留空时沿用原值。
        </p>

        <template v-if="formType === 'webhook'">
          <label class="field">
            <span class="field-label">Webhook URL</span>
            <el-input
              v-model="webhookUrl"
              placeholder="https://example.com/hook"
              data-testid="channel-webhook-url"
            />
          </label>
          <label class="field">
            <span class="field-label">请求方法</span>
            <el-select
              v-model="webhookMethod"
              data-testid="channel-webhook-method"
            >
              <el-option label="POST" value="POST" />
              <el-option label="PUT" value="PUT" />
              <el-option label="PATCH" value="PATCH" />
            </el-select>
          </label>
          <label class="field">
            <span class="field-label">请求头（JSON，可选）</span>
            <el-input
              v-model="webhookHeaders"
              type="textarea"
              :rows="3"
              placeholder='{"Authorization":"Bearer ..."}'
              data-testid="channel-webhook-headers"
            />
          </label>
        </template>
        <template v-else>
          <label class="field">
            <span class="field-label">收件人（逗号分隔）</span>
            <el-input
              v-model="emailRecipients"
              placeholder="ops@example.com, oncall@example.com"
              data-testid="channel-email-recipients"
            />
          </label>
          <label class="field">
            <span class="field-label">邮件主题（可选）</span>
            <el-input
              v-model="emailSubject"
              maxlength="200"
              data-testid="channel-email-subject"
            />
          </label>
        </template>
        <label class="field">
          <span class="field-label">模板主题（可选，支持 ${device_code} 等占位符）</span>
          <el-input v-model="templateSubject" maxlength="200" data-testid="channel-template-subject" />
        </label>
        <label class="field">
          <span class="field-label">模板正文（可选，支持 ${device_code}、${severity}、${message}）</span>
          <el-input
            v-model="templateBody"
            type="textarea"
            :rows="4"
            maxlength="4000"
            data-testid="channel-template-body"
          />
        </label>
      </div>
      <template #footer>
        <el-button :disabled="saving" @click="formOpen = false">取消</el-button>
        <el-button
          type="primary"
          :loading="saving"
          data-testid="channel-save"
          @click="saveChannel"
        >
          保存
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { AppButton } from "../../../components/ui";
import { onBeforeUnmount, onMounted, ref } from "vue";
import PageHeader from "../../../components/common/PageHeader.vue";
import ListSurface from "../../../components/common/ListSurface.vue";
import EmptyState from "../../../components/common/EmptyState.vue";
import StatusText from "../../../components/common/StatusText.vue";
import PaginationBar from "../../../components/common/PaginationBar.vue";
import { confirmDestructive } from "../../../components/common/confirmAction";
import { useAuthStore } from "../../../stores/auth";
import {
  apiErrorDetails,
  apiErrorStatus,
  errorMessage,
  isAbortError,
} from "../../../api/errors";
import {
  channelsApi,
  type Channel,
  type ChannelPayload,
  type ChannelType,
  type EmailConfig,
  type WebhookConfig,
} from "../../../api/rules";

const channels = ref<Channel[]>([]);
const total = ref(0);
const page = ref(1);
const pageSize = ref(20);
const auth = useAuthStore();
const loading = ref(true);
const error = ref("");
const filterType = ref<"" | ChannelType>("");
const actionMessage = ref("");
const actionError = ref("");
const testResult = ref<{ name: string; sent: boolean; error: string | null } | null>(
  null,
);
const testingId = ref<number | null>(null);
const togglingId = ref<number | null>(null);
const deletingId = ref<number | null>(null);

const formOpen = ref(false);
const editing = ref<Channel | null>(null);
const formName = ref("");
const formType = ref<ChannelType>("webhook");
const formEnabled = ref(true);
const webhookUrl = ref("");
const webhookMethod = ref<"POST" | "PUT" | "PATCH">("POST");
const webhookHeaders = ref("");
const emailRecipients = ref("");
const emailSubject = ref("");
const templateSubject = ref("");
const templateBody = ref("");
const originalMethod = ref<"POST" | "PUT" | "PATCH">("POST");
const originalSubject = ref("");
const formError = ref("");
const saving = ref(false);

let listController: AbortController | null = null;

function formatTime(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function summaryText(channel: Channel): string {
  const summary = channel.summary;
  if (summary.unavailable) return "配置无法解密";
  if (summary.kind === "webhook") {
    const host = summary.host ?? "—";
    const detail = summary.path_configured ? "已配置路径" : "根路径";
    return `${host} · ${detail} · ${summary.method ?? "POST"}`;
  }
  return (summary.recipients ?? []).join(", ");
}

async function loadChannels(): Promise<void> {
  listController?.abort();
  const controller = new AbortController();
  listController = controller;
  loading.value = true;
  error.value = "";
  try {
    const result = await channelsApi.list(
      {
        type: filterType.value || undefined,
        page: page.value,
        limit: pageSize.value,
      },
      controller.signal,
    );
    if (controller.signal.aborted || listController !== controller) return;
    channels.value = result.items;
    total.value = result.total;
  } catch (reason) {
    if (isAbortError(reason) || controller.signal.aborted) return;
    error.value =
      apiErrorStatus(reason) === 403
        ? "无权访问通知渠道（403）"
        : `通知渠道加载失败：${errorMessage(reason)}`;
  } finally {
    if (listController === controller) loading.value = false;
  }
}

function applyFilters(): void {
  page.value = 1;
  void loadChannels();
}

function changePage(value: number): void {
  page.value = value;
  void loadChannels();
}

function changePageSize(value: number): void {
  pageSize.value = value;
  page.value = 1;
  void loadChannels();
}

function resetForm(): void {
  editing.value = null;
  formName.value = "";
  formType.value = "webhook";
  formEnabled.value = true;
  webhookUrl.value = "";
  webhookMethod.value = "POST";
  webhookHeaders.value = "";
  emailRecipients.value = "";
  emailSubject.value = "";
  templateSubject.value = "";
  templateBody.value = "";
  originalMethod.value = "POST";
  originalSubject.value = "";
  formError.value = "";
  saving.value = false;
}

function openCreate(): void {
  resetForm();
  formOpen.value = true;
}

function openEdit(channel: Channel): void {
  resetForm();
  editing.value = channel;
  formName.value = channel.name;
  formType.value = channel.type;
  formEnabled.value = channel.enabled;
  const method = channel.summary.method;
  webhookMethod.value =
    method === "PUT" || method === "PATCH" || method === "POST"
      ? method
      : "POST";
  emailSubject.value = channel.summary.subject ?? "";
  templateSubject.value = channel.template?.subject ?? "";
  templateBody.value = channel.template?.body ?? "";
  originalMethod.value = webhookMethod.value;
  originalSubject.value = emailSubject.value;
  formOpen.value = true;
}

function parseHeaders(): Record<string, string> | undefined {
  const raw = webhookHeaders.value.trim();
  if (!raw) return undefined;
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    throw new Error("请求头必须是合法 JSON 对象");
  }
  if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) {
    throw new Error("请求头必须是 JSON 对象");
  }
  const headers: Record<string, string> = {};
  for (const [key, value] of Object.entries(parsed)) {
    if (typeof value !== "string") {
      throw new Error(`请求头 ${key} 的值必须是字符串`);
    }
    headers[key] = value;
  }
  return headers;
}

function buildConfig(): WebhookConfig | EmailConfig {
  if (formType.value === "webhook") {
    if (!webhookUrl.value.trim()) throw new Error("请填写 Webhook URL");
    const headers = parseHeaders();
    const config: WebhookConfig = {
      url: webhookUrl.value.trim(),
      method: webhookMethod.value,
    };
    if (headers) config.headers = headers;
    return config;
  }
  const recipients = emailRecipients.value
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
  if (!recipients.length) throw new Error("请填写至少一个收件人");
  const config: EmailConfig = { to: recipients };
  if (emailSubject.value.trim()) config.subject = emailSubject.value.trim();
  return config;
}

function hasNewConfig(): boolean {
  if (formType.value === "webhook") {
    // Method alone cannot be re-encrypted without the secret-bearing URL;
    // leave the stored config untouched unless the user re-enters it.
    return Boolean(webhookUrl.value.trim() || webhookHeaders.value.trim());
  }
  return Boolean(emailRecipients.value.trim());
}

async function saveChannel(): Promise<void> {
  formError.value = "";
  if (!formName.value.trim()) {
    formError.value = "请输入渠道名称";
    return;
  }
  if (
    editing.value &&
    !hasNewConfig() &&
    (webhookMethod.value !== originalMethod.value ||
      emailSubject.value !== originalSubject.value)
  ) {
    formError.value = "修改请求方法或邮件主题需要重新填写 URL 或收件人";
    return;
  }
  if (
    editing.value &&
    formType.value === "webhook" &&
    editing.value.summary.headers_configured &&
    webhookUrl.value.trim() &&
    !webhookHeaders.value.trim()
  ) {
    const proceed = await confirmDestructive(
      "该渠道已配置请求头。修改 URL 但未重新填写请求头会清除已存请求头，是否继续？",
      "清除已存请求头",
      { confirmButtonText: "继续", cancelButtonText: "取消" },
    );
    if (!proceed) return;
  }
  saving.value = true;
  try {
    if (editing.value) {
      const patch: {
        name: string;
        enabled: boolean;
        config?: WebhookConfig | EmailConfig;
        template?: { subject?: string; body?: string };
      } = {
        name: formName.value.trim(),
        enabled: formEnabled.value,
        template: {
          subject: templateSubject.value.trim(),
          body: templateBody.value.trim(),
        },
      };
      if (hasNewConfig()) patch.config = buildConfig();
      await channelsApi.patch(editing.value.id, patch);
      actionMessage.value = "通知渠道已更新";
    } else {
      const payload: ChannelPayload = {
        name: formName.value.trim(),
        type: formType.value,
        enabled: formEnabled.value,
        config: buildConfig(),
        template: {
          subject: templateSubject.value.trim(),
          body: templateBody.value.trim(),
        },
      };
      await channelsApi.create(payload);
      actionMessage.value = "通知渠道已创建";
    }
    formOpen.value = false;
    await loadChannels();
  } catch (reason) {
    const details = apiErrorDetails(reason);
    if (details?.field) {
      formError.value = `${String(details.field)}：${
        typeof details.reason === "string" ? details.reason : errorMessage(reason)
      }`;
    } else {
      formError.value = errorMessage(reason);
    }
  } finally {
    saving.value = false;
  }
}

async function toggleChannel(channel: Channel): Promise<void> {
  togglingId.value = channel.id;
  actionError.value = "";
  try {
    await channelsApi.patch(channel.id, { enabled: !channel.enabled });
    actionMessage.value = channel.enabled ? "通知渠道已停用" : "通知渠道已启用";
    await loadChannels();
  } catch (reason) {
    actionError.value = `状态修改失败：${errorMessage(reason)}`;
  } finally {
    togglingId.value = null;
  }
}

async function testChannel(channel: Channel): Promise<void> {
  testingId.value = channel.id;
  testResult.value = null;
  actionError.value = "";
  try {
    const result = await channelsApi.test(channel.id);
    testResult.value = {
      name: channel.name,
      sent: result.sent,
      error: result.error,
    };
  } catch (reason) {
    actionError.value =
      apiErrorStatus(reason) === 503
        ? `测试不可用：${errorMessage(reason)}`
        : `测试失败：${errorMessage(reason)}`;
  } finally {
    testingId.value = null;
  }
}

async function removeChannel(channel: Channel): Promise<void> {
  const confirmed = await confirmDestructive(
    `删除通知渠道「${channel.name}」？已有投递记录的渠道不能删除，请改为停用。`,
    "删除通知渠道",
    { confirmButtonText: "删除", cancelButtonText: "取消" },
  );
  if (!confirmed) return;
  deletingId.value = channel.id;
  actionError.value = "";
  try {
    await channelsApi.delete(channel.id);
    actionMessage.value = "通知渠道已删除";
    await loadChannels();
  } catch (reason) {
    actionError.value =
      apiErrorStatus(reason) === 409
        ? errorMessage(reason)
        : `删除失败：${errorMessage(reason)}`;
  } finally {
    deletingId.value = null;
  }
}

onMounted(() => {
  void loadChannels();
});

onBeforeUnmount(() => {
  listController?.abort();
});
</script>

<style scoped>
.channels-page {
  display: flex;
  flex-direction: column;
  gap: var(--page-gap);
}

.banner {
  margin: 0;
  padding: 9px 12px;
  border: 1px solid color-mix(in srgb, var(--red) 30%, var(--line));
  border-radius: var(--radius);
  background: color-mix(in srgb, var(--red) 6%, var(--card));
  color: var(--red);
  font-size: var(--text-sm);
}

.banner.is-success {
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

.toolbar-select {
  width: 140px;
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

.name-cell {
  min-width: 170px;
  font-weight: 600;
}

.summary-cell {
  max-width: 340px;
  color: var(--muted);
  font-size: var(--text-sm);
  word-break: break-word;
}

.actions-cell {
  text-align: right;
  white-space: nowrap;
}

.channel-form {
  display: grid;
  gap: 11px;
}

.field {
  display: grid;
  gap: 6px;
}

.field.inline {
  grid-template-columns: auto 1fr;
  align-items: center;
}

.field-label {
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
}

.encrypted-note {
  margin: 0;
  padding: 8px 10px;
  border: 1px dashed var(--line);
  border-radius: 8px;
  color: var(--muted);
  font-size: 12px;
  background: #f8fafc;
}

.form-error {
  margin: 0;
  color: var(--red);
  font-size: 12px;
}

.muted {
  color: var(--muted);
}

.mono {
  font-family: var(--font-mono);
}
</style>
