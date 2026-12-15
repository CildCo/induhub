<template>
  <div class="rules-page" data-testid="rules-page">
    <PageHeader
      title="规则"
      description="按触发条件评估遥测、事件、影子与命令状态，生成去重告警并联动通知渠道。"
    >
      <template v-if="auth.can('rule.rule.write')" #actions>
        <el-button
          type="primary"
          data-testid="rule-open-create"
          @click="openCreate"
        >
          新建规则
        </el-button>
      </template>
    </PageHeader>

    <p v-if="actionMessage" class="banner is-success" role="status">
      {{ actionMessage }}
    </p>
    <p v-if="actionError" class="banner" role="alert" data-testid="rules-action-error">
      {{ actionError }}
    </p>
    <p
      v-if="channelsError"
      class="banner is-warning"
      role="status"
      data-testid="rules-channels-warning"
    >
      {{ channelsError }}
    </p>

    <ListSurface>
      <template #toolbar>
        <el-select
          v-model="filterEnabled"
          class="toolbar-select"
          aria-label="按启用状态筛选"
          data-testid="rule-filter-enabled"
          @change="applyFilters"
        >
          <el-option label="全部状态" value="" />
          <el-option label="已启用" value="true" />
          <el-option label="已停用" value="false" />
        </el-select>
        <el-select
          v-model="filterType"
          class="toolbar-select"
          aria-label="按触发类型筛选"
          data-testid="rule-filter-type"
          @change="applyFilters"
        >
          <el-option label="全部触发" value="" />
          <el-option
            v-for="item in TRIGGER_TYPES"
            :key="item.value"
            :label="item.label"
            :value="item.value"
          />
        </el-select>
        <el-select
          v-model="filterSeverity"
          class="toolbar-select"
          aria-label="按严重级别筛选"
          data-testid="rule-filter-severity"
          @change="applyFilters"
        >
          <el-option label="全部级别" value="" />
          <el-option label="严重" value="critical" />
          <el-option label="警告" value="warning" />
          <el-option label="提示" value="info" />
        </el-select>
        <AppButton
          type="button"
          :disabled="loading"
          @click="loadRules"
          variant="ghost" size="sm"
        >
          刷新
        </AppButton>
      </template>

      <p v-if="loading" class="surface-status" role="status">正在加载规则…</p>
      <div v-else-if="error" class="surface-status is-error" role="alert">
        <span>{{ error }}</span>
        <AppButton type="button" @click="loadRules" size="sm">重试</AppButton>
      </div>
      <EmptyState
        v-else-if="rules.length === 0"
        title="暂无规则"
        description="新建规则后，命中的条件会生成去重告警并按动作通知。"
      >
        <el-button
          v-if="auth.can('rule.rule.write')"
          type="primary"
          @click="openCreate"
        >
          新建规则
        </el-button>
      </EmptyState>
      <template v-else>
        <div class="table-scroll">
          <table class="data-table rules-table">
            <caption class="sr-only">规则列表</caption>
            <thead>
              <tr>
                <th scope="col">名称</th>
                <th scope="col">触发</th>
                <th scope="col">启用</th>
                <th scope="col">严重级别</th>
                <th scope="col">更新时间</th>
                <th scope="col" class="actions-head">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="rule in rules"
                :key="rule.id"
                data-testid="rule-row"
              >
                <td class="name-cell" data-testid="rule-row-name">
                  {{ rule.name }}
                  <span class="mono muted mono-block">#{{ rule.id }}</span>
                </td>
                <td data-testid="rule-row-trigger">
                  {{ triggerLabel(rule.trigger.type) }}
                  <span v-if="rule.trigger.point_code" class="mono muted mono-block">
                    {{ rule.trigger.point_code }}
                  </span>
                  <span v-else-if="rule.trigger.event_key" class="mono muted mono-block">
                    {{ rule.trigger.event_key }}
                  </span>
                  <span v-else-if="rule.trigger.service" class="mono muted mono-block">
                    {{ rule.trigger.service }}
                  </span>
                </td>
                <td data-testid="rule-row-enabled">
                  <StatusText
                    :label="rule.enabled ? '已启用' : '已停用'"
                    :tone="rule.enabled ? 'online' : 'neutral'"
                  />
                </td>
                <td data-testid="rule-row-severity">
                  <StatusPill
                    :label="severityLabel(rule.severity)"
                    :tone="severityTone(rule.severity)"
                  />
                </td>
                <td class="muted tabular" data-testid="rule-row-updated">
                  {{ formatTime(rule.updated_at) }}
                </td>
                <td class="actions-cell">
                  <div class="row-actions">
                    <AppButton
                      v-if="auth.can('rule.rule.write')"
                      type="button"
                      data-testid="rule-edit"
                      @click="openEdit(rule)"
                      size="sm"
                    >
                      编辑
                    </AppButton>
                    <AppButton
                      v-else
                      type="button"
                      data-testid="rule-executions"
                      @click="openExecutions(rule)"
                      size="sm"
                    >
                      执行记录
                    </AppButton>
                    <el-dropdown
                      v-if="auth.can('rule.rule.write')"
                      trigger="click"
                      @command="onRuleCommand($event, rule)"
                    >
                      <button
                        type="button"
                        class="row-more"
                        aria-label="更多操作"
                        data-testid="rule-more"
                      >
                        ⋯
                      </button>
                      <template #dropdown>
                        <el-dropdown-menu>
                          <el-dropdown-item
                            command="test"
                            data-testid="rule-test"
                          >
                            测试
                          </el-dropdown-item>
                          <el-dropdown-item
                            command="executions"
                            data-testid="rule-executions"
                          >
                            执行记录
                          </el-dropdown-item>
                          <el-dropdown-item
                            command="toggle"
                            :disabled="togglingId !== null"
                            data-testid="rule-toggle"
                          >
                            {{
                              togglingId === rule.id
                                ? "保存中…"
                                : rule.enabled
                                  ? "停用"
                                  : "启用"
                            }}
                          </el-dropdown-item>
                          <el-dropdown-item
                            command="delete"
                            divided
                            :disabled="deletingId !== null"
                            class="menu-danger"
                            data-testid="rule-delete"
                          >
                            {{ deletingId === rule.id ? "删除中…" : "删除" }}
                          </el-dropdown-item>
                        </el-dropdown-menu>
                      </template>
                    </el-dropdown>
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
          unit="条规则"
          @update:page="changePage"
          @update:page-size="changePageSize"
        />
      </template>
    </ListSurface>

    <el-dialog
      v-model="testOpen"
      title="测试规则"
      width="640px"
      :close-on-click-modal="false"
      data-testid="rule-test-dialog"
    >
      <div class="test-form">
        <label class="field">
          <span class="field-label">样例上下文（JSON）</span>
          <el-input
            v-model="testContext"
            type="textarea"
            :rows="7"
            data-testid="rule-test-context"
          />
        </label>
        <p v-if="testError" class="form-error" role="alert" data-testid="rule-test-error">
          {{ testError }}
        </p>
        <div v-if="testResult" class="test-result" data-testid="rule-test-result">
          <p>
            结果：
            <strong>{{ testResult.matched ? "匹配" : "未匹配" }}</strong>
            <span class="muted">
              · 触发过滤 {{ testResult.trigger_matched ? "通过" : "未通过" }}
            </span>
          </p>
          <p v-if="testResult.note" class="muted">{{ testResult.note }}</p>
          <ul>
            <li
              v-for="(condition, index) in testResult.conditions"
              :key="`${condition.field}-${index}`"
              class="mono"
            >
              {{ condition.field }} {{ condition.op }}
              → {{ condition.matched ? "true" : "false" }}
            </li>
          </ul>
          <div
            v-if="testResult.actions.length"
            class="test-actions"
            data-testid="rule-test-actions"
          >
            <span class="field-label">动作预览</span>
            <ul>
              <li
                v-for="(action, index) in testResult.actions"
                :key="`${action.type}-${index}`"
              >
                <code>{{ action.type }}</code>
                <span v-if="action.summary"> · {{ action.summary }}</span>
              </li>
            </ul>
          </div>
          <p
            v-if="testResult.would_create_alarm"
            class="muted"
            data-testid="rule-test-would-alarm"
          >
            匹配时将创建告警。
          </p>
          <p
            v-if="!testResult.side_effects"
            class="test-safe"
            data-testid="rule-test-side-effects"
          >
            试运行不会创建告警或发送通知
          </p>
          <p v-if="testResult.message" class="message-preview">
            {{ testResult.message }}
          </p>
        </div>
      </div>
      <template #footer>
        <el-button @click="testOpen = false">关闭</el-button>
        <el-button
          type="primary"
          :loading="testLoading"
          data-testid="rule-test-submit"
          @click="submitTest"
        >
          运行测试
        </el-button>
      </template>
    </el-dialog>

    <el-drawer
      v-model="executionsOpen"
      title="执行记录"
      size="720px"
      data-testid="rule-executions-drawer"
    >
      <div class="drawer-body">
        <p v-if="executionsLoading" class="muted" role="status">正在加载执行记录…</p>
        <p v-else-if="executionsError" class="form-error" role="alert">
          {{ executionsError }}
        </p>
        <p v-else-if="executions.length === 0" class="muted">暂无执行记录</p>
        <template v-else>
          <table class="data-table compact">
            <caption class="sr-only">规则执行记录</caption>
            <thead>
              <tr>
                <th scope="col">详情</th>
                <th scope="col">设备</th>
                <th scope="col">结果</th>
                <th scope="col">错误</th>
                <th scope="col">时间</th>
                <th scope="col">摘要</th>
              </tr>
            </thead>
            <tbody>
              <template
                v-for="(item, index) in executions"
                :key="`${item.created_at}-${index}`"
              >
                <tr data-testid="rule-execution-row">
                  <td>
                    <AppButton
                      type="button"
                      data-testid="rule-execution-detail"
                      @click="toggleExecution(index)"
                      size="sm"
                    >
                      {{ expandedExecutions.has(index) ? "收起" : "详情" }}
                    </AppButton>
                  </td>
                  <td class="mono">
                    {{ item.device_id === null ? "—" : `#${item.device_id}` }}
                  </td>
                  <td>
                    <StatusText
                      :label="item.matched ? '匹配' : '未匹配'"
                      :tone="item.matched ? 'online' : 'neutral'"
                    />
                  </td>
                  <td class="error-cell">{{ item.error ?? "—" }}</td>
                  <td class="muted">{{ formatTime(item.created_at) }}</td>
                  <td>
                    <code class="summary-code">{{ JSON.stringify(item.summary) }}</code>
                  </td>
                </tr>
                <tr
                  v-if="expandedExecutions.has(index)"
                  class="execution-detail-row"
                >
                  <td colspan="6">
                    <div
                      class="execution-detail"
                      data-testid="rule-execution-detail-block"
                    >
                      <div class="execution-meta">
                        <span>
                          <span class="field-label">设备</span>
                          {{ item.device_id === null ? "—" : `#${item.device_id}` }}
                        </span>
                        <span>
                          <span class="field-label">时间</span>
                          {{ formatTime(item.created_at) }}
                        </span>
                        <span>
                          <span class="field-label">结果</span>
                          {{ item.matched ? "匹配" : "未匹配" }}
                        </span>
                      </div>
                      <p class="execution-error">
                        <span class="field-label">错误</span>
                        {{ item.error ?? "—" }}
                      </p>
                      <ol
                        class="execution-timeline"
                        data-testid="rule-execution-timeline"
                      >
                        <li>
                          <span class="timeline-step">触发</span>
                          <span>{{ item.matched ? "条件命中" : "条件未命中" }}</span>
                        </li>
                        <li
                          v-for="(condition, conditionIndex) in executionConditions(item)"
                          :key="conditionIndex"
                        >
                          <span class="timeline-step">条件</span>
                          <span class="mono">
                            {{ condition.field }} {{ condition.op }}
                          </span>
                          <StatusText
                            :label="condition.matched ? '命中' : '未命中'"
                            :tone="condition.matched ? 'online' : 'neutral'"
                          />
                        </li>
                        <li>
                          <span class="timeline-step">动作</span>
                          <span>{{ executionActionText(item) }}</span>
                        </li>
                      </ol>
                      <span class="field-label">
                        摘要（不含原始遥测，仅保留条件与动作结果）
                      </span>
                      <pre class="execution-json">{{ formatExecutionSummary(item.summary) }}</pre>
                    </div>
                  </td>
                </tr>
              </template>
            </tbody>
          </table>
          <PaginationBar
            :page="executionsPage"
            :page-size="executionsPageSize"
            :total="executionsTotal"
            unit="条记录"
            @update:page="changeExecutionsPage"
            @update:page-size="changeExecutionsPageSize"
          />
        </template>
      </div>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { AppButton } from "../../components/ui";
