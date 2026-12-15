<template>
  <div class="tenants-page">
    <PageHeader
      title="租户"
      description="创建和维护平台租户及其管理员账号；仅平台管理员可访问，其他账号会被服务端拒绝。"
    >
      <template #actions>
        <el-button type="primary" @click="openCreate">新建租户</el-button>
      </template>
    </PageHeader>

    <p v-if="actionMessage" class="action-banner is-success" role="status">
      {{ actionMessage }}
    </p>
    <p v-if="actionError" class="action-banner" role="alert">
      {{ actionError }}
    </p>

    <ListSurface>
      <template #toolbar>
        <span class="toolbar-count">共 {{ tenants.length }} 个租户</span>
      </template>

      <div
        v-if="forbidden"
        class="permission-notice"
        role="alert"
        data-testid="tenants-forbidden"
      >
        <strong>需要平台管理员权限</strong>
        <p>服务端返回：{{ forbidden }}。当前账号无法查看或管理平台租户。</p>
      </div>

      <template v-else>
        <div v-if="loading" class="table-state" role="status">正在加载租户…</div>
        <p v-else-if="listError" class="table-error" role="alert">
          <span>{{ listError }}</span>
          <AppButton type="button" @click="loadTenants" size="sm">重试</AppButton>
        </p>
        <EmptyState
          v-else-if="tenants.length === 0"
          title="暂无租户"
          description="创建第一个平台租户及其管理员账号。"
        />

        <div v-else class="table-scroll">
          <table class="data-table">
            <caption class="sr-only">租户列表</caption>
            <thead>
              <tr>
                <th scope="col">ID</th>
                <th scope="col">编码</th>
                <th scope="col">名称</th>
                <th scope="col">状态</th>
                <th scope="col">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="tenant in tenants" :key="tenant.id" data-testid="tenant-row">
                <td class="mono tenant-id" data-testid="tenant-id">#{{ tenant.id }}</td>
                <td class="mono tenant-code">{{ tenant.code }}</td>
                <td class="tenant-name">{{ tenant.name }}</td>
                <td>
                  <StatusPill :label="statusLabel(tenant.status)" :tone="statusTone(tenant.status)" />
                </td>
                <td class="actions-cell">
                  <div class="row-actions">
                    <AppButton
                      type="button"
                      data-testid="tenant-quota-action"
                      :aria-label="`设置租户 ${tenant.name} 的配额`"
                      @click="openQuota(tenant)"
                      size="sm"
                    >
                      配额
                    </AppButton>
                    <AppButton
                      type="button"
                      :aria-label="`编辑租户 ${tenant.name}`"
                      @click="openEdit(tenant)"
                      size="sm"
                    >
                      编辑
                    </AppButton>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>
    </ListSurface>

    <el-dialog
      v-model="dialogOpen"
      :title="dialogMode === 'create' ? '新建租户' : '编辑租户'"
      width="560px"
      destroy-on-close
    >
      <el-form label-width="96px" @submit.prevent>
        <el-form-item
          v-if="dialogMode === 'create'"
          label="编码"
          :error="codeError"
        >
          <el-input
            v-model="form.code"
            placeholder="编码"
            autocomplete="off"
            @input="clearErrors"
          />
        </el-form-item>
        <el-form-item label="名称" :error="nameError">
          <el-input
            v-model="form.name"
            placeholder="名称"
            autocomplete="off"
            @input="clearErrors"
          />
        </el-form-item>
        <template v-if="dialogMode === 'create'">
          <el-form-item label="管理员用户名" :error="adminUsernameError">
            <el-input
              v-model="form.admin_username"
              placeholder="管理员用户名"
              autocomplete="off"
              @input="clearErrors"
            />
          </el-form-item>
          <el-form-item label="管理员密码" :error="adminPasswordError">
            <el-input
              v-model="form.admin_password"
              type="password"
              placeholder="管理员密码"
              autocomplete="new-password"
              show-password
              @input="clearErrors"
            />
          </el-form-item>
          <p class="dialog-warning" data-testid="tenant-admin-warning">
            将同时创建该租户的管理员账号，并授予租户管理员角色。
          </p>
        </template>
        <el-form-item v-else label="状态">
          <el-select v-model="form.status" class="status-select" aria-label="租户状态">
            <el-option label="启用" value="active" />
            <el-option label="停用" value="disabled" />
          </el-select>
        </el-form-item>
        <p v-if="formError" class="form-error" role="alert">
          {{ formError }}
        </p>
      </el-form>
      <template #footer>
        <el-button @click="closeDialog">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">
          保存
        </el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="quotaDialogOpen"
      title="租户配额"
      width="560px"
      destroy-on-close
      @closed="onQuotaDialogClosed"
    >
      <p v-if="quotaTenant" class="quota-dialog-meta">
        {{ quotaTenant.name }}
        <span class="mono">（{{ quotaTenant.code }}）</span>
      </p>

      <div v-if="quotaLoading" class="quota-loading" role="status">正在加载配额…</div>
      <el-form v-else label-width="120px" @submit.prevent>
        <el-form-item
          v-for="item in LIMIT_FIELDS"
          :key="item.field"
          :label="item.label"
          :error="quotaFieldErrors[item.field]"
        >
          <el-input
            v-model="quotaForm[item.field]"
            :placeholder="`${item.label}（留空为不限）`"
            inputmode="numeric"
            autocomplete="off"
            @input="clearQuotaErrors"
          />
        </el-form-item>
        <p class="quota-hint">留空表示不限；请输入大于等于 0 的整数。</p>
        <p v-if="quotaLoadError" class="form-error" role="alert">
          {{ quotaLoadError }}
        </p>
        <p v-if="quotaFormError" class="form-error" role="alert">
          {{ quotaFormError }}
        </p>
      </el-form>

      <template #footer>
        <el-button @click="closeQuotaDialog">取消</el-button>
        <el-button
          type="primary"
          :loading="quotaSaving"
          :disabled="quotaLoading || Boolean(quotaLoadError)"
          @click="saveQuota"
        >
          保存
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { AppButton } from "../../components/ui";
import { onMounted, onUnmounted, reactive, ref } from "vue";
import PageHeader from "../../components/common/PageHeader.vue";
import ListSurface from "../../components/common/ListSurface.vue";
import EmptyState from "../../components/common/EmptyState.vue";
import StatusPill from "../../components/bento/StatusPill.vue";
import { confirmDestructive } from "../../components/common/confirmAction";
import { tenantsApi, type Tenant } from "../../api/d3";
import { quotaApi, type QuotaLimits } from "../../api/quota";
import {
  apiErrorStatus,
  errorMessage,
  isAbortError,
} from "../../api/errors";

