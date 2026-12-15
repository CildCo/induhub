<template>
  <div data-testid="device-commands">
    <div class="tab-sections">
      <BentoCard variant="section"
        v-if="auth.can('device.command.write')"
        title="下发命令"
      >
        <p
          v-if="inactiveReason"
          class="disabled-note"
          role="status"
          data-testid="command-disabled-reason"
        >
          {{ inactiveReason }}
        </p>

        <div class="command-form" data-testid="command-form">
          <div class="form-field">
            <label class="control-label" for="command-service">服务</label>
            <el-select
              v-if="services.length > 0"
              id="command-service"
              v-model="service"
              class="service-select"
              placeholder="选择服务"
              :disabled="formDisabled"
              data-testid="command-service-select"
            >
              <el-option
                v-for="option in services"
                :key="option.key"
                :label="option.name"
                :value="option.key"
              />
            </el-select>
            <el-input
              v-else
              id="command-service"
              v-model="service"
              class="filter-input mono"
              placeholder="物模型未定义服务，请输入服务标识"
              autocomplete="off"
              spellcheck="false"
              :disabled="formDisabled"
              data-testid="command-service-input"
            />
          </div>

          <div class="form-field">
            <label class="control-label" for="command-expires-at">
              过期时间（可选）
            </label>
            <el-date-picker
              id="command-expires-at"
              v-model="expiresAt"
              class="expires-picker"
              type="datetime"
              placeholder="留空使用默认超时"
              value-format="YYYY-MM-DDTHH:mm:ssZ"
              :disabled="formDisabled"
              data-testid="command-expires-at"
            />
          </div>
        </div>

        <div v-if="useParamForm" class="param-form" data-testid="command-param-form">
          <div
            v-for="field in inputFields"
            :key="field.key"
            class="param-field"
          >
            <label class="control-label" :for="`command-param-${field.key}`">
              {{ field.name }}
              <span v-if="field.unit" class="param-unit">（{{ field.unit }}）</span>
              <span v-if="field.required" class="param-required">*</span>
            </label>
            <el-select
              v-if="field.type === 'boolean'"
              :id="`command-param-${field.key}`"
              v-model="paramValues[field.key]"
              clearable
              placeholder="未设置"
              :disabled="formDisabled"
              :data-testid="`command-param-${field.key}`"
            >
              <el-option label="是" :value="true" />
              <el-option label="否" :value="false" />
            </el-select>
            <el-select
              v-else-if="field.type === 'enum' && field.values?.length"
              :id="`command-param-${field.key}`"
              v-model="paramValues[field.key]"
              clearable
              placeholder="请选择"
              :disabled="formDisabled"
              :data-testid="`command-param-${field.key}`"
            >
              <el-option
                v-for="value in field.values"
                :key="value"
                :label="value"
                :value="value"
              />
            </el-select>
            <el-input
              v-else
              :id="`command-param-${field.key}`"
              v-model="paramValues[field.key]"
              :placeholder="field.required ? '必填' : '可选'"
              :disabled="formDisabled"
              :data-testid="`command-param-${field.key}`"
            />
          </div>
        </div>
        <JsonEditor
          v-else
          v-model="params"
          label="命令参数（JSON 对象）"
          :rows="8"
          placeholder='{"mode":"eco"}'
          :disabled="formDisabled"
          data-testid="command-params"
          @parse-error="syntaxError = $event"
        />

        <AppButton
          v-if="inputFields.length > 0"
          type="button"
          data-testid="command-params-advanced"
          @click="advanced = !advanced"
          variant="ghost" size="sm"
          class="form-toggle"
        >
          {{ useParamForm ? "高级：直接编辑 JSON" : "用表单填写参数" }}
        </AppButton>

        <p
          v-if="displayedError"
          class="form-error"
          role="alert"
          data-testid="command-form-error"
        >
          {{ displayedError }}
        </p>

        <div v-if="approvalRequired" class="approval-callout">
          <p>该命令需要审批，审批通过后才能在审批中心执行。</p>
          <AppButton
            v-if="!approvalCreated"
            size="sm"
            :loading="approvalBusy"
            data-testid="command-request-approval"
            @click="requestApproval"
          >
            提交命令审批
          </AppButton>
          <span v-else class="approval-done">审批已提交。</span>
        </div>

        <div class="action-row">
          <AppButton
            type="button"
            data-testid="submit-command"
            :disabled="submitting || pending || formDisabled"
            @click="submit"
            variant="primary" size="md"
          >
            下发命令
          </AppButton>
          <span v-if="submitting || pending" class="pending-note">
            正在提交…
          </span>
        </div>
      </BentoCard>

      <BentoCard variant="section" title="命令联锁">
        <p class="interlock-hint">
          联锁读取设备最新点位；条件成立时阻断命令或要求审批。
        </p>
        <div class="interlock-list">
          <div v-for="item in commandInterlocks" :key="item.id" class="interlock-row">
            <span class="mono">{{ item.service === "*" ? "全部命令" : item.service }}</span>
            <span class="muted">{{ item.source_point_code }} {{ item.operator }} {{ item.threshold }}</span>
            <span class="muted">{{ item.action === "block" ? "阻断" : "要求审批" }}</span>
            <span v-if="item.message" class="muted">{{ item.message }}</span>
            <AppButton size="sm" @click="removeInterlock(item.id)">删除</AppButton>
          </div>
          <p v-if="commandInterlocks.length === 0" class="muted">暂无命令联锁</p>
        </div>
        <div class="interlock-form">
          <el-input v-model="interlockForm.service" size="small" placeholder="服务，* 表示全部" />
          <el-input v-model="interlockForm.source_point_code" size="small" placeholder="源点位" />
          <el-select v-model="interlockForm.operator" size="small">
            <el-option label=">" value="gt" />
            <el-option label="≥" value="gte" />
            <el-option label="<" value="lt" />
            <el-option label="≤" value="lte" />
            <el-option label="=" value="eq" />
            <el-option label="≠" value="ne" />
          </el-select>
          <el-input-number v-model="interlockForm.threshold" size="small" :step="1" />
          <el-select v-model="interlockForm.action" size="small">
            <el-option label="阻断" value="block" />
            <el-option label="要求审批" value="approval" />
          </el-select>
          <el-input v-model="interlockForm.message" size="small" placeholder="提示" />
          <AppButton size="sm" :loading="interlockBusy" @click="addInterlock">添加</AppButton>
        </div>
        <p v-if="interlockError" class="form-error" role="alert">{{ interlockError }}</p>
      </BentoCard>

      <BentoCard variant="section" title="命令记录">
        <div
          v-if="loading"
          class="commands-skeleton"
          role="status"
          data-testid="commands-loading"
        >
          <span
            v-for="line in 4"
            :key="line"
            class="skeleton-bar"
            :style="{ width: ['92%', '78%', '85%', '66%'][line - 1] }"
          />
          <span class="sr-only">正在加载命令</span>
        </div>

        <div
          v-else-if="error"
          class="inline-error"
          role="alert"
          data-testid="commands-error"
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
            v-if="commands.length === 0"
            class="state-block"
            role="status"
            aria-live="polite"
            data-testid="commands-empty"
          >
            暂无命令
          </p>

          <template v-else>
            <div class="table-scroll">
              <table class="data-table command-table" data-testid="command-table">
                <caption class="sr-only">命令记录</caption>
                <thead>
                  <tr>
                    <th scope="col">命令 ID</th>
                    <th scope="col">服务</th>
                    <th scope="col">状态</th>
                    <th scope="col">请求时间</th>
                    <th scope="col">重试</th>
                    <th scope="col">详情</th>
                    <th scope="col">操作</th>
                  </tr>
                </thead>
                <tbody>
                  <tr
                    v-for="command in commands"
                    :key="command.id"
                    data-testid="command-row"
                  >
                    <td class="command-id mono" :title="command.command_id">
                      {{ shortCommandId(command.command_id) }}
                    </td>
                    <td class="service-cell mono">{{ command.service }}</td>
                    <td>
                      <span data-testid="command-status">
                        <StatusText
                          :label="commandStatusLabel(command.status)"
                          :tone="commandStatusTone(command.status) as any"
                        />
                      </span>
                    </td>
                    <td class="muted">
                      {{ formatReadingTime(command.requested_at) }}
                    </td>
                    <td class="muted mono">{{ command.retries }}</td>
                    <td class="details-cell">
                      <details>
                        <summary data-testid="command-details-toggle">
                          详情
                        </summary>
                        <dl class="detail-list">
                          <div class="detail-row">
                            <dt>命令 ID</dt>
                            <dd class="mono">{{ command.command_id }}</dd>
                          </div>
                          <div class="detail-row">
                            <dt>参数</dt>
                            <dd>
                              <pre
                                class="json-block"
                                data-testid="command-params-json"
                              >{{ prettyJson(command.params) }}</pre>
                            </dd>
                          </div>
                          <div class="detail-row">
                            <dt>响应</dt>
                            <dd>
                              <pre
                                v-if="command.response"
                                class="json-block"
                                data-testid="command-response-json"
                              >{{ prettyJson(command.response) }}</pre>
                              <span v-else class="muted">—</span>
                            </dd>
                          </div>
                          <div class="detail-row">
                            <dt>错误</dt>
                            <dd data-testid="command-error-text">
                              {{ command.error ?? "—" }}
                            </dd>
                          </div>
                          <div class="detail-row">
                            <dt>响应时间</dt>
                            <dd data-testid="command-responded-at">
                              {{
                                command.responded_at
                                  ? formatReadingTime(command.responded_at)
                                  : "—"
                              }}
                            </dd>
                          </div>
                          <div class="detail-row">
                            <dt>过期时间</dt>
                            <dd>
                              {{
                                command.expires_at
                                  ? formatReadingTime(command.expires_at)
                                  : "—"
                              }}
                            </dd>
                          </div>
                          <div class="detail-row">
                            <dt>幂等键</dt>
                            <dd
                              class="mono"
                              data-testid="command-idempotency-key"
                            >
                              {{ command.idempotency_key ?? "—" }}
                            </dd>
                          </div>
                        </dl>
                      </details>
                    </td>
                    <td>
                      <AppButton
                        v-if="
                          auth.can('device.command.write') &&
                          canCancelCommand(command.status)
                        "
                        type="button"
                        data-testid="cancel-command"
                        :disabled="cancellingId !== null || submitting"
                        @click="confirmCancel(command)"
                        variant="danger" size="md"
                      >
                        取消
                      </AppButton>
                      <span
                        v-else-if="auth.can('device.command.write')"
                        class="muted"
                        >—</span
                      >
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>

            <p class="limit-note">
              仅显示最近 {{ COMMAND_LIMIT }} 条命令
            </p>
          </template>
        </template>
      </BentoCard>
    </div>
  </div>