import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import StatusPill from "../../components/bento/StatusPill.vue";
import PageHeader from "../../components/common/PageHeader.vue";
import ListSurface from "../../components/common/ListSurface.vue";
import PaginationBar from "../../components/common/PaginationBar.vue";
import StatusText from "../../components/common/StatusText.vue";
import EmptyState from "../../components/common/EmptyState.vue";
import { confirmDestructive } from "../../components/common/confirmAction";
import {
  apiErrorStatus,
  errorMessage,
  isAbortError,
} from "../../api/errors";
import {
  channelsApi,
  rulesApi,
  type Rule,
  type RuleExecution,
  type RulePayload,
  type RuleTestResult,
  type Severity,
  type TriggerType,
} from "../../api/rules";
import { useRouter } from "vue-router";
import { useAuthStore } from "../../stores/auth";

const TRIGGER_TYPES: { value: TriggerType; label: string }[] = [
  { value: "telemetry", label: "遥测" },
  { value: "event", label: "事件" },
  { value: "shadow", label: "影子" },
  { value: "command", label: "命令" },
];

const rules = ref<Rule[]>([]);
const total = ref(0);
const page = ref(1);
const pageSize = ref(20);
const auth = useAuthStore();
const router = useRouter();
const loading = ref(true);
const error = ref("");
const filterEnabled = ref<"" | "true" | "false">("");
const filterType = ref<"" | TriggerType>("");
const filterSeverity = ref<"" | Severity>("");
const actionMessage = ref("");
const actionError = ref("");
const togglingId = ref<number | null>(null);
const deletingId = ref<number | null>(null);