type TenantStatus = "active" | "disabled";

type LimitField =
  | "max_devices"
  | "max_users"
  | "max_dashboards"
  | "max_readings_per_day";

const LIMIT_FIELDS: { field: LimitField; label: string }[] = [
  { field: "max_devices", label: "设备上限" },
  { field: "max_users", label: "用户上限" },
  { field: "max_dashboards", label: "看板上限" },
  { field: "max_readings_per_day", label: "每日采集上限" },
];

const tenants = ref<Tenant[]>([]);
const loading = ref(true);
const listError = ref("");
const forbidden = ref("");
const actionMessage = ref("");
const actionError = ref("");

const dialogOpen = ref(false);
const dialogMode = ref<"create" | "edit">("create");
const editing = ref<Tenant | null>(null);
const saving = ref(false);

const form = reactive({
  code: "",
  name: "",
  admin_username: "",
  admin_password: "",
  status: "active" as TenantStatus,
});

const codeError = ref("");
const nameError = ref("");
const adminUsernameError = ref("");
const adminPasswordError = ref("");
const formError = ref("");

const quotaDialogOpen = ref(false);
const quotaTenant = ref<Tenant | null>(null);
const quotaLoading = ref(false);
const quotaSaving = ref(false);
const quotaLoadError = ref("");
const quotaFormError = ref("");
const quotaForm = reactive<Record<LimitField, string>>({
  max_devices: "",
  max_users: "",
  max_dashboards: "",
  max_readings_per_day: "",
});
const quotaFieldErrors = reactive<Record<LimitField, string>>({
  max_devices: "",
  max_users: "",
  max_dashboards: "",
  max_readings_per_day: "",
});