</template>

<script setup lang="ts">
import { AppButton } from "../../../components/ui";
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import BentoCard from "../../../components/bento/BentoCard.vue";
import StatusText from "../../../components/common/StatusText.vue";
import JsonEditor from "../../../components/common/JsonEditor.vue";
import { confirmDestructive } from "../../../components/common/confirmAction";
import { approvalsApi } from "../../../api/approvals";
import {
  commandInterlocksApi,
  type CommandInterlock,
} from "../../../api/collectors";
import { errorMessage } from "../../../api/errors";
import { useAuthStore } from "../../../stores/auth";
import type { Command, CommandCreateBody } from "../../../api/d2";
import {
  canCancelCommand,
  COMMAND_LIMIT,
  commandStatusLabel,
  commandStatusTone,
  formatReadingTime,
  prettyJson,
  type CommandInputField,
  type CommandServiceOption,
} from "../useDeviceDetail";

const props = withDefaults(
  defineProps<{
    deviceId: number;
    lifecycleStatus?: string;
    services: CommandServiceOption[];
    commands: Command[];
    loading?: boolean;
    error?: string;
    pending?: boolean;
  }>(),
  { lifecycleStatus: "active", loading: false, error: "", pending: false },
);

const emit = defineEmits<{
  (
    event: "create",
    body: CommandCreateBody,
    idempotencyKey: string,
    done: (error: string) => void,
  ): void;
  (event: "cancel", command: Command, done: (error: string) => void): void;
  (event: "retry"): void;
}>();

