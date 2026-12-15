<template>
  <div class="sso-page" data-testid="sso-page">
    <PageHeader
      title="单点登录"
      description="配置租户的 OIDC 提供方，用户可通过企业身份登录；自动创建用户时可按默认角色授权。"
    >
      <template #actions>
        <AppButton
          v-if="canWrite"
          type="button"
          data-testid="sso-open-create"
          @click="openCreate"
          variant="primary" size="md"
        >
          新建提供方
        </AppButton>
      </template>
    </PageHeader>

    <p
      v-if="actionMessage"
      class="action-banner is-success"
      role="status"
      data-testid="sso-action-message"
    >
      {{ actionMessage }}
    </p>
    <p
      v-if="actionError"
      class="action-banner"
      role="alert"
      data-testid="sso-action-error"
    >
      {{ actionError }}
    </p>

    <ListSurface>
      <template #toolbar>
        <span class="toolbar-count">共 {{ providers.length }} 个提供方</span>
      </template>

      <div v-if="forbidden" class="permission-notice" role="alert">
        <strong>需要租户级用户管理权限</strong>
        <p>服务端返回：{{ forbidden }}。当前账号无法管理 SSO 提供方。</p>
      </div>

      <template v-else>
        <div v-if="loading" class="table-state" role="status">正在加载 SSO 提供方…</div>
        <p v-else-if="listError" class="table-error" role="alert">
          <span>{{ listError }}</span>
          <AppButton type="button" @click="loadProviders" size="sm">重试</AppButton>
        </p>
        <EmptyState
          v-else-if="providers.length === 0"
          title="暂无 SSO 提供方"
          description="创建后登录页会出现对应的单点登录按钮。"
        />

        <div v-else class="table-scroll">
          <table class="data-table">
            <caption class="sr-only">SSO 提供方列表</caption>
            <thead>
              <tr>
                <th scope="col">编码</th>
                <th scope="col">名称</th>
                <th scope="col">Issuer</th>
                <th scope="col">默认角色</th>
                <th scope="col">自动创建</th>
                <th scope="col">状态</th>
                <th scope="col">客户端密钥</th>
                <th scope="col">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="provider in providers" :key="provider.id" data-testid="sso-provider-row">
                <td class="mono provider-code" data-testid="sso-provider-code">
                  {{ provider.code }}
                </td>
                <td class="provider-name" data-testid="sso-provider-name">
                  {{ provider.name }}
                </td>
                <td class="issuer-cell" :title="provider.issuer">{{ provider.issuer }}</td>
                <td class="mono" data-testid="sso-provider-role">
                  {{ provider.default_role_code || "—" }}
                </td>
                <td data-testid="sso-provider-auto-create">
                  {{ provider.auto_create_users ? "是" : "否" }}
                </td>
                <td>
                  <StatusText
                    :label="provider.enabled ? '启用' : '停用'"
                    :tone="provider.enabled ? 'online' : 'neutral'"
                  />
                </td>
                <td data-testid="sso-provider-secret">
                  {{ provider.has_client_secret ? "已配置" : "未配置" }}
                </td>
                <td class="actions-cell">
                  <AppButton
                    type="button"
                    data-testid="sso-test"
                    :disabled="testLoadingId !== null"
                    :aria-label="`测试提供方 ${provider.name}`"
                    @click="runTest(provider)"
                    size="sm"
                  >
                    测试
                  </AppButton>
                  <AppButton
                    v-if="canWrite"
                    type="button"
                    data-testid="sso-edit"
                    :aria-label="`编辑提供方 ${provider.name}`"
                    @click="openEdit(provider)"
                    size="sm"
                  >
                    编辑
                  </AppButton>
                  <AppButton
                    v-if="canWrite"
                    type="button"
                    data-testid="sso-delete"
                    :disabled="deletingId !== null"
                    :aria-label="`删除提供方 ${provider.name}`"
                    @click="removeProvider(provider)"
                    variant="danger" size="sm"
                  >
                    {{ deletingId === provider.id ? "删除中…" : "删除" }}
                  </AppButton>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>
    </ListSurface>

    <el-dialog
      v-model="dialogOpen"
      :title="dialogMode === 'create' ? '新建 SSO 提供方' : '编辑 SSO 提供方'"
      width="640px"
      :close-on-click-modal="false"
      data-testid="sso-dialog"
      @closed="resetForm"
    >
      <el-form label-width="126px" @submit.prevent>
        <el-form-item label="编码" :error="errors.code">
          <el-input
            v-model="form.code"
            maxlength="64"
            placeholder="例如 corp-oidc"
            :disabled="saving"
            data-testid="sso-code-input"
            @input="errors.code = ''"
          />
        </el-form-item>
        <el-form-item label="名称" :error="errors.name">
          <el-input
            v-model="form.name"
            maxlength="128"
            placeholder="登录按钮显示的名称"
            :disabled="saving"
            data-testid="sso-name-input"
            @input="errors.name = ''"
          />
        </el-form-item>
        <el-form-item label="Issuer" :error="errors.issuer">
          <el-input
            v-model="form.issuer"
            maxlength="512"
            placeholder="https://idp.example.com"
            :disabled="saving"
            data-testid="sso-issuer-input"
            @input="errors.issuer = ''"
          />
          <p class="field-hint">
            平台会读取 Issuer 下的 .well-known/openid-configuration。
          </p>
        </el-form-item>
        <el-form-item label="Client ID" :error="errors.client_id">
          <el-input
            v-model="form.client_id"
            maxlength="255"
            placeholder="OIDC 客户端 ID"
            :disabled="saving"
            data-testid="sso-client-id-input"
            @input="errors.client_id = ''"
          />
        </el-form-item>
        <el-form-item label="Client Secret" :error="errors.client_secret">
          <el-input
            v-model="form.client_secret"
            type="password"
            show-password
            autocomplete="new-password"
            :placeholder="
              dialogMode === 'edit'
                ? '留空保持现有密钥'
                : 'OIDC 客户端密钥'
            "
            :disabled="saving"
            data-testid="sso-client-secret-input"
            @input="errors.client_secret = ''"
          />
          <p v-if="dialogMode === 'edit'" class="field-hint">
            密钥不会回显；留空即保留当前密钥。
          </p>
        </el-form-item>
        <el-form-item label="Scopes" :error="errors.scopes">
          <el-input
            v-model="form.scopes"
            maxlength="255"
            placeholder="openid email profile"
            :disabled="saving"
            data-testid="sso-scopes-input"
            @input="errors.scopes = ''"
          />
        </el-form-item>
        <el-form-item label="默认角色" :error="errors.default_role_code">
          <el-input
            v-model="form.default_role_code"
            maxlength="64"
            placeholder="可选，如 viewer"
            :disabled="saving"
            data-testid="sso-default-role-input"
            @input="errors.default_role_code = ''"
          />
          <p class="field-hint">
            自动创建的用户会获得该角色；留空表示不自动授权。
          </p>
        </el-form-item>
        <el-form-item label="自动创建用户">
          <el-switch
            v-model="form.auto_create_users"
            data-testid="sso-auto-create"
          />
        </el-form-item>
        <el-form-item label="启用">
          <el-switch v-model="form.enabled" data-testid="sso-enabled" />
        </el-form-item>
        <p
          v-if="formError"
          class="form-error"
          role="alert"
          data-testid="sso-form-error"
        >
          {{ formError }}
        </p>
      </el-form>
      <template #footer>
        <el-button :disabled="saving" @click="closeDialog">取消</el-button>
        <el-button
          type="primary"
          :loading="saving"
          data-testid="sso-submit"
          @click="save"
        >
          保存
        </el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="testOpen"
      title="连接测试"
      width="560px"
      data-testid="sso-test-dialog"
    >
      <p v-if="testProviderName" class="test-meta">
        提供方：{{ testProviderName }}
      </p>
      <div v-if="testLoadingId !== null" class="test-loading" role="status">
        正在读取 OIDC 发现文档…
      </div>
      <div
        v-else-if="testResult"
        class="test-result"
        data-testid="sso-test-result"
      >
        <p v-if="testResult.ok" class="test-ok">连接成功</p>
        <p v-else class="test-failed" data-testid="sso-test-error">
          {{ testResult.error || "OIDC 发现失败" }}
        </p>
        <dl>
          <div>
            <dt>Issuer</dt>
            <dd class="mono">{{ testResult.issuer }}</dd>
          </div>
          <div>
            <dt>authorization_endpoint</dt>
            <dd class="mono">
              {{ testResult.authorization_endpoint || "—" }}
            </dd>
          </div>
          <div>
            <dt>token_endpoint</dt>
            <dd class="mono">{{ testResult.token_endpoint || "—" }}</dd>
          </div>
        </dl>
      </div>
      <p v-else-if="testError" class="form-error" role="alert">
        {{ testError }}
      </p>
      <template #footer>
        <el-button @click="testOpen = false">关闭</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { AppButton } from "../../components/ui";