let listController: AbortController | null = null;
let quotaController: AbortController | null = null;

function statusLabel(status: string): string {
  if (status === "active") return "启用";
  if (status === "disabled") return "停用";
  return status;
}

function statusTone(status: string): "online" | "error" | "neutral" {
  if (status === "active") return "online";
  if (status === "disabled") return "error";
  return "neutral";
}

async function loadTenants(): Promise<void> {
  listController?.abort();
  const controller = new AbortController();
  listController = controller;
  loading.value = true;
  listError.value = "";
  forbidden.value = "";
  try {
    const data = await tenantsApi.list(controller.signal);
    if (controller.signal.aborted || listController !== controller) return;
    tenants.value = data;
  } catch (reason) {
    if (isAbortError(reason) || controller.signal.aborted) return;
    tenants.value = [];
    if (apiErrorStatus(reason) === 403) {
      // A permission failure is never an empty list: surface the server's
      // message in a dedicated notice instead of the empty-state copy.
      forbidden.value = errorMessage(reason);
    } else {
      listError.value = `租户加载失败：${errorMessage(reason)}`;
    }
  } finally {
    if (listController === controller) {
      loading.value = false;
    }
  }
}

function clearErrors(): void {
  codeError.value = "";
  nameError.value = "";
  adminUsernameError.value = "";
  adminPasswordError.value = "";
  formError.value = "";
}

function resetForm(): void {
  form.code = "";
  form.name = "";
  form.admin_username = "";
  form.admin_password = "";
  form.status = "active";
  clearErrors();
  saving.value = false;
}

function openCreate(): void {
  actionMessage.value = "";
  actionError.value = "";
  dialogMode.value = "create";
  editing.value = null;
  resetForm();
  dialogOpen.value = true;
}

function openEdit(tenant: Tenant): void {
  actionMessage.value = "";
  actionError.value = "";
  dialogMode.value = "edit";
  editing.value = tenant;
  resetForm();
  form.name = tenant.name;
  form.status = tenant.status;
  dialogOpen.value = true;
}

function closeDialog(): void {
  dialogOpen.value = false;
  editing.value = null;
}

function resetQuotaForm(): void {
  for (const item of LIMIT_FIELDS) {
    quotaForm[item.field] = "";
    quotaFieldErrors[item.field] = "";
  }
  quotaLoadError.value = "";
  quotaFormError.value = "";
  quotaSaving.value = false;
}

function fillQuotaForm(limits: QuotaLimits): void {
  for (const item of LIMIT_FIELDS) {
    const value = limits[item.field];
    quotaForm[item.field] = value === null ? "" : String(value);
  }
}

function clearQuotaErrors(): void {
  for (const item of LIMIT_FIELDS) {
    quotaFieldErrors[item.field] = "";
  }
  quotaFormError.value = "";
}