const channelsError = ref("");


const testOpen = ref(false);
const testRule = ref<Rule | null>(null);
const testContext = ref("");
const testResult = ref<RuleTestResult | null>(null);
const testError = ref("");
const testLoading = ref(false);

const executionsOpen = ref(false);
const executionsRule = ref<Rule | null>(null);
const executions = ref<RuleExecution[]>([]);
const executionsTotal = ref(0);
const executionsPage = ref(1);
const executionsPageSize = ref(20);
const executionsLoading = ref(false);
const executionsError = ref("");
const expandedExecutions = ref<Set<number>>(new Set());

let listController: AbortController | null = null;
let testController: AbortController | null = null;
let executionsController: AbortController | null = null;
let testSequence = 0;

function triggerLabel(type: TriggerType): string {
  return TRIGGER_TYPES.find((item) => item.value === type)?.label ?? type;
}

function severityLabel(severity: Severity): string {
  return severity === "critical"
    ? "严重"
    : severity === "warning"
      ? "警告"
      : "提示";
}

function severityTone(severity: Severity): "error" | "warning" | "neutral" {
  if (severity === "critical") return "error";
  if (severity === "warning") return "warning";
  return "neutral";
}

function formatTime(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function toPayload(rule: Rule, enabled = rule.enabled): RulePayload {
  return {
    name: rule.name,
    note: rule.note,
    enabled,
    severity: rule.severity,
    trigger: { ...rule.trigger },
    condition: {
      logic: rule.condition.logic,
      conditions: rule.condition.conditions.map((item) => ({ ...item })),
      labels: { ...(rule.condition.labels ?? {}) },
    },
    actions: rule.actions.map((action) =>
      action.type === "notify"
        ? { type: "notify", channel_ids: [...action.channel_ids] }
        : { type: "alarm", severity: action.severity, message: action.message },
    ),
  };
}

async function loadRules(): Promise<void> {
  listController?.abort();
  const controller = new AbortController();
  listController = controller;
  loading.value = true;
  error.value = "";
  try {
    const result = await rulesApi.list(
      {
        enabled:
          filterEnabled.value === "" ? undefined : filterEnabled.value === "true",
        trigger_type: filterType.value || undefined,
        severity: filterSeverity.value || undefined,
        page: page.value,
        limit: pageSize.value,
      },
      controller.signal,
    );
    if (controller.signal.aborted || listController !== controller) return;
    rules.value = result.items;
    total.value = result.total;
  } catch (reason) {
    if (isAbortError(reason) || controller.signal.aborted) return;
    error.value =
      apiErrorStatus(reason) === 403
        ? "无权访问规则（403）"
        : `规则加载失败：${errorMessage(reason)}`;
  } finally {
    if (listController === controller) loading.value = false;
  }
}

async function loadChannels(): Promise<void> {
  try {
    await channelsApi.list({ page: 1, limit: 200 });
    channelsError.value = "";
  } catch (reason) {
    channelsError.value = `通知渠道加载失败：${errorMessage(reason)}。仍可保存不含通知动作的规则。`;
  }
}

function applyFilters(): void {
  page.value = 1;
  void loadRules();
}

function changePage(value: number): void {
  page.value = value;
  void loadRules();
}

function changePageSize(value: number): void {
  pageSize.value = value;
  page.value = 1;
  void loadRules();
}

function openCreate(): void {
  void router.push("/rules/new");
}

function openEdit(rule: Rule): void {
  void router.push(`/rules/${rule.id}/edit`);
}

/** Overflow menu routes to the same handlers as the former inline buttons. */
function onRuleCommand(command: unknown, rule: Rule): void {
  switch (command) {
    case "test":
      openTest(rule);
      break;
    case "executions":
      openExecutions(rule);
      break;
    case "toggle":
      void toggleEnabled(rule);
      break;
    case "delete":
      void removeRule(rule);
      break;
  }
}

async function toggleEnabled(rule: Rule): Promise<void> {
  togglingId.value = rule.id;
  actionError.value = "";
  try {
    await rulesApi.update(rule.id, toPayload(rule, !rule.enabled));
    actionMessage.value = rule.enabled ? "规则已停用" : "规则已启用";
    await loadRules();
  } catch (reason) {
    actionError.value = `状态修改失败：${errorMessage(reason)}`;
  } finally {
    togglingId.value = null;
  }
}

async function removeRule(rule: Rule): Promise<void> {
  const confirmed = await confirmDestructive(
    `删除规则「${rule.name}」？已有执行或告警记录的规则不能删除，请改为停用。`,
    "删除规则",
    { confirmButtonText: "删除", cancelButtonText: "取消" },
  );
  if (!confirmed) return;
  deletingId.value = rule.id;
  actionError.value = "";
  try {
    await rulesApi.delete(rule.id);
    actionMessage.value = "规则已删除";
    await loadRules();
  } catch (reason) {
    actionError.value =
      apiErrorStatus(reason) === 409
        ? errorMessage(reason)
        : `删除失败：${errorMessage(reason)}`;
  } finally {
    deletingId.value = null;
  }
}

function defaultContext(rule: Rule): string {
  if (rule.trigger.type === "event") {
    return JSON.stringify(
      { event_key: rule.trigger.event_key ?? "boot", level: "info", params: {} },
      null,
      2,
    );
  }
  if (rule.trigger.type === "shadow") {
    return JSON.stringify({ reported: { temp: 90 } }, null, 2);
  }
  if (rule.trigger.type === "command") {
    return JSON.stringify(
      {
        status: "success",
        service: rule.trigger.service ?? "noop",
        params: {},
      },
      null,
      2,
    );
  }
  const context: Record<string, unknown> = { value: 90 };
  if (rule.trigger.point_code) context.point_code = rule.trigger.point_code;
  return JSON.stringify(context, null, 2);
}

function openTest(rule: Rule): void {
  testController?.abort();
  testController = null;
  testSequence += 1;
  testRule.value = rule;
  testContext.value = defaultContext(rule);
  testResult.value = null;
  testError.value = "";
  testLoading.value = false;
  testOpen.value = true;
}

watch(testOpen, (open) => {
  if (open) return;
  // Closing the dialog invalidates an in-flight test for the previous rule.
  testController?.abort();
  testController = null;
  testSequence += 1;
  testLoading.value = false;
});

async function submitTest(): Promise<void> {
  if (!testRule.value) return;
  testController?.abort();
  const controller = new AbortController();
  testController = controller;
  const sequence = ++testSequence;
  testError.value = "";
  testResult.value = null;
  testLoading.value = true;
  try {
    let context: unknown;
    try {
      context = JSON.parse(testContext.value);
    } catch {
      testError.value = "样例上下文必须是合法 JSON";
      return;
    }
    if (typeof context !== "object" || context === null || Array.isArray(context)) {
      testError.value = "样例上下文必须是 JSON 对象";
      return;
    }
    const result = await rulesApi.test(
      testRule.value.id,
      context as Record<string, unknown>,
      controller.signal,
    );
    if (controller.signal.aborted || sequence !== testSequence) return;
    testResult.value = {
      ...result,
      actions: result.actions ?? [],
      would_create_alarm: result.would_create_alarm ?? false,
      side_effects: result.side_effects ?? true,
    };
  } catch (reason) {
    if (
      !isAbortError(reason) &&
      !controller.signal.aborted &&
      sequence === testSequence
    ) {
      testError.value = `测试失败：${errorMessage(reason)}`;
    }
  } finally {
    if (sequence === testSequence) testLoading.value = false;
  }
}

function openExecutions(rule: Rule): void {
  executionsRule.value = rule;
  executionsPage.value = 1;
  expandedExecutions.value = new Set();
  executionsOpen.value = true;
  void loadExecutions();
}

function toggleExecution(index: number): void {
  const next = new Set(expandedExecutions.value);
  if (next.has(index)) next.delete(index);
  else next.add(index);
  expandedExecutions.value = next;
}

function executionConditions(
  item: { summary: Record<string, unknown> },
): Array<{ field: string; op: string; matched: boolean }> {
  const conditions = item.summary?.conditions;
  if (!Array.isArray(conditions)) return [];
  return conditions
    .filter((row): row is Record<string, unknown> => Boolean(row && typeof row === "object"))
    .map((row) => ({
      field: String(row.field ?? ""),
      op: String(row.op ?? ""),
      matched: Boolean(row.matched),
    }));
}

function executionActionText(item: {
  summary: Record<string, unknown>;
  matched: boolean;
}): string {
  const queued = item.summary?.queued_channels;
  if (Array.isArray(queued) && queued.length > 0) {
    return `告警已触发，通知 ${queued.length} 个渠道`;
  }
  return item.matched ? "告警已触发，未排队通知" : "未执行动作";
}

function formatExecutionSummary(summary: Record<string, unknown>): string {
  return JSON.stringify(summary ?? {}, null, 2);
}

async function loadExecutions(): Promise<void> {
  if (!executionsRule.value) return;
  executionsController?.abort();
  const controller = new AbortController();
  executionsController = controller;
  executionsLoading.value = true;
  executionsError.value = "";
  try {
    const result = await rulesApi.executions(
      executionsRule.value.id,
      executionsPage.value,
      executionsPageSize.value,
      controller.signal,
    );
    if (controller.signal.aborted) return;
    executions.value = result.items;
    executionsTotal.value = result.total;
  } catch (reason) {
    if (isAbortError(reason) || controller.signal.aborted) return;
    executionsError.value = `执行记录加载失败：${errorMessage(reason)}`;
  } finally {
    if (executionsController === controller) executionsLoading.value = false;
  }
}

function changeExecutionsPage(value: number): void {
  executionsPage.value = value;
  expandedExecutions.value = new Set();
  void loadExecutions();
}

function changeExecutionsPageSize(value: number): void {
  executionsPageSize.value = value;
  executionsPage.value = 1;
  expandedExecutions.value = new Set();
  void loadExecutions();
}

onMounted(() => {
  void loadRules();
  void loadChannels();
});

onBeforeUnmount(() => {
  listController?.abort();
  testController?.abort();
  executionsController?.abort();
});
</script>

<style scoped>
.rules-page {
  display: flex;
  flex-direction: column;
  gap: var(--page-gap);
}

.banner {
  margin: 0;
  padding: 9px 12px;
  border: 1px solid color-mix(in srgb, var(--red) 30%, var(--line));
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--red) 6%, var(--card));
  color: var(--red);
  font-size: var(--text-sm);
}