const service = ref("");
const params = ref("{}");
const advanced = ref(false);
const paramValues = ref<Record<string, unknown>>({});
const expiresAt = ref<string | null>("");
const syntaxError = ref("");
const formError = ref("");
const actionError = ref("");
const submitting = ref(false);
const cancellingId = ref<number | null>(null);
const approvalRequired = ref(false);
const approvalCreated = ref(false);
const approvalBusy = ref(false);
const commandInterlocks = ref<CommandInterlock[]>([]);
const interlockBusy = ref(false);
const interlockError = ref("");
const interlockForm = reactive({
  service: "*",
  source_point_code: "",
  operator: "gt" as CommandInterlock["operator"],
  threshold: 0,
  action: "block" as CommandInterlock["action"],
  message: "",
  enabled: true,
});
const auth = useAuthStore();
/**
 * One idempotency key per submit attempt. A completed attempt (success or
 * failure) rotates it so the next attempt is genuinely new; the key is never
 * regenerated by reactive re-renders or intermediate keystrokes.
 */
const idempotencyKey = ref(newIdempotencyKey());
/** Ignore late mutation callbacks once this component no longer exists. */
let disposed = false;

const displayedError = computed(() => formError.value || syntaxError.value);

const selectedService = computed(() =>
  props.services.find((option) => option.key === service.value) ?? null,
);