async function openQuota(tenant: Tenant): Promise<void> {
  actionMessage.value = "";
  actionError.value = "";
  quotaController?.abort();
  const controller = new AbortController();
  quotaController = controller;

  quotaTenant.value = tenant;
  resetQuotaForm();
  quotaLoading.value = true;
  quotaDialogOpen.value = true;

  try {
    const limits = await quotaApi.getTenantLimits(tenant.id, controller.signal);
    if (controller.signal.aborted || quotaController !== controller) return;
    fillQuotaForm(limits);
  } catch (reason) {
    if (isAbortError(reason) || controller.signal.aborted) return;
    const status = apiErrorStatus(reason);
    if (status === 403) {
      quotaLoadError.value = "无权设置租户配额（403）";
    } else if (status === 404) {
      quotaLoadError.value = "租户不存在，可能已被其他操作移除";
    } else {
      quotaLoadError.value = `配额加载失败：${errorMessage(reason)}`;
    }
  } finally {
    if (quotaController === controller) {
      quotaLoading.value = false;
    }
  }
}

function closeQuotaDialog(): void {
  quotaDialogOpen.value = false;
}

function onQuotaDialogClosed(): void {
  quotaController?.abort();
  quotaController = null;
  quotaTenant.value = null;
  quotaLoading.value = false;
  resetQuotaForm();
}

async function saveQuota(): Promise<void> {
  if (quotaSaving.value || quotaLoading.value || quotaLoadError.value) return;
  const tenant = quotaTenant.value;
  if (!tenant) return;

  clearQuotaErrors();
  const limits = {} as QuotaLimits;
  let valid = true;

  for (const item of LIMIT_FIELDS) {
    const raw = quotaForm[item.field].trim();
    if (!raw) {
      // Blank is an explicit request to clear the limit.
      limits[item.field] = null;
      continue;
    }
    if (!/^\d+$/.test(raw)) {
      quotaFieldErrors[item.field] = "请输入大于等于 0 的整数";
      valid = false;
      continue;
    }
    const parsed = Number(raw);
    if (!Number.isSafeInteger(parsed)) {
      quotaFieldErrors[item.field] = "数值过大，请输入有效的整数";
      valid = false;
      continue;
    }
    limits[item.field] = parsed;
  }

  if (!valid) return;

  quotaSaving.value = true;
  quotaFormError.value = "";
  try {
    // A full replacement keeps blank inputs meaningful: every limit is sent,
    // with `null` clearing the ones left empty.
    await quotaApi.setTenantLimits(tenant.id, limits);
    actionMessage.value = `已更新租户 ${tenant.name} 的配额`;
    quotaDialogOpen.value = false;
    // Re-read the list so any server-side state stays authoritative.
    await loadTenants();
  } catch (reason) {
    const status = apiErrorStatus(reason);
    if (status === 403) {
      quotaFormError.value = "无权设置租户配额（403）";
    } else if (status === 404) {
      quotaFormError.value = "租户不存在，可能已被其他操作移除";
    } else {
      quotaFormError.value = `保存失败：${errorMessage(reason)}`;
    }
  } finally {
    quotaSaving.value = false;
  }
}

function validate(): boolean {
  clearErrors();
  let valid = true;
  if (dialogMode.value === "create") {
    const code = form.code.trim();
    if (!code) {
      codeError.value = "请输入编码";
      valid = false;
    } else if (!/^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/.test(code)) {
      codeError.value = "编码需以字母或数字开头，只能包含字母、数字、点、下划线和连字符";
      valid = false;
    }
    if (!form.admin_username.trim()) {
      adminUsernameError.value = "请输入管理员用户名";
      valid = false;
    }
    if (!form.admin_password) {
      adminPasswordError.value = "请输入管理员密码";
      valid = false;
    }
  }
  if (!form.name.trim()) {
    nameError.value = "请输入名称";
    valid = false;
  }
  return valid;
}

async function confirmStatusChange(tenant: Tenant): Promise<boolean> {
  if (form.status === tenant.status) return true;
  const disabling = form.status === "disabled";
  return confirmDestructive(
    disabling
      ? `停用后该租户的账号将无法访问平台。确定要停用租户「${tenant.name}」吗？`
      : `确定要启用租户「${tenant.name}」吗？`,
    disabling ? "停用租户" : "启用租户",
    {
      confirmButtonText: disabling ? "停用" : "启用",
      cancelButtonText: "取消",
    },
  );
}