.banner.is-success {
  border-color: color-mix(in srgb, var(--green) 30%, var(--line));
  background: color-mix(in srgb, var(--green) 6%, var(--card));
  color: var(--green);
}

.banner.is-warning {
  border-color: color-mix(in srgb, var(--amber) 30%, var(--line));
  background: color-mix(in srgb, var(--amber) 7%, var(--card));
  color: var(--amber);
}

.toolbar-select {
  font-size: var(--text-sm);
}

.toolbar-count {
  margin-left: auto;
  color: var(--muted);
  font-size: var(--text-xs);
  white-space: nowrap;
}

.surface-status {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  margin: 0;
  padding: 18px 14px;
  color: var(--muted);
  font-size: var(--text-sm);
}

.surface-status.is-error {
  color: var(--red);
}

.table-scroll {
  overflow-x: auto;
}

.rules-table {
  min-width: 720px;
}

.data-table.compact th {
  height: 34px;
}

.data-table.compact td {
  height: auto;
  padding-top: 7px;
  padding-bottom: 7px;
}

.name-cell {
  font-weight: 600;
}

.mono-block {
  display: block;
  margin-top: 2px;
  font-size: 12px;
  font-weight: 400;
}

.actions-head,
.actions-cell {
  text-align: right;
}

.actions-cell {
  min-width: 132px;
}