import { computed, onMounted, onUnmounted, reactive, ref } from "vue";
import PageHeader from "../../components/common/PageHeader.vue";
import ListSurface from "../../components/common/ListSurface.vue";
import EmptyState from "../../components/common/EmptyState.vue";
import StatusText from "../../components/common/StatusText.vue";
import { confirmDestructive } from "../../components/common/confirmAction";
import {
  ssoApi,
  type SsoProvider,
  type SsoProviderTestResult,
  type SsoProviderUpdateBody,
} from "../../api/sso";
import {
  apiErrorStatus,
  errorMessage,
  isAbortError,
} from "../../api/errors";
import { useAuthStore } from "../../stores/auth";

const auth = useAuthStore();
const canWrite = computed(() => auth.can("iam.user.write"));

const providers = ref<SsoProvider[]>([]);
const loading = ref(false);
const listError = ref("");
const forbidden = ref("");
const actionMessage = ref("");
const actionError = ref("");
const deletingId = ref<number | null>(null);

const dialogOpen = ref(false);
const dialogMode = ref<"create" | "edit">("create");
const editing = ref<SsoProvider | null>(null);
const saving = ref(false);
const formError = ref("");

const form = reactive({
  code: "",
  name: "",
  issuer: "",
  client_id: "",
  client_secret: "",
  scopes: "openid email profile",
  default_role_code: "",
  auto_create_users: true,
  enabled: true,
});

