<template>
  <el-dialog
    v-model="visible"
    :title="rule ? '编辑规则' : '新建规则'"
    :width="inline ? undefined : '920px'"
    :fullscreen="inline"
    :modal="!inline"
    :show-close="!inline"
    :class="{ 'rule-inline-dialog': inline }"
    :close-on-click-modal="false"
    data-testid="rule-builder-dialog"
  >
    <template v-if="inline" #header>
      <div class="inline-editor-head">
        <button type="button" class="inline-back" @click="requestClose">
          ← 返回规则
        </button>
        <h1 class="inline-title">
          {{ rule ? "编辑规则" : "新建规则" }}
        </h1>
        <span v-if="isDirty" class="inline-dirty">未保存</span>
        <span class="inline-hint">保存后返回列表；⌘/Ctrl+S 可直接保存</span>
      </div>
    </template>
    <div class="builder" data-testid="rule-builder">
      <p v-if="formError" class="form-error" role="alert" data-testid="rule-form-error">
        {{ formError }}
      </p>

      <p class="rule-summary" data-testid="rule-summary">{{ summaryText }}</p>

      <div class="builder-toolbar" data-testid="rule-toolbar">
        <div class="toolbar-group">
          <button
            type="button"
            class="toolbar-button"
            data-testid="rule-undo"
            :disabled="!canUndo"
            @click="undo"
          >
            撤销
          </button>
          <button
            type="button"
            class="toolbar-button"
            data-testid="rule-redo"
            :disabled="!canRedo"
            @click="redo"
          >
            重做
          </button>
        </div>
        <div class="toolbar-group">
          <button
            type="button"
            class="toolbar-button"
            data-testid="rule-document"
            @click="openDocument"
          >
            文档
          </button>
          <button
            type="button"
            class="toolbar-button"
            data-testid="rule-simulate"
            @click="openSimulate"
          >
            试运行
          </button>
          <el-dropdown trigger="click" @command="applyTemplate">
            <button
              type="button"
              class="toolbar-button"
              data-testid="rule-templates"
            >
              模板 ▾
            </button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="high">高温告警</el-dropdown-item>
                <el-dropdown-item command="low">低温告警</el-dropdown-item>
                <el-dropdown-item command="event">设备事件</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
        <span class="toolbar-hint">
          Ctrl/⌘+Z 撤销 · Shift+Ctrl/⌘+Z 重做 · Ctrl/⌘+S 保存
        </span>
      </div>

      <section class="section">
        <h3>基本信息</h3>
        <div class="grid two">
          <label class="field">
            <span class="field-label">名称</span>
            <el-input
              v-model="name"
              maxlength="128"
              placeholder="例如：高温告警"
              data-testid="rule-name"
            />
          </label>
          <label class="field">
            <span class="field-label">严重级别</span>
            <el-select v-model="severity" data-testid="rule-severity">
              <el-option
                v-for="item in SEVERITIES"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
          </label>
          <label class="field inline">
            <el-switch v-model="enabled" data-testid="rule-enabled" />
            <span class="field-label">启用</span>
          </label>
          <label class="field">
            <span class="field-label">告警合并窗口（分钟）</span>
            <el-input-number
              v-model="mergeWindowMinutes"
              :min="0"
              :max="1440"
              data-testid="rule-merge-window"
            />
          </label>
          <label class="field">
            <span class="field-label">合并阈值（台）</span>
            <el-input-number
              v-model="mergeThreshold"
              :min="2"
              :max="100"
              :disabled="mergeWindowMinutes === 0"
              data-testid="rule-merge-threshold"
            />
          </label>
          <label class="field full">
            <span class="field-label">备注</span>
            <el-input
              v-model="note"
              type="textarea"
              :rows="2"
              maxlength="512"
              show-word-limit
              placeholder="可选，说明规则用途或维护提示"
              data-testid="rule-note"
            />
          </label>
        </div>
      </section>

      <section class="section">
        <h3>触发</h3>
        <div class="grid two">
          <label class="field">
            <span class="field-label">触发类型</span>
            <el-select v-model="triggerType" data-testid="rule-trigger-type">
              <el-option
                v-for="item in TRIGGER_TYPES"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
          </label>
          <label v-if="triggerType === 'telemetry'" class="field">
            <span class="field-label">测点编码（可选）</span>
            <el-input
              v-model="pointCode"
              maxlength="64"
              placeholder="例如 T01"
              data-testid="rule-point-code"
            />
          </label>
          <label v-else-if="triggerType === 'event'" class="field">
            <span class="field-label">事件标识（可选）</span>
            <el-input
              v-model="eventKey"
              maxlength="64"
              placeholder="例如 overheat"
              data-testid="rule-event-key"
            />
          </label>
          <label v-else-if="triggerType === 'command'" class="field">
            <span class="field-label">服务标识（可选）</span>
            <el-input
              v-model="service"
              maxlength="64"
              placeholder="例如 set_mode"
              data-testid="rule-service"
            />
          </label>
        </div>

        <div class="grid two">
          <label class="field">
            <span class="field-label">设备 ID（可选，逗号分隔）</span>
            <el-input
              v-model="deviceIdsText"
              placeholder="例如 1, 2, 3"
              data-testid="rule-device-ids"
            />
          </label>
          <label class="field">
            <span class="field-label">设备分组（可选）</span>
            <el-select
              v-model="groupId"
              clearable
              placeholder="不限分组"
              data-testid="rule-group-id"
            >
              <el-option
                v-for="group in groups"
                :key="group.id"
                :label="`${group.name} (${group.code})`"
                :value="group.id"
              />
            </el-select>
          </label>
        </div>
        <div class="grid two">
          <label class="field">
            <span class="field-label">标签键（可选）</span>
            <el-input
              v-model="tagKey"
              maxlength="64"
              placeholder="例如 env"
              data-testid="rule-tag-key"
            />
          </label>
          <label class="field">
            <span class="field-label">标签值（可选）</span>
            <el-input
              v-model="tagValue"
              maxlength="256"
              placeholder="例如 prod"
              data-testid="rule-tag-value"
            />
          </label>
        </div>
        <span class="hint">
          留空表示不限制。设备 ID、分组和标签可以同时使用。
        </span>
      </section>

      <section class="section">
        <h3>条件</h3>
        <label class="field narrow">
          <span class="field-label">匹配逻辑</span>
          <el-select v-model="logic" data-testid="rule-condition-logic">
            <el-option label="全部（all）" value="all" />
            <el-option label="任一（any）" value="any" />
          </el-select>
        </label>
        <div class="condition-list">
          <div
            v-for="(row, index) in conditions"
            :key="row.id"
            class="condition-row"
            data-testid="rule-condition-row"
          >
            <el-input
              v-model="row.field"
              placeholder="字段，例如 value 或 reported.temp"
              :data-testid="`rule-condition-field-${index}`"
            />
            <el-select
              v-model="row.op"
              class="op-select"
              :data-testid="`rule-condition-op-${index}`"
            >
              <el-option
                v-for="item in OPS"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
            <el-select
              v-if="row.op === 'exists'"
              v-model="row.valueText"
              class="value-select"
              :data-testid="`rule-condition-value-${index}`"
            >
              <el-option label="存在" value="true" />
              <el-option label="不存在" value="false" />
            </el-select>
            <el-input
              v-else
              v-model="row.valueText"
              :placeholder="valuePlaceholder(row)"
              :data-testid="`rule-condition-value-${index}`"
            />
            <button
              type="button"
              class="icon-remove"
              :aria-label="`复制条件 ${index + 1}`"
              :data-testid="`rule-condition-duplicate-${index}`"
              @click="duplicateCondition(index)"
            >
              ⧉
            </button>
            <button
              type="button"
              class="icon-remove"
              :disabled="conditions.length === 1"
              :aria-label="`删除条件 ${index + 1}`"
              @click="removeCondition(index)"
            >
              ×
            </button>
          </div>
        </div>
        <button
          type="button"
          class="add-button"
          data-testid="rule-add-condition"
          @click="addCondition"
        >
          添加条件
        </button>

        <div class="labels">
          <span class="field-label">告警标签（可选）</span>
          <div
            v-for="(label, index) in labels"
            :key="label.id"
            class="label-row"
            data-testid="rule-label-row"
          >
            <el-input
              v-model="label.key"
              placeholder="标签键"
              :data-testid="`rule-label-key-${index}`"
            />
            <el-input
              v-model="label.value"
              placeholder="标签值"
              :data-testid="`rule-label-value-${index}`"
            />
            <button
              type="button"
              class="icon-remove"
              :aria-label="`删除标签 ${index + 1}`"
              @click="removeLabel(index)"
            >
              ×
            </button>
          </div>
          <button
            type="button"
            class="add-button"
            data-testid="rule-add-label"
            @click="addLabel"
          >
            添加标签
          </button>
        </div>
      </section>

      <section class="section">
        <h3>动作</h3>
        <div class="grid two">
          <label class="field">
            <span class="field-label">告警级别</span>
            <el-select
              v-model="alarmSeverity"
              data-testid="rule-alarm-severity"
            >
              <el-option
                v-for="item in SEVERITIES"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
          </label>
        </div>
        <label class="field">
          <span class="field-label">告警消息</span>
          <el-input
            v-model="alarmMessage"
            type="textarea"
            :rows="2"
            maxlength="512"
            show-word-limit
            placeholder="例如：温度过高 {value}"
            data-testid="rule-alarm-message"
          />
          <span class="hint">
            可使用占位符：{value}、{quality}、{point_code}、{device.code}、{reported.temp} 等。
          </span>
        </label>

        <div class="notify-section">
          <p v-if="channelsError" class="form-warning" role="alert" data-testid="rule-channels-warning">
            {{ channelsError }}
          </p>
          <span class="field-label">通知动作（可选）</span>
          <div
            v-for="(row, index) in notifyRows"
            :key="row.id"
            class="notify-row"
            data-testid="rule-notify-row"
          >
            <el-select
              v-model="row.channelIds"
              multiple
              clearable
              placeholder="选择通知渠道"
              :data-testid="`rule-notify-channels-${index}`"
            >
              <el-option
                v-for="channel in channels"
                :key="channel.id"
                :label="channel.enabled ? channel.name : `${channel.name}（已停用）`"
                :value="channel.id"
                :disabled="!channel.enabled"
              />
            </el-select>
            <button
              type="button"
              class="icon-remove"
              :aria-label="`删除通知动作 ${index + 1}`"
              @click="removeNotify(index)"
            >
              ×
            </button>
          </div>
          <button
            type="button"
            class="add-button"
            data-testid="rule-add-notify"
            @click="addNotify"
          >
            添加通知动作
          </button>
          <span class="hint">
            每个通知动作可选择一个或多个渠道；未选择渠道的动作不会保存。
          </span>
        </div>
      </section>
    </div>

    <template #footer>
      <el-button :disabled="saving" @click="visible = false">取消</el-button>
      <el-button
        type="primary"
        :loading="saving"
        data-testid="rule-save"
        @click="save"
      >
        保存
      </el-button>
    </template>
  </el-dialog>

  <el-dialog
    v-model="documentOpen"
    title="规则文档"
    width="720px"
    :close-on-click-modal="false"
    data-testid="rule-document-dialog"
  >
    <div class="document-body">
      <el-tabs v-model="documentFormat" data-testid="rule-document-tabs">
        <el-tab-pane label="JSON" name="json" />
        <el-tab-pane label="YAML" name="yaml" />
      </el-tabs>
      <p class="hint">
        文档与表单是同一份规则；应用后仍由服务端校验并保存。
      </p>
      <el-input
        v-model="documentText"
        type="textarea"
        :rows="14"
        spellcheck="false"
        data-testid="rule-document-text"
      />
      <p
        v-if="documentError"
        class="form-error"
        role="alert"
        data-testid="rule-document-error"
      >
        {{ documentError }}
      </p>
    </div>
    <template #footer>
      <el-button @click="documentOpen = false">取消</el-button>
      <el-button
        type="primary"
        data-testid="rule-document-apply"
        @click="applyDocumentText"
      >
        应用
      </el-button>
    </template>
  </el-dialog>

  <el-drawer
    v-model="simulateOpen"
    title="试运行"
    size="560px"
    data-testid="rule-simulate-drawer"
  >
    <div class="simulate-body">
      <p class="hint">
        输入一条模拟事件；只计算条件和动作计划，不会创建告警或发送通知。
      </p>
      <el-input
        v-model="simulateContext"
        type="textarea"
        :rows="8"
        spellcheck="false"
        data-testid="rule-simulate-context"
      />
      <el-button
        type="primary"
        :loading="simulateLoading"
        data-testid="rule-simulate-run"
        @click="runSimulate"
      >
        运行试运行
      </el-button>
      <p
        v-if="simulateError"
        class="form-error"
        role="alert"
        data-testid="rule-simulate-error"
      >
        {{ simulateError }}
      </p>
      <template v-if="simulateResult">
        <p class="simulate-summary" data-testid="rule-simulate-summary">
          {{ simulateResult.summary }}
        </p>
        <div class="simulate-badges">
          <span :class="['simulate-badge', simulateResult.matched ? 'is-ok' : 'is-muted']">
            {{ simulateResult.matched ? "条件命中" : "条件未命中" }}
          </span>
          <span
            :class="['simulate-badge', simulateResult.trigger_matched ? 'is-ok' : 'is-muted']"
          >
            {{ simulateResult.trigger_matched ? "触发范围匹配" : "触发范围不匹配" }}
          </span>
          <span class="simulate-badge is-muted">
            {{ simulateResult.would_create_alarm ? "将创建/更新告警" : "不会创建告警" }}
          </span>
        </div>
        <p v-if="simulateResult.note" class="hint">{{ simulateResult.note }}</p>

        <section class="simulate-section">
          <h4>条件</h4>
          <ul class="simulate-list" data-testid="rule-simulate-conditions">
            <li
              v-for="(item, index) in simulateResult.conditions"
              :key="index"
              :class="['simulate-row', item.matched ? 'is-ok' : 'is-muted']"
            >
              <span class="mono">{{ item.field }} {{ item.op }}</span>
              <span>期望 {{ item.expected ?? "—" }}</span>
              <span>实际 {{ item.actual ?? "—" }}</span>
              <strong>{{ item.matched ? "命中" : "未命中" }}</strong>
            </li>
          </ul>
        </section>

        <section class="simulate-section">
          <h4>动作</h4>
          <ul class="simulate-list" data-testid="rule-simulate-actions">
            <li v-for="(item, index) in simulateResult.actions" :key="index">
              {{ item.type }} · {{ item.summary }}
            </li>
          </ul>
          <p v-if="simulateResult.message" class="simulate-message">
            告警消息：{{ simulateResult.message }}
          </p>
        </section>

        <section class="simulate-section">
          <h4>受影响设备（前 {{ simulateResult.affected_devices.length }} 台）</h4>
          <p v-if="simulateResult.affected_devices.length === 0" class="hint">
            暂无匹配设备
          </p>
          <ul v-else class="simulate-list" data-testid="rule-simulate-devices">
            <li v-for="device in simulateResult.affected_devices" :key="device.id">
              {{ device.name }} <span class="mono muted">{{ device.code }}</span>
            </li>
          </ul>
        </section>
      </template>
    </div>
  </el-drawer>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { parse as parseYaml, stringify as stringifyYaml } from "yaml";
