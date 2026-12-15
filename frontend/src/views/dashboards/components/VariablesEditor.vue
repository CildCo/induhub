<template>
  <section class="variables" aria-label="看板变量" data-testid="variables-editor">
    <header class="variables-head">
      <div>
        <h2 class="panel-title">看板变量</h2>
        <p class="panel-hint">
          在组件配置中使用 <span class="mono">${key}</span> 引用变量值。
        </p>
      </div>
      <button
        type="button"
        class="add-button"
        data-testid="variable-add"
        :disabled="variables.length >= MAX_VARIABLES"
        @click="addVariable"
      >
        <IndustrialIcon name="plus" :size="13" />
        添加
      </button>
    </header>

    <p class="limit-hint">
      {{ variables.length }} / {{ MAX_VARIABLES }} 个变量
    </p>

    <p v-if="variables.length === 0" class="empty-hint">
      暂无变量。变量可让同一看板按设备、点位或站点复用。
    </p>

    <div v-else class="variable-list">
      <div
        v-for="(variable, index) in variables"
        :key="index"
        class="variable-row"
        :data-testid="`variable-row-${index}`"
      >
        <div class="row-fields">
          <label class="field">
            <span class="field-label">变量名</span>
            <el-input
              :model-value="variable.key"
              maxlength="32"
              placeholder="例如 device_a"
              :data-testid="`variable-key-${index}`"
              @update:model-value="updateField(index, 'key', $event)"
            />
          </label>
          <label class="field">
            <span class="field-label">类型</span>
            <el-select
              :model-value="variable.type"
              :data-testid="`variable-type-${index}`"
              @update:model-value="updateType(index, $event)"
            >
              <el-option label="设备" value="device" />
              <el-option label="点位" value="point" />
              <el-option label="站点" value="site" />
            </el-select>
          </label>
        </div>
        <div class="row-fields">
          <label class="field">
            <span class="field-label">默认值</span>
            <el-input
              v-if="variable.type === 'point'"
              :model-value="String(variable.default)"
              maxlength="64"
              placeholder="点位编码"
              data-testid="variable-default"
              @change="updateDefault(index, $event)"
            />
            <el-input
              v-else
              type="number"
              :model-value="String(variable.default)"
              placeholder="0"
              data-testid="variable-default"
              @change="updateDefault(index, $event)"
            />
          </label>
          <label class="field">
            <span class="field-label">显示名称（可选）</span>
            <el-input
              :model-value="variable.label ?? ''"
              maxlength="64"
              @update:model-value="updateField(index, 'label', $event)"
            />
          </label>
        </div>

        <p
          v-if="keyError(index)"
          class="inline-error"
          role="alert"
          :data-testid="`variable-error-${index}`"
        >
          {{ keyError(index) }}
        </p>

        <div class="row-actions">
          <button
            type="button"
            class="ghost-button"
            :disabled="!variable.key"
            @click="copyPlaceholder(variable.key)"
          >
            <span class="mono">{{ toPlaceholder(variable.key) }}</span>
            {{ copiedKey === variable.key ? "已复制" : "复制占位" }}
          </button>
          <button
            type="button"
            class="danger-button"
            :data-testid="`variable-remove-${index}`"
            @click="removeVariable(index)"
          >
            删除
          </button>
        </div>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { ref } from "vue";
import IndustrialIcon from "../../../components/icons/IndustrialIcon.vue";
import {
  MAX_VARIABLES,
  VARIABLE_KEY_RE,
  type DashboardVariable,
  type VariableType,
} from "../types";

const props = defineProps<{
  variables: DashboardVariable[];
}>();

const emit = defineEmits<{
  (e: "update", variables: DashboardVariable[]): void;
}>();

const copiedKey = ref("");

function keyError(index: number): string {
  const variable = props.variables[index];
  if (!variable) return "";
  const key = variable.key;
  if (!key) return "请输入变量名";
  if (!VARIABLE_KEY_RE.test(key)) {
    return "仅限小写字母开头，包含小写字母、数字和下划线";
  }
  if (props.variables.some((item, other) => other !== index && item.key === key)) {
    return "变量名重复";
  }
  return "";
}