const errors = reactive({
  code: "",
  name: "",
  issuer: "",
  client_id: "",
  client_secret: "",
  scopes: "",
  default_role_code: "",
});

const testOpen = ref(false);
const testLoadingId = ref<number | null>(null);
const testProviderName = ref("");
const testResult = ref<SsoProviderTestResult | null>(null);
const testError = ref("");

let listController: AbortController | null = null;

async function loadProviders(): Promise<void> {
  listController?.abort();
  const controller = new AbortController();
  listController = controller;
  loading.value = true;
  listError.value = "";
  forbidden.value = "";
  try {
    const data = await ssoApi.list(controller.signal);
    if (controller.signal.aborted || listController !== controller) return;
    providers.value = data;
  } catch (reason) {
    if (isAbortError(reason) || controller.signal.aborted) return;
    providers.value = [];
    if (apiErrorStatus(reason) === 403) {
      forbidden.value = errorMessage(reason);
    } else {
      listError.value = `SSO 提供方加载失败：${errorMessage(reason)}`;
    }
  } finally {
    if (listController === controller) loading.value = false;
  }
}

function resetErrors(): void {
  for (const key of Object.keys(errors) as (keyof typeof errors)[]) {
    errors[key] = "";
  }
  formError.value = "";
}

function resetForm(): void {
  form.code = "";
  form.name = "";
  form.issuer = "";
  form.client_id = "";
  form.client_secret = "";
  form.scopes = "openid email profile";
  form.default_role_code = "";
  form.auto_create_users = true;
  form.enabled = true;
  resetErrors();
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

function openEdit(provider: SsoProvider): void {
  actionMessage.value = "";
  actionError.value = "";
  dialogMode.value = "edit";
  editing.value = provider;
  resetForm();
  form.code = provider.code;
  form.name = provider.name;
  form.issuer = provider.issuer;
  form.client_id = provider.client_id;
  form.scopes = provider.scopes || "openid email profile";
  form.default_role_code = provider.default_role_code ?? "";
  form.auto_create_users = provider.auto_create_users;
  form.enabled = provider.enabled;
  dialogOpen.value = true;
}

function closeDialog(): void {
  dialogOpen.value = false;
  editing.value = null;
}

function validIssuer(value: string): boolean {
  try {
    const parsed = new URL(value);
    return (
      (parsed.protocol === "http:" || parsed.protocol === "https:") &&
      Boolean(parsed.hostname) &&
      !parsed.username &&
      !parsed.password &&
      !parsed.search &&
      !parsed.hash
    );
  } catch {
    return false;
  }
}

function validate(): boolean {
  resetErrors();
  let valid = true;
  const code = form.code.trim();
  if (!code) {
    errors.code = "请输入编码";
    valid = false;
  } else if (!/^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/.test(code)) {
    errors.code = "编码需以字母或数字开头，只能包含字母、数字、点、下划线和连字符";
    valid = false;
  }
  if (!form.name.trim()) {
    errors.name = "请输入名称";
    valid = false;
  }
  if (!form.issuer.trim()) {
    errors.issuer = "请输入 Issuer";
    valid = false;
  } else if (!validIssuer(form.issuer.trim())) {
    errors.issuer = "Issuer 必须是 http/https URL，且不含查询参数或片段";
    valid = false;
  }
  if (!form.client_id.trim()) {
    errors.client_id = "请输入 Client ID";
    valid = false;
  }
  if (dialogMode.value === "create" && !form.client_secret.trim()) {
    errors.client_secret = "请输入 Client Secret";
    valid = false;
  }
  if (!form.scopes.trim()) {
    errors.scopes = "请输入 Scopes";
    valid = false;
  }
  return valid;
}

function updateBody(): SsoProviderUpdateBody {
  const body: SsoProviderUpdateBody = {
    code: form.code.trim(),
    name: form.name.trim(),
    issuer: form.issuer.trim(),
    client_id: form.client_id.trim(),
    scopes: form.scopes.trim(),
    default_role_code: form.default_role_code.trim() || null,
    auto_create_users: form.auto_create_users,
    enabled: form.enabled,
  };
  // A blank secret means "keep the stored one", so the field is omitted
  // rather than sent as an empty string (which the backend would reject).
  if (form.client_secret.trim()) {
    body.client_secret = form.client_secret;
  }
  return body;
}

async function save(): Promise<void> {
  if (saving.value) return;
  if (!validate()) return;

  actionMessage.value = "";
  actionError.value = "";
  saving.value = true;
  try {
    if (dialogMode.value === "create") {
      const created = await ssoApi.create({
        code: form.code.trim(),
        name: form.name.trim(),
        issuer: form.issuer.trim(),
        client_id: form.client_id.trim(),
        client_secret: form.client_secret,
        scopes: form.scopes.trim(),
        default_role_code: form.default_role_code.trim() || null,
        auto_create_users: form.auto_create_users,
        enabled: form.enabled,
      });
      actionMessage.value = `已创建 SSO 提供方 ${created.name}`;
    } else if (editing.value) {
      const updated = await ssoApi.update(editing.value.id, updateBody());
      actionMessage.value = `已更新 SSO 提供方 ${updated.name}`;
    }
    closeDialog();
    await loadProviders();
  } catch (reason) {
    const status = apiErrorStatus(reason);
    if (status === 409) {
      errors.code = errorMessage(reason);
    } else if (status === 403) {
      formError.value = "无权管理 SSO 提供方（403）";
    } else {
      formError.value = `保存失败：${errorMessage(reason)}`;
    }
  } finally {
    saving.value = false;
  }
}

async function removeProvider(provider: SsoProvider): Promise<void> {
  const confirmed = await confirmDestructive(
    `删除后，使用「${provider.name}」登录的用户将无法通过该提供方进入平台。确定要删除吗？`,
    "删除 SSO 提供方",
    { confirmButtonText: "删除", cancelButtonText: "取消" },
  );
  if (!confirmed) return;

  actionMessage.value = "";
  actionError.value = "";
  deletingId.value = provider.id;
  try {
    await ssoApi.remove(provider.id);
    actionMessage.value = `已删除 SSO 提供方 ${provider.name}`;
    await loadProviders();
  } catch (reason) {
    actionError.value = `删除失败：${errorMessage(reason)}`;
  } finally {
    deletingId.value = null;
  }
}

async function runTest(provider: SsoProvider): Promise<void> {
  testOpen.value = true;
  testProviderName.value = provider.name;
  testResult.value = null;
  testError.value = "";
  testLoadingId.value = provider.id;
  try {
    testResult.value = await ssoApi.test(provider.id);
  } catch (reason) {
    testError.value = `测试失败：${errorMessage(reason)}`;
  } finally {
    testLoadingId.value = null;
  }
}

onMounted(loadProviders);

onUnmounted(() => {
  listController?.abort();
});
</script>

<style scoped>
.sso-page {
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

.provider-code {
  color: var(--ink);
  font-weight: 600;
  white-space: nowrap;
}

.provider-name {
  color: var(--ink);
  white-space: nowrap;
}

.issuer-cell {
  max-width: 280px;
  overflow-wrap: anywhere;
  color: var(--muted);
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
  font-size: 12px;
  line-height: 1.6;
}

.permission-notice strong {
  color: var(--ink);
  font-size: 13px;
}

.permission-notice p {
  margin: 0;
}

.field-hint {
  width: 100%;
  margin: 4px 0 0;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.5;
}

.form-error {
  margin: 4px 0 0;
  color: var(--red);
  font-size: 12px;
}

.test-meta {
  margin: 0 0 12px;
  color: var(--muted);
  font-size: 12px;
}

.test-loading {
  padding: 16px 0;
  color: var(--muted);
  font-size: 12px;
}

.test-ok {
  margin: 0 0 12px;
  color: var(--green);
  font-size: 13px;
  font-weight: 600;
}

.test-failed {
  margin: 0 0 12px;
  color: var(--red);
  font-size: 13px;
}

.test-result dl {
  display: grid;
  gap: 10px;
  margin: 0;
}

.test-result dl > div {
  display: grid;
  gap: 2px;
}

.test-result dt {
  color: var(--muted);
  font-size: 12px;
}

.test-result dd {
  margin: 0;
  overflow-wrap: anywhere;
  color: var(--ink);
  font-size: 12px;
}

.mono {
  font-family: var(--font-mono);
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

.app-button + .app-button { margin-left: 6px; }
</style>