import { apiErrorDetails, errorMessage } from "../../api/errors";
import { confirmDestructive } from "../../components/common/confirmAction";
import type { DeviceGroup } from "../../api/d3";
import {
  rulesApi,
  type Channel,
  type ConditionLogic,
  type ConditionOp,
  type Rule,
  type RuleAction,
  type RuleConditionItem,
  type RulePayload,
  type RuleTestResult,
  type RuleTrigger,
  type Severity,
  type TriggerType,
} from "../../api/rules";
import { describeRulePayload } from "./ruleSummary";

interface ConditionRow {
  id: number;
  field: string;
  op: ConditionOp;
  valueText: string;
}

interface LabelRow {
  id: number;
  key: string;
  value: string;
}

interface NotifyRow {
  id: number;
  channelIds: number[];
}

interface BuilderSnapshot {
  name: string;
  note: string;
  severity: Severity;
  enabled: boolean;
  mergeWindowMinutes: number;
  mergeThreshold: number;
  triggerType: TriggerType;
  pointCode: string;
  eventKey: string;
  service: string;
  deviceIdsText: string;
  groupId: number | null;
  tagKey: string;
  tagValue: string;
  logic: ConditionLogic;
  conditions: ConditionRow[];
  labels: LabelRow[];
  alarmSeverity: Severity;
  alarmMessage: string;
  notifyRows: NotifyRow[];
}