const inputFields = computed<CommandInputField[]>(
  () => selectedService.value?.inputs ?? [],
);

const FORM_TYPES = new Set(["number", "integer", "boolean", "string", "enum"]);

/** Services without inputs, or with object-typed inputs, keep the JSON editor. */
const useParamForm = computed(
  () =>
    !advanced.value &&
    inputFields.value.length > 0 &&
    inputFields.value.every((field) => FORM_TYPES.has(field.type)),
);

watch(service, () => {
  formError.value = "";
  resetParamValues();
});

function resetParamValues(): void {
  const next: Record<string, unknown> = {};
  for (const field of inputFields.value) {
    next[field.key] = undefined;
  }
  paramValues.value = next;
}

function collectFormParams(): Record<string, unknown> | null {
  const result: Record<string, unknown> = {};
  for (const field of inputFields.value) {
    const raw = paramValues.value[field.key];
    const empty =
      raw === undefined ||
      raw === null ||
      (typeof raw === "string" && raw.trim() === "");
    if (empty) {
      if (field.required) {
        formError.value = `请填写${field.name}`;
        return null;
      }
      continue;
    }
    if (field.type === "number" || field.type === "integer") {
      const numeric = Number(raw);
      if (!Number.isFinite(numeric)) {
        formError.value = `${field.name}需要数字`;
        return null;
      }
      if (field.type === "integer" && !Number.isInteger(numeric)) {
        formError.value = `${field.name}需要整数`;
        return null;
      }
      if (field.min !== undefined && numeric < field.min) {
        formError.value = `${field.name}不能小于 ${field.min}`;
        return null;
      }
      if (field.max !== undefined && numeric > field.max) {
        formError.value = `${field.name}不能大于 ${field.max}`;
        return null;
      }
      result[field.key] = numeric;
    } else if (field.type === "boolean") {
      result[field.key] = raw === true;
    } else {
      result[field.key] = String(raw);
    }
  }
  formError.value = "";
  return result;
}

/** The backend rejects commands unless the device is active. */
const inactiveReason = computed(() => {
  switch (props.lifecycleStatus) {
    case "active":
      return "";
    case "pre_registered":
      return "设备未激活，激活后才能下发命令";
    case "disabled":
      return "已停用设备不可下发命令";
    case "retired":
      return "已退役设备不可下发命令";
    default:
      return "设备状态未知，暂不可下发命令";
  }
});

const formDisabled = computed(() => Boolean(inactiveReason.value));

watch(
  () => props.deviceId,
  () => resetForm(),
);

watch(params, () => {
  formError.value = "";
});

onBeforeUnmount(() => {
  disposed = true;
});