.row-more {
  width: 28px;
  height: 26px;
  padding: 0;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--card);
  color: var(--muted);
  font-size: 12px;
  line-height: 1;
}

.row-more:hover {
  border-color: color-mix(in srgb, var(--blue) 30%, var(--line));
  color: var(--blue);
}

:deep(.menu-danger) {
  color: var(--red);
}

.test-form {
  display: grid;
  gap: 12px;
}

.field {
  display: grid;
  gap: 6px;
}

.field-label {
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
}

.form-error {
  margin: 0;
  color: var(--red);
  font-size: 12px;
}

.test-result {
  padding: 10px 12px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: #f8fafc;
  font-size: 12px;
}

.test-result p {
  margin: 0 0 6px;
}

.test-result ul {
  margin: 6px 0;
  padding-left: 18px;
}

.message-preview {
  padding: 6px 8px;
  border-radius: 6px;
  background: var(--card);
  font-family: var(--font-mono);
}

.test-actions {
  margin: 8px 0;
}

.test-actions ul {
  margin: 4px 0 0;
}

.test-safe {
  margin-top: 6px !important;
  padding: 6px 8px;
  border-radius: 6px;
  background: color-mix(in srgb, var(--green) 8%, var(--card));
  color: var(--green);
  font-size: 12px;
}