type DocumentFormat = "json" | "yaml";
type TemplateKind = "high" | "low" | "event";

const props = withDefaults(
  defineProps<{
    open: boolean;
    inline?: boolean;
    rule: Rule | null;
    channels: Channel[];
    groups: DeviceGroup[];
    channelsError: string;
  }>(),
  { inline: false },
);

const emit = defineEmits<{
  (event: "update:open", value: boolean): void;
  (event: "saved", rule: Rule): void;
}>();

const SEVERITIES: { value: Severity; label: string }[] = [
  { value: "info", label: "info（提示）" },
  { value: "warning", label: "warning（警告）" },
  { value: "critical", label: "critical（严重）" },
];

const TRIGGER_TYPES: { value: TriggerType; label: string }[] = [
  { value: "telemetry", label: "遥测 telemetry" },
  { value: "event", label: "事件 event" },
  { value: "shadow", label: "影子 shadow" },
  { value: "command", label: "命令 command" },
];

const OPS: { value: ConditionOp; label: string }[] = [
  { value: "eq", label: "eq 等于" },
  { value: "ne", label: "ne 不等于" },
  { value: "gt", label: "gt 大于" },
  { value: "gte", label: "gte 大于等于" },
  { value: "lt", label: "lt 小于" },
  { value: "lte", label: "lte 小于等于" },
  { value: "exists", label: "exists 存在" },
  { value: "in", label: "in 属于" },
  { value: "contains", label: "contains 包含" },
];

const visible = computed({
  get: () => props.open,
  set: (value: boolean) => emit("update:open", value),
});

let sequence = 0;
function nextId(): number {
  sequence += 1;
  return sequence;
}

const name = ref("");
const note = ref("");
const severity = ref<Severity>("warning");
const enabled = ref(true);
const mergeWindowMinutes = ref(0);
const mergeThreshold = ref(5);
const triggerType = ref<TriggerType>("telemetry");
const pointCode = ref("");
const eventKey = ref("");
const service = ref("");
const deviceIdsText = ref("");
const groupId = ref<number | null>(null);
const tagKey = ref("");
const tagValue = ref("");
const logic = ref<ConditionLogic>("all");
const conditions = ref<ConditionRow[]>([
  { id: nextId(), field: "value", op: "gt", valueText: "80" },
]);
const labels = ref<LabelRow[]>([]);
const alarmSeverity = ref<Severity>("warning");
const alarmMessage = ref("");
const notifyRows = ref<NotifyRow[]>([]);
const formError = ref("");
const saving = ref(false);

const documentOpen = ref(false);
const simulateOpen = ref(false);
const simulateContext = ref("");
const simulateResult = ref<RuleTestResult | null>(null);
const simulateError = ref("");
const simulateLoading = ref(false);

const summaryText = computed(() => {
  try {
    return describeRulePayload(buildPayload());
  } catch {
    return "填写名称与告警消息后，这里会生成确定性摘要。";
  }
});
const documentFormat = ref<DocumentFormat>("json");
const documentText = ref("");
const documentError = ref("");
let switchingFormat = false;

const history = ref<BuilderSnapshot[]>([]);
const historyIndex = ref(-1);
let restoring = false;
let recordTimer: ReturnType<typeof setTimeout> | null = null;

function takeSnapshot(): BuilderSnapshot {
  return {
    name: name.value,
    note: note.value,
    severity: severity.value,
    enabled: enabled.value,
    mergeWindowMinutes: mergeWindowMinutes.value,
    mergeThreshold: mergeThreshold.value,
    triggerType: triggerType.value,
    pointCode: pointCode.value,
    eventKey: eventKey.value,
    service: service.value,
    deviceIdsText: deviceIdsText.value,
    groupId: groupId.value,
    tagKey: tagKey.value,
    tagValue: tagValue.value,
    logic: logic.value,
    conditions: conditions.value.map((row) => ({ ...row })),
    labels: labels.value.map((row) => ({ ...row })),
    notifyRows: notifyRows.value.map((row) => ({
      id: row.id,
      channelIds: [...row.channelIds],
    })),
    alarmSeverity: alarmSeverity.value,
    alarmMessage: alarmMessage.value,
  };
}

function applySnapshot(snapshot: BuilderSnapshot): void {
  name.value = snapshot.name;
  note.value = snapshot.note;
  severity.value = snapshot.severity;
  enabled.value = snapshot.enabled;
  mergeWindowMinutes.value = snapshot.mergeWindowMinutes ?? 0;
  mergeThreshold.value = snapshot.mergeThreshold ?? 5;
  triggerType.value = snapshot.triggerType;
  pointCode.value = snapshot.pointCode;
  eventKey.value = snapshot.eventKey;
  service.value = snapshot.service;
  deviceIdsText.value = snapshot.deviceIdsText;
  groupId.value = snapshot.groupId;
  tagKey.value = snapshot.tagKey;
  tagValue.value = snapshot.tagValue;
  logic.value = snapshot.logic;
  conditions.value = snapshot.conditions.map((row) => ({ ...row }));
  labels.value = snapshot.labels.map((row) => ({ ...row }));
  alarmSeverity.value = snapshot.alarmSeverity;
  alarmMessage.value = snapshot.alarmMessage;
  notifyRows.value = snapshot.notifyRows.map((row) => ({
    id: row.id,
    channelIds: [...row.channelIds],
  }));
}

