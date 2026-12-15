<template>
  <div class="model-table-wrap">
    <table class="data-table model-table">
      <caption class="sr-only">物模型属性</caption>
      <colgroup>
        <col style="width: 15%" />
        <col style="width: 15%" />
        <col style="width: 10%" />
        <col style="width: 10%" />
        <col style="width: 9%" />
        <col style="width: 33%" />
        <col v-if="!readonly" style="width: 8%" />
      </colgroup>
      <thead>
        <tr>
          <th scope="col">名称</th>
          <th scope="col">标识</th>
          <th scope="col">类型</th>
          <th scope="col">访问</th>
          <th scope="col">单位</th>
          <th scope="col">约束</th>
          <th v-if="!readonly" scope="col" class="action-head">操作</th>
        </tr>
      </thead>
      <tbody>
        <template v-for="(row, index) in properties" :key="index">
          <tr data-testid="property-row">
            <td>
              <el-input class="cell-input" data-testid="property-name" :class="{ 'is-invalid': Boolean(fieldError(index, 'name')) }" :model-value="row.name" :aria-label="`第 ${index + 1} 行属性名称`" placeholder="温度" autocomplete="off" :disabled="readonly" @update:model-value="onField(index, 'name', $event)" />
              <p v-if="fieldError(index, 'name')" class="cell-error" role="alert">
                {{ fieldError(index, "name") }}
              </p>
            </td>
            <td>
              <el-input class="cell-input mono" data-testid="property-key" :class="{ 'is-invalid': Boolean(fieldError(index, 'key')) }" :model-value="row.key" :aria-label="`第 ${index + 1} 行属性标识`" placeholder="自动生成" autocomplete="off" :disabled="readonly" @update:model-value="onField(index, 'key', $event)" />
              <p v-if="fieldError(index, 'key')" class="cell-error" role="alert">
                {{ fieldError(index, "key") }}
              </p>
            </td>
            <td>
              <el-select
                class="cell-select"
                data-testid="property-type"
                :model-value="row.type"
                :aria-label="`第 ${index + 1} 行属性类型`"
                :disabled="readonly"
                @update:model-value="onSelectField(index, 'type', $event)"
              >
                <el-option
                  v-for="option in PROPERTY_TYPE_OPTIONS"
                  :key="option.value"
                  :label="option.label"
                  :value="option.value"
                />
              </el-select>
              <p v-if="fieldError(index, 'type')" class="cell-error" role="alert">
                {{ fieldError(index, "type") }}
              </p>
            </td>
            <td>
              <el-select
                class="cell-select"
                data-testid="property-access"
                :model-value="row.access"
                :aria-label="`第 ${index + 1} 行属性访问`"
                :disabled="readonly"
                @update:model-value="onSelectField(index, 'access', $event)"
              >
                <el-option
                  v-for="option in ACCESS_OPTIONS"
                  :key="option.value"
                  :label="option.label"
                  :value="option.value"
                />
              </el-select>
              <p
                v-if="fieldError(index, 'access')"
                class="cell-error"
                role="alert"
              >
                {{ fieldError(index, "access") }}
              </p>
            </td>
            <td>
              <el-input class="cell-input unit-input" data-testid="property-unit" :model-value="row.unit" :aria-label="`第 ${index + 1} 行属性单位`" placeholder="°C" autocomplete="off" :disabled="readonly" @update:model-value="onField(index, 'unit', $event)" />
            </td>
            <td class="constraint-cell">
              <div
                v-if="row.type === 'number' || row.type === 'integer'"
                class="constraint-grid"
              >
                <label class="constraint-field">
                  <span>最小</span>
                  <el-input class="cell-input mono" data-testid="property-min" :model-value="row.min" :disabled="readonly" @update:model-value="onField(index, 'min', $event)" />
                </label>
                <label class="constraint-field">
                  <span>最大</span>
                  <el-input class="cell-input mono" data-testid="property-max" :model-value="row.max" :disabled="readonly" @update:model-value="onField(index, 'max', $event)" />
                </label>
                <label class="constraint-field">
                  <span>小数位</span>
                  <el-input class="cell-input mono" data-testid="property-precision" :model-value="row.precision" :disabled="readonly" @update:model-value="onField(index, 'precision', $event)" />
                </label>
              </div>
              <div v-else-if="row.type === 'string'" class="constraint-grid single">
                <label class="constraint-field">
                  <span>最大长度</span>
                  <el-input class="cell-input mono" data-testid="property-max-length" :model-value="row.max_length" :disabled="readonly" @update:model-value="onField(index, 'max_length', $event)" />
                </label>
              </div>
              <el-input v-else-if="row.type === 'enum'" class="cell-input" data-testid="property-values" :class="{ 'is-invalid': Boolean(fieldError(index, 'values')) }" :model-value="row.values" :aria-label="`第 ${index + 1} 行枚举值`" placeholder="用英文逗号分隔，如 on, off" autocomplete="off" :disabled="readonly" @update:model-value="onField(index, 'values', $event)" />
              <template v-else-if="row.type === 'object'">
                <button
                  v-if="!readonly"
                  type="button"
                  class="child-count"
                  data-testid="property-children-open"
                  @click="openChildren(index)"
                >
                  {{ row.children.length }} 个子属性 · 编辑
                </button>
                <span v-else class="muted">
                  {{ row.children.length }} 个子属性
                </span>
              </template>
              <span v-else class="muted">—</span>

              <p
                v-for="issue in constraintIssues(index)"
                :key="issue.field"
                class="cell-error"
                role="alert"
              >
                {{ issue.message }}
              </p>
            </td>
            <td v-if="!readonly" class="action-cell">
              <button
                type="button"
                class="row-remove"
                @click="$emit('remove', index)"
              >
                删除
              </button>
            </td>
          </tr>
          <tr v-if="otherError(index)" class="other-error-row">
            <td :colspan="readonly ? 6 : 7">
              <p class="cell-error" role="alert">{{ otherError(index) }}</p>
            </td>
          </tr>
        </template>
      </tbody>
    </table>

    <ParamFieldsDialog
      v-model:open="childrenOpen"
      :title="childrenTitle"
      :rows="childrenRows"
      @save="onSaveChildren"
    />
  </div>