.drawer-body {
  display: grid;
  gap: 10px;
}

.error-cell {
  max-width: 240px;
  color: var(--red);
  font-size: 12px;
  word-break: break-word;
}

.summary-code {
  display: block;
  max-width: 300px;
  overflow: hidden;
  color: var(--muted);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.execution-detail-row td {
  background: #f8fafc;
}

.execution-detail {
  display: grid;
  gap: 8px;
  font-size: 12px;
}

.execution-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
}

.execution-meta .field-label,
.execution-detail > .field-label {
  margin-right: 4px;
}

.execution-error {
  margin: 0;
  color: var(--red);
}

.execution-json {
  max-height: 240px;
  margin: 0;
  padding: 8px 10px;
  overflow: auto;
  border: 1px solid var(--line);
  border-radius: 7px;
  background: var(--card);
  color: var(--ink);
  font-family: var(--font-mono);
  font-size: 12px;
  white-space: pre-wrap;
  word-break: break-word;
}

.muted {
  color: var(--muted);
}

@media (max-width: 900px) {
  .actions-cell {
    min-width: 220px;
  }
}

.surface-status .app-button { margin-left: auto; }
.execution-timeline {
  display: grid;
  gap: 6px;
  margin: 0 0 10px;
  padding: 0;
  list-style: none;
}

.execution-timeline li {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  font-size: 12px;
}

.timeline-step {
  min-width: 36px;
  color: var(--muted);
  font-weight: 600;
}

</style>