const currentSignature = computed(() => JSON.stringify(takeSnapshot()));

const isDirty = computed(
  () => JSON.stringify(history.value[0]) !== currentSignature.value,
);
const canUndo = computed(() => {
  if (historyIndex.value > 0) return true;
  if (historyIndex.value !== 0) return false;
  return JSON.stringify(history.value[0]) !== currentSignature.value;
});
const canRedo = computed(
  () => historyIndex.value >= 0 && historyIndex.value < history.value.length - 1,
);

function flushRecord(): void {
  if (recordTimer !== null) {
    clearTimeout(recordTimer);
    recordTimer = null;
  }
  if (historyIndex.value < 0) return;
  const signature = currentSignature.value;
  const current = history.value[historyIndex.value];
  if (current && JSON.stringify(current) === signature) return;
  history.value = history.value.slice(0, historyIndex.value + 1);
  history.value.push(JSON.parse(signature) as BuilderSnapshot);
  historyIndex.value = history.value.length - 1;
}

function scheduleRecord(): void {
  if (restoring || !props.open) return;
  if (recordTimer !== null) clearTimeout(recordTimer);
  recordTimer = setTimeout(() => {
    recordTimer = null;
    flushRecord();
  }, 250);
}

async function requestClose(): Promise<void> {
  if (isDirty.value) {
    const confirmed = await confirmDestructive(
      "有未保存的修改，确定返回规则列表吗？",
      "返回规则",
      { confirmButtonText: "放弃修改", cancelButtonText: "继续编辑" },
    );
    if (!confirmed) return;
  }
  visible.value = false;
}

function resetHistory(): void {
  if (recordTimer !== null) {
    clearTimeout(recordTimer);
    recordTimer = null;
  }
  history.value = [takeSnapshot()];
  historyIndex.value = 0;
}

function undo(): void {
  flushRecord();
  if (historyIndex.value <= 0) return;
  restoring = true;
  historyIndex.value -= 1;
  applySnapshot(history.value[historyIndex.value]);
  void nextTick(() => {
    restoring = false;
  });
}

function redo(): void {
  flushRecord();
  if (historyIndex.value >= history.value.length - 1) return;
  restoring = true;
  historyIndex.value += 1;
  applySnapshot(history.value[historyIndex.value]);
  void nextTick(() => {
    restoring = false;
  });
}

watch(currentSignature, () => {
  scheduleRecord();
});

function reset(): void {
  name.value = "";
  note.value = "";
  severity.value = "warning";
  enabled.value = true;
  mergeWindowMinutes.value = 0;
  mergeThreshold.value = 5;
  triggerType.value = "telemetry";
  pointCode.value = "";
  eventKey.value = "";
  service.value = "";
  deviceIdsText.value = "";
  groupId.value = null;
  tagKey.value = "";
  tagValue.value = "";
  logic.value = "all";
  conditions.value = [
    { id: nextId(), field: "value", op: "gt", valueText: "80" },
  ];
  labels.value = [];
  alarmSeverity.value = "warning";
  alarmMessage.value = "";
  notifyRows.value = [];
  formError.value = "";
  saving.value = false;
}

function populate(rule: Rule): void {
  name.value = rule.name;
  note.value = rule.note ?? "";
  severity.value = rule.severity;
  enabled.value = rule.enabled;
  mergeWindowMinutes.value = rule.merge_window_minutes ?? 0;
  mergeThreshold.value = rule.merge_threshold ?? 5;
  triggerType.value = rule.trigger.type;
  pointCode.value = rule.trigger.point_code ?? "";
  eventKey.value = rule.trigger.event_key ?? "";
  service.value = rule.trigger.service ?? "";

  deviceIdsText.value = rule.trigger.device_ids.join(", ");
  groupId.value = rule.trigger.group_id;
  tagKey.value = rule.trigger.tag_key ?? "";
  tagValue.value = rule.trigger.tag_value ?? "";

  logic.value = rule.condition.logic;
  conditions.value = (rule.condition.conditions.length
    ? rule.condition.conditions
    : [{ field: "value", op: "gt" as ConditionOp, value: 0 }]
  ).map((item) => ({
    id: nextId(),
    field: item.field,
    op: item.op,
    valueText: formatConditionValue(item.op, item.value),
  }));
  labels.value = Object.entries(rule.condition.labels ?? {}).map(
    ([key, value]) => ({ id: nextId(), key, value }),
  );

  const alarm = rule.actions.find((action) => action.type === "alarm");
  if (alarm && alarm.type === "alarm") {
    alarmSeverity.value = alarm.severity;
    alarmMessage.value = alarm.message;
  } else {
    alarmSeverity.value = rule.severity;
    alarmMessage.value = "";
  }
  notifyRows.value = rule.actions
    .filter((action) => action.type === "notify")
    .map((action) => ({
      id: nextId(),
      channelIds:
        action.type === "notify" ? [...action.channel_ids] : [],
    }));
  formError.value = "";
}

watch(
  () => [props.open, props.rule] as const,
  ([open]) => {
    if (!open) return;
    if (props.rule) populate(props.rule);
    else reset();
    resetHistory();
    documentOpen.value = false;
    documentError.value = "";
  },
  { immediate: true },
);

function addCondition(): void {
  flushRecord();
  conditions.value.push({
    id: nextId(),
    field: "value",
    op: "eq",
    valueText: "",
  });
  flushRecord();
}

function removeCondition(index: number): void {
  if (conditions.value.length <= 1) return;
  flushRecord();
  conditions.value.splice(index, 1);
  flushRecord();
}

function duplicateCondition(index: number): void {
  const row = conditions.value[index];
  if (!row) return;
  flushRecord();
  conditions.value.splice(index + 1, 0, { ...row, id: nextId() });
  flushRecord();
}

function applyTemplate(command: string): void {
  const kind = command as TemplateKind;
  if (!["high", "low", "event"].includes(kind)) return;
  flushRecord();
  formError.value = "";
  enabled.value = true;
  deviceIdsText.value = "";
  groupId.value = null;
  tagKey.value = "";
  tagValue.value = "";
  labels.value = [];
  notifyRows.value = [];
  pointCode.value = "";
  eventKey.value = "";
  service.value = "";
  logic.value = "all";

  if (kind === "high") {
    name.value = "高温告警";
    note.value = "遥测值大于 80 时触发严重告警。";
    severity.value = "critical";
    triggerType.value = "telemetry";
    conditions.value = [
      { id: nextId(), field: "value", op: "gt", valueText: "80" },
    ];
    alarmSeverity.value = "critical";
    alarmMessage.value = "温度过高：{value}";
  } else if (kind === "low") {
    name.value = "低温告警";
    note.value = "遥测值小于 5 时触发警告。";
    severity.value = "warning";
    triggerType.value = "telemetry";
    conditions.value = [
      { id: nextId(), field: "value", op: "lt", valueText: "5" },
    ];
    alarmSeverity.value = "warning";
    alarmMessage.value = "温度过低：{value}";
  } else {
    name.value = "设备事件";
    note.value = "接收设备事件并生成提示告警。";
    severity.value = "info";
    triggerType.value = "event";
    conditions.value = [
      { id: nextId(), field: "event_key", op: "exists", valueText: "true" },
    ];
    alarmSeverity.value = "info";
    alarmMessage.value = "设备事件：{event_key}";
  }
  formError.value = "";
  flushRecord();
}