function resetForm(): void {
  service.value = "";
  params.value = "{}";
  advanced.value = false;
  paramValues.value = {};
  expiresAt.value = "";
  syntaxError.value = "";
  formError.value = "";
  actionError.value = "";
  submitting.value = false;
  cancellingId.value = null;
  idempotencyKey.value = newIdempotencyKey();
}

function newIdempotencyKey(): string {
  if (
    typeof crypto !== "undefined" &&
    typeof crypto.randomUUID === "function"
  ) {
    return crypto.randomUUID();
  }
  // Non-secure contexts have no randomUUID; a collision-resistant fallback is
  // still generated for the single request this key is used by.
  return `cmd-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

function shortCommandId(commandId: string): string {
  return commandId.length > 12 ? `${commandId.slice(0, 12)}…` : commandId;
}

function parseParams(): Record<string, unknown> | null {
  const text = params.value;
  if (!text.trim()) {
    formError.value = "JSON 不能为空";
    return null;
  }
  let parsed: unknown;
  try {
    parsed = JSON.parse(text);
  } catch (reason) {
    formError.value = `JSON 语法错误：${
      reason instanceof Error ? reason.message : "无法解析"
    }`;
    return null;
  }
  if (parsed === null || typeof parsed !== "object" || Array.isArray(parsed)) {
    formError.value = "命令参数必须是 JSON 对象";
    return null;
  }
  formError.value = "";
  return parsed as Record<string, unknown>;
}

function submit(): void {
  if (submitting.value || props.pending || formDisabled.value) return;
  const trimmedService = service.value.trim();
  if (!trimmedService) {
    formError.value =
      props.services.length > 0 ? "请选择服务" : "请输入服务标识";
    return;
  }
  const parsed = useParamForm.value ? collectFormParams() : parseParams();
  // Invalid parameters block the request entirely.
  if (!parsed) return;

  const attemptKey = idempotencyKey.value;
  submitting.value = true;
  actionError.value = "";
  approvalRequired.value = false;
  approvalCreated.value = false;
  // Bind this attempt to its device: a late callback after a param-only
  // navigation must not write an error into another device's form.
  const submitDeviceId = props.deviceId;
  emit(
    "create",
    {
      service: trimmedService,
      params: parsed,
      expires_at: expiresAt.value ? expiresAt.value : null,
    },
    attemptKey,
    (error: string) => {
      if (disposed || props.deviceId !== submitDeviceId) return;
      submitting.value = false;
      // The attempt has settled; rotate the key for the next submit.
      idempotencyKey.value = newIdempotencyKey();
      if (error) {
        formError.value = error;
        approvalRequired.value = error.includes("需要审批");
        return;
      }
      params.value = "{}";
      resetParamValues();
      expiresAt.value = "";
      syntaxError.value = "";
      formError.value = "";
    },
  );
}

async function loadInterlocks(): Promise<void> {
  try {
    commandInterlocks.value = await commandInterlocksApi.list(props.deviceId);
  } catch (err) {
    interlockError.value = errorMessage(err);
  }
}

async function addInterlock(): Promise<void> {
  if (!interlockForm.source_point_code.trim()) {
    interlockError.value = "请填写源点位";
    return;
  }
  interlockBusy.value = true;
  interlockError.value = "";
  try {
    await commandInterlocksApi.create(props.deviceId, { ...interlockForm });
    interlockForm.source_point_code = "";
    interlockForm.message = "";
    await loadInterlocks();
  } catch (err) {
    interlockError.value = errorMessage(err);
  } finally {
    interlockBusy.value = false;
  }
}

async function removeInterlock(id: number): Promise<void> {
  try {
    await commandInterlocksApi.remove(props.deviceId, id);
    await loadInterlocks();
  } catch (err) {
    interlockError.value = errorMessage(err);
  }
}

async function requestApproval(): Promise<void> {
  if (approvalBusy.value) return;
  const trimmedService = service.value.trim();
  if (!trimmedService) {
    formError.value = "请选择服务";
    return;
  }
  const parsed = useParamForm.value ? collectFormParams() : parseParams();
  if (!parsed) return;
  approvalBusy.value = true;
  formError.value = "";
  try {
    await approvalsApi.createCommand({
      device_id: props.deviceId,
      service: trimmedService,
      params: parsed,
      reason: "设备命令审批",
    });
    approvalCreated.value = true;
  } catch (err) {
    formError.value = errorMessage(err);
  } finally {
    approvalBusy.value = false;
  }
}

async function confirmCancel(command: Command): Promise<void> {
  if (cancellingId.value !== null || submitting.value) return;
  const cancelDeviceId = props.deviceId;
  const confirmed = await confirmDestructive(
    `确定取消命令「${shortCommandId(command.command_id)}」？取消后设备将不再执行该命令。`,
    "取消命令",
    {
      confirmButtonText: "取消命令",
      cancelButtonText: "关闭",
    },
  );
  if (!confirmed) return;
  // The confirmation is async; the device may have changed while it was open.
  if (disposed || props.deviceId !== cancelDeviceId) return;
  cancellingId.value = command.id;
  actionError.value = "";
  emit("cancel", command, (error: string) => {
    if (disposed || props.deviceId !== cancelDeviceId) return;
    cancellingId.value = null;
    if (error) actionError.value = error;
  });
}
onMounted(() => {
  void loadInterlocks();
});

watch(
  () => props.deviceId,
  () => {
    void loadInterlocks();
  },
);
</script>

<style scoped>
.tab-sections {
  display: grid;
  gap: var(--space-4);
}

.command-form {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 12px;
  margin-bottom: 12px;
}

.param-form {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 10px;
}

.param-field {
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.param-unit {
  color: var(--muted);
  font-size: 12px;
}

.param-required {
  color: var(--red);
}

.form-field {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 4px;
}

.control-label {
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
}

.service-select,
.expires-picker {
  width: 100%;
}

.filter-input {
  min-width: 0;
}

.form-error {
  margin: 10px 0 0;
  padding: 8px 11px;
  border: 1px solid color-mix(in srgb, var(--red) 25%, var(--line));
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--red) 5%, var(--card));
  color: var(--red);
  font-size: 12px;
  line-height: 1.5;
}
.interlock-hint {
  margin: 0 0 10px;
  color: var(--muted);
  font-size: 12px;
}
.interlock-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-bottom: 10px;
}
.interlock-row {
  display: flex;
  gap: 10px;
  align-items: center;
  padding: 6px 8px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  font-size: 12px;
}
.interlock-form {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px;
}
.approval-callout {
  margin: 10px 0 0;
  padding: 10px 12px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--surface-muted);
  font-size: 12px;
}
.approval-callout p {
  margin: 0 0 8px;
}
.approval-done {
  color: var(--muted);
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

.action-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-top: 12px;
}

.pending-note {
  color: var(--muted);
  font-size: 12px;
}

.commands-skeleton {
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

.table-scroll {
  overflow-x: auto;
}

.command-table {
  min-width: 820px;
}

.command-table td {
  height: auto;
  padding: 9px 14px;
  vertical-align: top;
}

.command-id {
  color: var(--ink);
  font-weight: 600;
  white-space: nowrap;
}

.service-cell {
  color: var(--ink);
  white-space: nowrap;
}

.details-cell summary {
  width: fit-content;
  color: var(--blue);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}

.detail-list {
  display: grid;
  gap: 6px;
  min-width: 320px;
  margin: 8px 0 0;
}

.detail-row {
  display: grid;
  grid-template-columns: 66px minmax(0, 1fr);
  gap: 8px;
  align-items: start;
}

.detail-row dt {
  color: var(--muted);
  font-size: 12px;
}

.detail-row dd {
  margin: 0;
  color: var(--ink);
  font-size: 12px;
  overflow-wrap: anywhere;
}

.json-block {
  max-width: 420px;
  max-height: 220px;
  margin: 0;
  padding: 8px 10px;
  overflow: auto;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--surface-muted);
  color: var(--ink);
  font-family: var(--font-mono);
  font-size: 12px;
  line-height: 1.55;
  white-space: pre;
}

.limit-note {
  margin: 10px 0 0;
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 12px;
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

@media (max-width: 760px) {
  .command-form {
    grid-template-columns: minmax(0, 1fr);
  }
}

.form-toggle {
  margin-top: 6px;
}
</style>