</template>

<script setup lang="ts">
import { ref } from "vue";
import ParamFieldsDialog from "./ParamFieldsDialog.vue";
import {
  ACCESS_OPTIONS,
  PROPERTY_TYPE_OPTIONS,
  type PropertyRow,
} from "./modelTypes";
import type { ModelIssue } from "./useThingModel";

const props = defineProps<{
  properties: PropertyRow[];
  issues: ModelIssue[];
  readonly?: boolean;
}>();

const emit = defineEmits<{
  (event: "remove", index: number): void;
  (event: "update", index: number, patch: Partial<PropertyRow>): void;
}>();

const constraintFields = new Set([
  "min",
  "max",
  "precision",
  "max_length",
  "values",
  "children",
]);

const childrenOpen = ref(false);
const childrenIndex = ref(0);
const childrenRows = ref<PropertyRow[]>([]);
const childrenTitle = ref("编辑子属性");

function openChildren(index: number): void {
  const row = props.properties[index];
  childrenIndex.value = index;
  childrenRows.value = row?.children.slice() ?? [];
  childrenTitle.value = `编辑子属性 · ${row?.name || "未命名"}`;
  childrenOpen.value = true;
}

function onSaveChildren(rows: PropertyRow[]): void {
  emit("update", childrenIndex.value, { children: rows });
}

function constraintIssues(index: number): ModelIssue[] {
  return props.issues.filter(
    (issue) =>
      issue.collection === "properties" &&
      issue.index === index &&
      constraintFields.has(issue.field),
  );
}

function fieldError(index: number, field: string): string {
  return issueMessages(index, field)[0] ?? "";
}

function issueMessages(index: number, field: string): string[] {
  return props.issues
    .filter(
      (issue) =>
        issue.collection === "properties" &&
        issue.index === index &&
        issue.field === field,
    )
    .map((issue) => issue.message);
}

function otherError(index: number): string {
  const known = new Set<string>([
    "key",
    "name",
    "type",
    "access",
    "unit",
    "min",
    "max",
    "precision",
    "max_length",
    "values",
    "children",
  ]);
  return (
    props.issues.find(
      (issue) =>
        issue.collection === "properties" &&
        issue.index === index &&
        !known.has(issue.field),
    )?.message ?? ""
  );
}

function onField(
  index: number,
  field: keyof PropertyRow,
  value: string | number | Event,
): void {
  const text =
    typeof value === "object"
      ? (value.target as HTMLInputElement).value
      : String(value);
  emit("update", index, { [field]: text } as Partial<PropertyRow>);
}

function onSelectField(
  index: number,
  field: keyof PropertyRow,
  value: unknown,
): void {
  emit("update", index, { [field]: String(value) } as Partial<PropertyRow>);
}
</script>

<style scoped>
.model-table-wrap {
  overflow-x: auto;
}

.model-table {
  width: 100%;
  min-width: 0;
  table-layout: fixed;
  border-collapse: collapse;
}

.model-table th {
  padding: 9px 12px;
  border-bottom: 1px solid var(--line);
  background: var(--surface-head);
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
  text-align: left;
  white-space: nowrap;
}

.model-table td {
  height: auto;
  padding: 9px 10px;
  border-bottom: 1px solid var(--line);
  vertical-align: top;
  font-size: 12px;
}

.model-table tbody tr:last-child td {
  border-bottom: 0;
}

.action-head {
  text-align: right;
}

.cell-input,
.cell-select {
  width: 100%;
  min-width: 0;
  font-size: 12px;
}

.cell-input :deep(.el-input__wrapper),
.cell-select :deep(.el-select__wrapper) {
  min-height: 30px;
  border-radius: 7px;
  font-size: 12px;
}

.cell-input.is-invalid :deep(.el-input__wrapper),
.cell-select.is-invalid :deep(.el-select__wrapper) {
  box-shadow: 0 0 0 1px color-mix(in srgb, var(--red) 55%, var(--line)) inset;
}

.unit-input {
  min-width: 0;
}

.constraint-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 6px 8px;
}

.constraint-grid.single {
  grid-template-columns: minmax(0, 1fr);
}

.constraint-field {
  display: grid;
  gap: 2px;
  min-width: 0;
}

.constraint-field .cell-input {
  min-width: 0;
}

.constraint-field span {
  color: var(--muted);
  font-size: 12px;
}

.child-count {
  padding: 5px 9px;
  border: 1px solid var(--line);
  border-radius: 7px;
  background: var(--card);
  color: var(--ink);
  font-size: 12px;
  white-space: nowrap;
}

.child-count:hover {
  border-color: color-mix(in srgb, var(--blue) 30%, var(--line));
  color: var(--blue);
}

.cell-error {
  margin: 3px 0 0;
  color: var(--red);
  font-size: 12px;
  line-height: 1.45;
}

.other-error-row td {
  padding-top: 0;
  border-bottom: 0;
}

.action-cell {
  text-align: right;
}

.row-remove {
  padding: 4px 2px;
  border: 0;
  background: none;
  color: var(--red);
  font-size: 12px;
  white-space: nowrap;
}

.muted {
  color: var(--muted);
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