function addLabel(): void {
  flushRecord();
  labels.value.push({ id: nextId(), key: "", value: "" });
  flushRecord();
}

function removeLabel(index: number): void {
  flushRecord();
  labels.value.splice(index, 1);
  flushRecord();
}

function addNotify(): void {
  flushRecord();
  notifyRows.value.push({ id: nextId(), channelIds: [] });
  flushRecord();
}

function removeNotify(index: number): void {
  flushRecord();
  notifyRows.value.splice(index, 1);
  flushRecord();
}

function isNumericField(row: ConditionRow): boolean {
  const field = row.field.trim();
  return (
    field === "value" ||
    field.startsWith("reported.") ||
    field.startsWith("desired.")
  );
}

function valuePlaceholder(row: ConditionRow): string {
  if (row.op === "in") return "多个值用逗号分隔，例如 1, 2, 3";
  if (row.op === "contains") return "包含的文本，或逗号分隔的多个值";
  if (["gt", "gte", "lt", "lte"].includes(row.op)) return "输入数字";
  return isNumericField(row) ? "输入数字或文本" : "输入文本";
}

function formatConditionValue(_op: ConditionOp, value: unknown): string {
  if (Array.isArray(value)) {
    return value.map((item) => String(item)).join(", ");
  }
  if (value === null || value === undefined) return "";
  return String(value);
}

function parseListValue(raw: string, label: string): unknown[] {
  if (raw.startsWith("[")) {
    let parsed: unknown;
    try {
      parsed = JSON.parse(raw);
    } catch {
      throw new Error(`条件 ${label} 的列表格式不正确`);
    }
    if (Array.isArray(parsed)) return parsed;
  }
  const parts = raw
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
  if (parts.length === 0) {
    throw new Error(`条件 ${label} 至少需要一个值`);
  }
  return parts.map((part) => {
    if (part === "true") return true;
    if (part === "false") return false;
    if (/^-?\d+(\.\d+)?$/.test(part)) return Number(part);
    return part;
  });
}

function parseDeviceIds(raw: string): number[] {
  const parts = raw
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
  const ids = parts.map((item) => Number(item));
  if (ids.some((id) => !Number.isInteger(id) || id <= 0)) {
    throw new Error("设备 ID 必须是正整数");
  }
  if (new Set(ids).size !== ids.length) {
    throw new Error("设备 ID 不能重复");
  }
  return ids;
}

function parseValue(row: ConditionRow): unknown {
  const raw = row.valueText.trim();
  const label = row.field || "?";
  if (row.op === "exists") {
    if (raw === "true") return true;
    if (raw === "false") return false;
    throw new Error(`条件 ${label} 请选择“存在”或“不存在”`);
  }
  if (row.op === "contains") {
    if (!raw) throw new Error(`条件 ${label} 缺少值`);
    if (raw.startsWith("[")) {
      try {
        const parsed: unknown = JSON.parse(raw);
        if (Array.isArray(parsed)) return parsed;
      } catch {
        // A plain string that happens to start with "[" is not a list.
      }
    }
    return raw;
  }
  if (row.op === "in") {
    if (!raw) throw new Error(`条件 ${label} 缺少值`);
    return parseListValue(raw, label);
  }
  if (["gt", "gte", "lt", "lte"].includes(row.op)) {
    if (!raw || !/^-?\d+(\.\d+)?$/.test(raw)) {
      throw new Error(`条件 ${label} 需要数字值`);
    }
    return Number(raw);
  }
  // eq / ne: keep the user's text; numeric fields accept plain numbers.
  if (raw === "true") return true;
  if (raw === "false") return false;
  if (isNumericField(row) && /^-?\d+(\.\d+)?$/.test(raw)) {
    return Number(raw);
  }
  return raw;
}

function buildPayload(): RulePayload {
  if (!name.value.trim()) throw new Error("请输入规则名称");
  if (!alarmMessage.value.trim()) throw new Error("请输入告警消息");

  const trigger: RuleTrigger = {
    type: triggerType.value,
    device_ids: [],
    group_id: null,
    tag_key: null,
    tag_value: null,
    point_code: null,
    event_key: null,
    service: null,
  };
  if (triggerType.value === "telemetry" && pointCode.value.trim()) {
    trigger.point_code = pointCode.value.trim();
  }
  if (triggerType.value === "event" && eventKey.value.trim()) {
    trigger.event_key = eventKey.value.trim();
  }
  if (triggerType.value === "command" && service.value.trim()) {
    trigger.service = service.value.trim();
  }
  if (deviceIdsText.value.trim()) {
    trigger.device_ids = parseDeviceIds(deviceIdsText.value);
  }
  if (groupId.value !== null && groupId.value !== undefined) {
    if (!Number.isInteger(groupId.value) || groupId.value <= 0) {
      throw new Error("分组 ID 必须是正整数");
    }
    trigger.group_id = groupId.value;
  }
  if (tagKey.value.trim() || tagValue.value.trim()) {
    trigger.tag_key = tagKey.value.trim() || null;
    trigger.tag_value = tagValue.value.trim() || null;
  }

  const items: RuleConditionItem[] = conditions.value.map((row) => {
    if (!row.field.trim()) throw new Error("条件字段不能为空");
    return {
      field: row.field.trim(),
      op: row.op,
      value: parseValue(row),
    };
  });

  const labelMap: Record<string, string> = {};
  for (const label of labels.value) {
    const key = label.key.trim();
    if (!key) {
      if (label.value.trim()) throw new Error("标签键不能为空");
      continue;
    }
    labelMap[key] = label.value.trim();
  }

  const actions: RuleAction[] = [
    {
      type: "alarm",
      severity: alarmSeverity.value,
      message: alarmMessage.value.trim(),
    },
  ];
  for (const row of notifyRows.value) {
    if (row.channelIds.length) {
      actions.push({
        type: "notify",
        channel_ids: [...row.channelIds],
      });
    }
  }

  return {
    name: name.value.trim(),
    note: note.value.trim() || null,
    enabled: enabled.value,
    severity: severity.value,
    merge_window_minutes: mergeWindowMinutes.value,
    merge_threshold: mergeThreshold.value,
    trigger,
    condition: {
      logic: logic.value,
      conditions: items,
      labels: labelMap,
    },
    actions,
  };
}