async function save(): Promise<void> {
  if (saving.value) return;
  if (!validate()) return;

  // A new attempt never inherits a banner from the previous action.
  actionMessage.value = "";
  actionError.value = "";

  const editingTenant = editing.value;
  if (dialogMode.value === "edit" && editingTenant) {
    const confirmed = await confirmStatusChange(editingTenant);
    if (!confirmed) return;
  }

  saving.value = true;
  actionError.value = "";
  try {
    if (dialogMode.value === "create") {
      const tenant = await tenantsApi.create({
        code: form.code.trim(),
        name: form.name.trim(),
        admin_username: form.admin_username.trim(),
        admin_password: form.admin_password,
      });
      actionMessage.value = `已创建租户 ${tenant.name}`;
    } else if (editingTenant) {
      const tenant = await tenantsApi.update(editingTenant.id, {
        name: form.name.trim(),
        status: form.status,
      });
      actionMessage.value = `已更新租户 ${tenant.name}`;
    }
    closeDialog();
    await loadTenants();
  } catch (reason) {
    const status = apiErrorStatus(reason);
    if (status === 409 && dialogMode.value === "create") {
      // Duplicate code and duplicate admin username are field-level conflicts.
      const message = errorMessage(reason);
      if (message.includes("用户名")) {
        adminUsernameError.value = message;
      } else {
        codeError.value = message;
      }
    } else if (status === 403) {
      formError.value = "无权管理租户（403）";
    } else if (status === 404) {
      formError.value = "租户不存在，可能已被其他操作移除";
    } else {
      formError.value = `保存失败：${errorMessage(reason)}`;
    }
  } finally {
    saving.value = false;
  }
}

onMounted(loadTenants);

onUnmounted(() => {
  listController?.abort();
  quotaController?.abort();
});
</script>

<style scoped>
.tenants-page {
  display: flex;
  flex-direction: column;
  gap: var(--page-gap);
}

.action-banner {
  margin: 0;
  padding: 9px 14px;
  border: 1px solid color-mix(in srgb, var(--red) 30%, var(--line));
  border-radius: var(--radius);
  background: color-mix(in srgb, var(--red) 6%, var(--card));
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

.tenant-code {
  color: var(--ink);
  font-weight: 600;
}

.tenant-name {
  color: var(--ink);
}

.actions-cell {
  text-align: right;
  white-space: nowrap;
}

.permission-notice {
  display: grid;
  gap: 6px;
  padding: 24px 20px;
  color: var(--muted);
  font-size: var(--text-sm);
  line-height: 1.6;
}

.permission-notice strong {
  color: var(--ink);
  font-size: var(--text-base);
}

.permission-notice p {
  margin: 0;
}

.dialog-warning {
  margin: 0 0 0 96px;
  padding: 8px 10px;
  border: 1px solid color-mix(in srgb, var(--amber) 28%, var(--line));
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--amber) 7%, var(--card));
  color: var(--muted);
  font-size: var(--text-xs);
  line-height: 1.5;
}

.status-select {
  width: 100%;
}

.form-error {
  margin: 4px 0 0;
  color: var(--red);
  font-size: var(--text-sm);
}

.quota-dialog-meta {
  margin: 0 0 14px;
  color: var(--muted);
  font-size: var(--text-sm);
}

.quota-loading {
  padding: 18px 0;
  color: var(--muted);
  font-size: var(--text-sm);
}

.quota-hint {
  margin: 0 0 0 120px;
  color: var(--muted);
  font-size: var(--text-xs);
  line-height: 1.5;
}

@media (max-width: 760px) {
  .dialog-warning {
    margin-left: 0;
  }

  .quota-hint {
    margin-left: 0;
  }
}
</style>