function emitUpdate(next: DashboardVariable[]): void {
  emit("update", next);
}

function updateField(
  index: number,
  field: "key" | "label",
  raw: unknown,
): void {
  const next = props.variables.map((variable, other) =>
    other === index
      ? { ...variable, [field]: String(raw ?? "") }
      : variable,
  );
  emitUpdate(next);
}

function updateType(index: number, raw: unknown): void {
  const type: VariableType =
    raw === "point" || raw === "site" ? raw : "device";
  const next = props.variables.map((variable, other) =>
    other === index ? { ...variable, type } : variable,
  );
  emitUpdate(next);
}

function updateDefault(index: number, raw: unknown): void {
  const variable = props.variables[index];
  if (!variable) return;
  let value: number | string;
  if (variable.type === "point") {
    value = String(raw ?? "");
  } else {
    const text = String(raw ?? "").trim();
    const number = Number(text);
    value = text !== "" && Number.isFinite(number) ? number : 0;
  }
  const next = props.variables.map((item, other) =>
    other === index ? { ...item, default: value } : item,
  );
  emitUpdate(next);
}

function addVariable(): void {
  if (props.variables.length >= MAX_VARIABLES) return;
  const used = new Set(props.variables.map((variable) => variable.key));
  let index = props.variables.length + 1;
  let key = `v${index}`;
  while (used.has(key)) {
    index += 1;
    key = `v${index}`;
  }
  emitUpdate([
    ...props.variables,
    { key, type: "device", default: 0 },
  ]);
}

function removeVariable(index: number): void {
  emitUpdate(props.variables.filter((_, other) => other !== index));
}

function toPlaceholder(key: string): string {
  return "${" + key + "}";
}

async function copyPlaceholder(key: string): Promise<void> {
  if (!key) return;
  try {
    await navigator.clipboard.writeText(toPlaceholder(key));
    copiedKey.value = key;
    window.setTimeout(() => {
      if (copiedKey.value === key) copiedKey.value = "";
    }, 1800);
  } catch {
    copiedKey.value = "";
  }
}
</script>

<style scoped>
.variables {
  display: grid;
  gap: 9px;
  padding: 14px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--card);
  box-shadow: var(--shadow-1);
}

.variables-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
}

.panel-title {
  margin: 0;
  font-size: 14px;
  font-weight: 650;
}

.panel-hint {
  margin: 2px 0 0;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.45;
}

.add-button {
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: 4px;
  padding: 4px 9px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--card);
  color: var(--ink);
  font-size: 12px;
}

.add-button:hover:not(:disabled) {
  border-color: color-mix(in srgb, var(--blue) 32%, var(--line));
  color: var(--blue);
}

.add-button:disabled {
  opacity: 0.5;
}

.limit-hint {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
}

.empty-hint {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.5;
}

.variable-list {
  display: grid;
  gap: 9px;
}

.variable-row {
  display: grid;
  gap: 7px;
  padding: 9px;
  border: 1px solid var(--line);
  border-radius: 10px;
  background: color-mix(in srgb, var(--bg) 42%, var(--card));
}

.row-fields {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 7px;
}

.field {
  display: grid;
  min-width: 0;
  gap: 4px;
}

.field-label {
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
}

.inline-error {
  margin: 0;
  color: var(--red);
  font-size: 12px;
  line-height: 1.4;
}

.row-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.ghost-button {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 7px;
  border: 1px solid transparent;
  border-radius: 7px;
  background: transparent;
  color: var(--muted);
  font-size: 12px;
}

.ghost-button:hover:not(:disabled) {
  border-color: var(--line);
  color: var(--ink);
}

.ghost-button:disabled {
  opacity: 0.45;
}

.danger-button {
  padding: 3px 8px;
  border: 1px solid color-mix(in srgb, var(--red) 30%, var(--line));
  border-radius: 7px;
  background: var(--card);
  color: var(--red);
  font-size: 12px;
}
</style>