function currentDocument(): RulePayload {
  const trigger: RuleTrigger = {
    type: triggerType.value,
    device_ids: [],
    group_id: null,
    tag_key: null,
    tag_value: null,
    point_code: null,
    event_key: null,
    service: null,
  };
  try {
    trigger.device_ids = parseDeviceIds(deviceIdsText.value);
  } catch {
    trigger.device_ids = [];
  }
  if (groupId.value !== null && groupId.value !== undefined) {
    trigger.group_id = groupId.value;
  }
  if (triggerType.value === "telemetry" && pointCode.value.trim()) {
    trigger.point_code = pointCode.value.trim();
  }
  if (triggerType.value === "event" && eventKey.value.trim()) {
    trigger.event_key = eventKey.value.trim();
  }
  if (triggerType.value === "command" && service.value.trim()) {
    trigger.service = service.value.trim();
  }
  if (tagKey.value.trim() || tagValue.value.trim()) {
    trigger.tag_key = tagKey.value.trim() || null;
    trigger.tag_value = tagValue.value.trim() || null;
  }

  const items: RuleConditionItem[] = conditions.value.map((row) => {
    let value: unknown = row.valueText;
    try {
      value = parseValue(row);
    } catch {
      value = row.valueText;
    }
    return {
      field: row.field.trim(),
      op: row.op,
      value,
    };
  });

  const labelMap: Record<string, string> = {};
  for (const label of labels.value) {
    const key = label.key.trim();
    if (key) labelMap[key] = label.value.trim();
  }

  const actions: RuleAction[] = [
    {
      type: "alarm",
      severity: alarmSeverity.value,
      message: alarmMessage.value.trim(),
    },
  ];
  for (const row of notifyRows.value) {
    if (row.channelIds.length) {
      actions.push({ type: "notify", channel_ids: [...row.channelIds] });
    }
  }

  return {
    name: name.value.trim(),
    note: note.value.trim() || null,
    severity: severity.value,
    enabled: enabled.value,
    merge_window_minutes: mergeWindowMinutes.value,
    merge_threshold: mergeThreshold.value,
    trigger,
    condition: {
      logic: logic.value,
      conditions: items,
      labels: labelMap,
    },
    actions,
  };
}

function serializeDocument(value: unknown, format: DocumentFormat): string {
  return format === "json"
    ? JSON.stringify(value, null, 2)
    : stringifyYaml(value, { indent: 2 });
}

function parseDocumentText(text: string, format: DocumentFormat): unknown {
  const source = text.trim();
  if (!source) throw new Error("文档内容为空");
  if (format === "json") {
    try {
      return JSON.parse(source);
    } catch (reason) {
      throw new Error(`JSON 解析失败：${errorMessage(reason)}`);
    }
  }
  try {
    return parseYaml(source);
  } catch (reason) {
    throw new Error(
      `YAML 解析失败：${reason instanceof Error ? reason.message : String(reason)}`,
    );
  }
}

function openDocument(): void {
  documentError.value = "";
  try {
    documentText.value = serializeDocument(
      currentDocument(),
      documentFormat.value,
    );
  } catch (reason) {
    documentText.value = "";
    documentError.value = `无法生成文档：${errorMessage(reason)}`;
  }
  documentOpen.value = true;
}

function openSimulate(): void {
  formError.value = "";
  try {
    buildPayload();
  } catch (reason) {
    formError.value = errorMessage(reason);
    return;
  }
  simulateResult.value = null;
  simulateError.value = "";
  const deviceIds = parseDeviceIds(deviceIdsText.value);
  simulateContext.value = JSON.stringify(
    {
      value: 90,
      point_code: pointCode.value.trim() || "T01",
      ...(deviceIds.length ? { device_id: deviceIds[0] } : {}),
    },
    null,
    2,
  );
  simulateOpen.value = true;
}

async function runSimulate(): Promise<void> {
  simulateError.value = "";
  let context: Record<string, unknown>;
  try {
    const parsed = JSON.parse(simulateContext.value) as unknown;
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      throw new Error("模拟数据必须是 JSON 对象");
    }
    context = parsed as Record<string, unknown>;
  } catch (reason) {
    simulateError.value = `模拟数据无效：${errorMessage(reason)}`;
    return;
  }
  simulateLoading.value = true;
  try {
    const rule = buildPayload();
    const deviceId =
      typeof context.device_id === "number" ? context.device_id : null;
    simulateResult.value = await rulesApi.simulate({
      rule,
      context,
      device_id: deviceId,
    });
  } catch (reason) {
    simulateError.value = `试运行失败：${errorMessage(reason)}`;
  } finally {
    simulateLoading.value = false;
  }
}

function applyDocumentText(): void {
  documentError.value = "";
  let parsed: unknown;
  try {
    parsed = parseDocumentText(documentText.value, documentFormat.value);
  } catch (reason) {
    documentError.value = errorMessage(reason);
    return;
  }
  let snapshot: BuilderSnapshot;
  try {
    snapshot = snapshotFromDocument(parsed);
  } catch (reason) {
    documentError.value = `文档结构无效：${errorMessage(reason)}`;
    return;
  }
  flushRecord();
  applySnapshot(snapshot);
  formError.value = "";
  flushRecord();
  documentOpen.value = false;
}

watch(documentFormat, (next, previous) => {
  if (!documentOpen.value || switchingFormat) return;
  switchingFormat = true;
  try {
    const value = parseDocumentText(documentText.value, previous);
    documentText.value = serializeDocument(value, next);
    documentError.value = "";
  } catch (reason) {
    documentError.value = `无法切换格式：${errorMessage(reason)}`;
    documentFormat.value = previous;
    void nextTick(() => {
      switchingFormat = false;
    });
    return;
  }
  switchingFormat = false;
});

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function requireRecord(
  value: unknown,
  label: string,
): Record<string, unknown> {
  if (!isRecord(value)) throw new Error(`${label} 必须是对象`);
  return value;
}

function rejectUnknownKeys(
  value: Record<string, unknown>,
  allowed: string[],
  label: string,
): void {
  const unknown = Object.keys(value).filter((key) => !allowed.includes(key));
  if (unknown.length) {
    throw new Error(`${label} 包含未知字段：${unknown.join(", ")}`);
  }
}

function requireString(value: unknown, label: string): string {
  if (typeof value !== "string") throw new Error(`${label} 必须是字符串`);
  return value;
}

function optionalString(
  value: unknown,
  label: string,
  max: number,
): string {
  if (value === null || value === undefined) return "";
  if (typeof value !== "string") {
    throw new Error(`${label} 必须是字符串或 null`);
  }
  if (value.length > max) throw new Error(`${label} 不能超过 ${max} 个字符`);
  return value;
}

function requireSeverity(value: unknown, label: string): Severity {
  const text = requireString(value, label);
  if (!SEVERITIES.some((item) => item.value === text)) {
    throw new Error(`${label} 必须是 info、warning 或 critical`);
  }
  return text as Severity;
}

function snapshotFromDocument(parsed: unknown): BuilderSnapshot {
  const document = requireRecord(parsed, "文档");
  rejectUnknownKeys(
    document,
    [
      "name",
      "note",
      "severity",
      "enabled",
      "merge_window_minutes",
      "merge_threshold",
      "trigger",
      "condition",
      "actions",
    ],
    "文档",
  );

  const documentName = requireString(document.name, "name").trim();
  if (!documentName || documentName.length > 128) {
    throw new Error("name 长度必须在 1-128 之间");
  }
  const documentNote = optionalString(document.note, "note", 512);
  const documentSeverity = requireSeverity(document.severity, "severity");
  const documentEnabled =
    document.enabled === undefined ? true : document.enabled;
  if (typeof documentEnabled !== "boolean") {
    throw new Error("enabled 必须是布尔值");
  }
  const documentMergeWindow = document.merge_window_minutes ?? 0;
  if (
    typeof documentMergeWindow !== "number" ||
    !Number.isInteger(documentMergeWindow) ||
    documentMergeWindow < 0 ||
    documentMergeWindow > 1440
  ) {
    throw new Error("merge_window_minutes 必须是 0-1440 的整数");
  }
  const documentMergeThreshold = document.merge_threshold ?? 5;
  if (
    typeof documentMergeThreshold !== "number" ||
    !Number.isInteger(documentMergeThreshold) ||
    documentMergeThreshold < 2 ||
    documentMergeThreshold > 100
  ) {
    throw new Error("merge_threshold 必须是 2-100 的整数");
  }

  const trigger = requireRecord(document.trigger, "trigger");
  rejectUnknownKeys(
    trigger,
    [
      "type",
      "device_ids",
      "group_id",
      "tag_key",
      "tag_value",
      "point_code",
      "event_key",
      "service",
    ],
    "trigger",
  );
  const documentTriggerType = requireString(trigger.type, "trigger.type");
  if (!TRIGGER_TYPES.some((item) => item.value === documentTriggerType)) {
    throw new Error("trigger.type 必须是 telemetry、event、shadow 或 command");
  }
  const rawDeviceIds = trigger.device_ids ?? [];
  if (!Array.isArray(rawDeviceIds)) {
    throw new Error("trigger.device_ids 必须是整数列表");
  }
  const deviceIds = rawDeviceIds.map((item, index) => {
    if (typeof item !== "number" || !Number.isInteger(item) || item <= 0) {
      throw new Error(`trigger.device_ids[${index}] 必须是正整数`);
    }
    return item;
  });
  if (new Set(deviceIds).size !== deviceIds.length) {
    throw new Error("trigger.device_ids 不能重复");
  }
  const rawGroupId = trigger.group_id ?? null;
  if (
    rawGroupId !== null &&
    (typeof rawGroupId !== "number" ||
      !Number.isInteger(rawGroupId) ||
      rawGroupId <= 0)
  ) {
    throw new Error("trigger.group_id 必须是正整数或 null");
  }

  const condition = requireRecord(document.condition, "condition");
  rejectUnknownKeys(
    condition,
    ["logic", "conditions", "labels", "window_seconds", "min_count"],
    "condition",
  );
  if (
    condition.window_seconds !== undefined &&
    condition.window_seconds !== null
  ) {
    throw new Error("本版本不支持 condition.window_seconds");
  }
  if (condition.min_count !== undefined && condition.min_count !== null) {
    throw new Error("本版本不支持 condition.min_count");
  }
  const rawLogic =
    condition.logic === undefined
      ? "all"
      : requireString(condition.logic, "condition.logic");
  if (rawLogic !== "all" && rawLogic !== "any") {
    throw new Error("condition.logic 必须是 all 或 any");
  }
  const rawConditions = condition.conditions;
  if (!Array.isArray(rawConditions) || rawConditions.length === 0) {
    throw new Error("condition.conditions 必须至少包含一个条件");
  }
  const conditionRows: ConditionRow[] = rawConditions.map((raw, index) => {
    const item = requireRecord(raw, `condition.conditions[${index}]`);
    rejectUnknownKeys(
      item,
      ["field", "op", "value"],
      `condition.conditions[${index}]`,
    );
    const field = requireString(
      item.field,
      `condition.conditions[${index}].field`,
    ).trim();
    if (!field) {
      throw new Error(`condition.conditions[${index}].field 不能为空`);
    }
    const op = requireString(item.op, `condition.conditions[${index}].op`);
    if (!OPS.some((entry) => entry.value === op)) {
      throw new Error(`condition.conditions[${index}].op 运算符无效`);
    }
    if (!("value" in item)) {
      throw new Error(`condition.conditions[${index}].value 缺少 value`);
    }
    return {
      id: nextId(),
      field,
      op: op as ConditionOp,
      valueText: formatConditionValue(op as ConditionOp, item.value),
    };
  });

  const rawLabels = condition.labels ?? {};
  const labelRecord = requireRecord(rawLabels, "condition.labels");
  const labelRows: LabelRow[] = Object.entries(labelRecord).map(
    ([key, value]) => {
      if (!key.trim()) throw new Error("condition.labels 的键不能为空");
      if (typeof value !== "string") {
        throw new Error(`condition.labels.${key} 必须是字符串`);
      }
      return { id: nextId(), key, value };
    },
  );

  const rawActions = document.actions;
  if (!Array.isArray(rawActions) || rawActions.length === 0) {
    throw new Error("actions 必须至少包含一个动作");
  }
  let alarmCount = 0;
  let alarmSeverityValue = documentSeverity;
  let alarmMessageValue = "";
  const notifyRowsValue: NotifyRow[] = [];
  rawActions.forEach((raw, index) => {
    const action = requireRecord(raw, `actions[${index}]`);
    const actionType = requireString(action.type, `actions[${index}].type`);
    if (actionType === "alarm") {
      alarmCount += 1;
      if (alarmCount > 1) throw new Error("alarm 动作最多只能有一个");
      rejectUnknownKeys(
        action,
        ["type", "severity", "message"],
        `actions[${index}]`,
      );
      const message = requireString(
        action.message,
        `actions[${index}].message`,
      );
      if (!message.trim() || message.length > 512) {
        throw new Error(`actions[${index}].message 长度必须在 1-512 之间`);
      }
      alarmMessageValue = message;
      alarmSeverityValue =
        action.severity === undefined
          ? documentSeverity
          : requireSeverity(action.severity, `actions[${index}].severity`);
    } else if (actionType === "notify") {
      rejectUnknownKeys(action, ["type", "channel_ids"], `actions[${index}]`);
      const rawChannelIds = action.channel_ids;
      if (!Array.isArray(rawChannelIds) || rawChannelIds.length === 0) {
        throw new Error(
          `actions[${index}].channel_ids 必须是非空整数列表`,
        );
      }
      const channelIds = rawChannelIds.map((item, channelIndex) => {
        if (typeof item !== "number" || !Number.isInteger(item) || item <= 0) {
          throw new Error(
            `actions[${index}].channel_ids[${channelIndex}] 必须是正整数`,
          );
        }
        return item;
      });
      notifyRowsValue.push({ id: nextId(), channelIds });
    } else {
      throw new Error(`actions[${index}].type 必须是 alarm 或 notify`);
    }
  });
  if (alarmCount === 0) {
    throw new Error("actions 必须包含一个 alarm 动作");
  }

  return {
    name: documentName,
    note: documentNote,
    severity: documentSeverity,
    enabled: documentEnabled,
    mergeWindowMinutes: documentMergeWindow,
    mergeThreshold: documentMergeThreshold,
    triggerType: documentTriggerType as TriggerType,
    pointCode: optionalString(trigger.point_code, "trigger.point_code", 64),
    eventKey: optionalString(trigger.event_key, "trigger.event_key", 64),
    service: optionalString(trigger.service, "trigger.service", 64),
    deviceIdsText: deviceIds.join(", "),
    groupId: rawGroupId as number | null,
    tagKey: optionalString(trigger.tag_key, "trigger.tag_key", 64),
    tagValue: optionalString(trigger.tag_value, "trigger.tag_value", 256),
    logic: rawLogic as ConditionLogic,
    conditions: conditionRows,
    labels: labelRows,
    alarmSeverity: alarmSeverityValue,
    alarmMessage: alarmMessageValue,
    notifyRows: notifyRowsValue,
  };
}

function onKeydown(event: KeyboardEvent): void {
  if (!props.open) return;
  const modifier = event.ctrlKey || event.metaKey;
  if (!modifier) return;
  const key = event.key.toLowerCase();
  const target = event.target as HTMLElement | null;
  const tag = target?.tagName;
  const editing =
    target?.isContentEditable ||
    tag === "INPUT" ||
    tag === "TEXTAREA" ||
    tag === "SELECT";

  if (key === "s") {
    event.preventDefault();
    if (!documentOpen.value && !saving.value) void save();
    return;
  }
  if (editing || documentOpen.value) return;

  if (key === "z") {
    event.preventDefault();
    if (event.shiftKey) redo();
    else undo();
  } else if (key === "y") {
    event.preventDefault();
    redo();
  }
}

onMounted(() => {
  window.addEventListener("keydown", onKeydown);
});

onBeforeUnmount(() => {
  window.removeEventListener("keydown", onKeydown);
  if (recordTimer !== null) clearTimeout(recordTimer);
});

async function save(): Promise<void> {
  formError.value = "";
  saving.value = true;
  try {
    const payload = buildPayload();
    const saved = props.rule
      ? await rulesApi.update(props.rule.id, payload)
      : await rulesApi.create(payload);
    emit("saved", saved);
    visible.value = false;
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
</script>

<style scoped>
.builder {
  display: grid;
  gap: 18px;
  max-height: 66vh;
  overflow-y: auto;
  padding-right: 4px;
}

.inline-editor-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
}

.inline-back {
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--blue);
  font: inherit;
  font-size: var(--text-base);
  font-weight: 600;
}

.inline-title {
  margin: 0;
  color: var(--ink);
  font-size: var(--text-2xl);
  font-weight: 650;
  letter-spacing: -0.015em;
}

.inline-dirty {
  padding: 2px 8px;
  border-radius: 999px;
  background: color-mix(in srgb, var(--amber) 12%, var(--card));
  color: var(--amber);
  font-size: var(--text-xs);
  font-weight: 600;
}

.inline-hint {
  margin-left: auto;
  color: var(--muted);
  font-size: var(--text-xs);
}

.builder-toolbar {
  position: sticky;
  top: 0;
  z-index: 2;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  padding: 8px 10px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--card);
}

.toolbar-group {
  display: flex;
  align-items: center;
  gap: 6px;
}

.toolbar-button {
  padding: 5px 10px;
  border: 1px solid var(--line);
  border-radius: 7px;
  background: var(--card);
  color: var(--ink);
  font-size: 12px;
}

.toolbar-button:disabled {
  opacity: 0.45;
}

.toolbar-hint {
  margin-left: auto;
  color: var(--muted);
  font-size: 12px;
}

.document-body {
  display: grid;
  gap: 10px;
}

.document-body :deep(.el-tabs__header) {
  margin-bottom: 10px;
}

.document-body :deep(.el-tabs__nav-wrap::after) {
  height: 1px;
  background: var(--line);
}

.document-body :deep(.el-tabs__item) {
  height: 40px;
  margin-right: 18px;
  padding: 0;
  color: var(--muted);
  font-size: 12px;
  font-weight: 400;
}

.document-body :deep(.el-tabs__item:hover) {
  color: var(--ink);
}

.document-body :deep(.el-tabs__item.is-active) {
  color: var(--blue);
  font-weight: 600;
}

.document-body :deep(.el-tabs__active-bar) {
  height: 2px;
  background: var(--blue);
}

.section {
  display: grid;
  gap: 10px;
  padding-bottom: 16px;
  border-bottom: 1px solid var(--line);
}

.section:last-child {
  border-bottom: 0;
  padding-bottom: 0;
}

.section h3 {
  margin: 0;
  color: var(--ink);
  font-size: 13px;
}

.grid {
  display: grid;
  gap: 10px;
}

.grid.two {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

.field {
  display: grid;
  gap: 6px;
}

.field.inline {
  grid-template-columns: auto 1fr;
  align-items: center;
}

.field.narrow {
  max-width: 280px;
}

.field.full {
  grid-column: 1 / -1;
}

.field-label {
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
}

.hint {
  color: var(--muted);
  font-size: 12px;
  line-height: 1.5;
}

.condition-list,
.labels {
  display: grid;
  gap: 8px;
}

.condition-row {
  display: grid;
  grid-template-columns:
    minmax(150px, 1.3fr) 110px minmax(150px, 1fr) 32px 32px;
  gap: 8px;
  align-items: center;
}

.value-select {
  width: 100%;
}

.label-row {
  display: grid;
  grid-template-columns: minmax(140px, 1fr) minmax(140px, 1fr) 32px;
  gap: 8px;
  align-items: center;
}

.notify-section {
  display: grid;
  gap: 8px;
}

.notify-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 32px;
  gap: 8px;
  align-items: center;
}

.form-warning {
  margin: 0;
  padding: 8px 10px;
  border: 1px solid color-mix(in srgb, var(--amber) 30%, var(--line));
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--amber) 7%, var(--card));
  color: var(--amber);
  font-size: 12px;
}

.icon-remove {
  width: 30px;
  height: 30px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--card);
  color: var(--muted);
  font-size: 16px;
  line-height: 1;
}

.icon-remove:disabled {
  opacity: 0.4;
}

.add-button {
  justify-self: start;
  padding: 5px 12px;
  border: 1px dashed color-mix(in srgb, var(--blue) 30%, var(--line));
  border-radius: 8px;
  background: transparent;
  color: var(--blue);
  font-size: 12px;
}

.form-error {
  margin: 0;
  padding: 9px 12px;
  border: 1px solid color-mix(in srgb, var(--red) 30%, var(--line));
  border-radius: 8px;
  background: color-mix(in srgb, var(--red) 6%, var(--card));
  color: var(--red);
  font-size: 12px;
}

@media (max-width: 760px) {
  .grid.two,
  .condition-row,
  .label-row {
    grid-template-columns: 1fr;
  }

  .icon-remove {
    justify-self: end;
  }
}
</style>

<style>
.rule-inline-dialog .el-dialog__body {
  width: 100%;
  max-width: 1080px;
  margin: 0 auto;
  padding: 16px 24px 24px;
}

.rule-inline-dialog .el-dialog__header {
  padding: 20px 24px 12px;
  border-bottom: 1px solid var(--line-soft);
}

.rule-inline-dialog .el-dialog__footer {
  position: sticky;
  bottom: 0;
  z-index: 2;
  background: var(--card);
  border-top: 1px solid var(--line-soft);
}

.rule-summary {
  margin: 0 0 10px;
  padding: 9px 12px;
  border: 1px solid color-mix(in srgb, var(--blue) 18%, var(--line));
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--blue) 5%, var(--card));
  color: var(--ink);
  font-size: 12px;
  line-height: 1.6;
}

.simulate-body {
  display: grid;
  gap: 12px;
}

.simulate-summary {
  margin: 0;
  padding: 10px 12px;
  border-radius: var(--radius-sm);
  background: var(--surface-muted);
  font-size: 12px;
  line-height: 1.6;
}

.simulate-badges {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.simulate-badge {
  padding: 3px 8px;
  border-radius: 999px;
  background: var(--surface-muted);
  color: var(--muted);
  font-size: 12px;
}

.simulate-badge.is-ok {
  background: color-mix(in srgb, var(--green) 10%, var(--card));
  color: var(--green);
}

.simulate-section {
  display: grid;
  gap: 6px;
}

.simulate-section h4 {
  margin: 0;
  font-size: 12px;
}

.simulate-list {
  display: grid;
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.simulate-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  padding: 7px 9px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  font-size: 12px;
}

.simulate-row.is-ok {
  border-color: color-mix(in srgb, var(--green) 25%, var(--line));
}

.simulate-row.is-muted {
  color: var(--muted);
}

.simulate-message {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
}
</style>
