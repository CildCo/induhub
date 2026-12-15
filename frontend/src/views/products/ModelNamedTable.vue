<template>
  <div v-if="items.length > 0" class="model-table-wrap">
    <table class="data-table model-table">
      <caption class="sr-only">
        {{ kind === "events" ? "物模型事件" : "物模型服务" }}
      </caption>
      <colgroup v-if="kind === 'events'">
        <col style="width: 26%" />
        <col style="width: 24%" />
        <col style="width: 14%" />
        <col style="width: 24%" />
        <col v-if="!readonly" style="width: 12%" />
      </colgroup>
      <colgroup v-else>
        <col style="width: 24%" />
        <col style="width: 22%" />
        <col style="width: 22%" />
        <col style="width: 20%" />
        <col v-if="!readonly" style="width: 12%" />
      </colgroup>
      <thead>
        <tr>
          <th scope="col">名称</th>
          <th scope="col">标识</th>
          <template v-if="kind === 'events'">
            <th scope="col">级别</th>
            <th scope="col">参数</th>
          </template>
          <template v-else>
            <th scope="col">输入参数</th>
            <th scope="col">输出参数</th>
          </template>
          <th v-if="!readonly" scope="col" class="action-head">操作</th>
        </tr>
      </thead>
      <tbody>
        <template v-for="(row, index) in items" :key="index">
          <tr :data-testid="`${kind.slice(0, -1)}-row`">
            <td>
              <el-input class="cell-input" :data-testid="`${kind.slice(0, -1)}-name`" :class="{ 'is-invalid': Boolean(fieldError(index, 'name')) }" :model-value="row.name" :aria-label="`第 ${index + 1} 行${kind === 'events' ? '事件' : '服务'}名称`" :placeholder="kind === 'events' ? '过热' : '设置模式'" autocomplete="off" :disabled="readonly" @update:model-value="onField(index, 'name', $event)" />
              <p v-if="fieldError(index, 'name')" class="cell-error" role="alert">
                {{ fieldError(index, "name") }}
              </p>
            </td>
            <td>
              <el-input class="cell-input mono" :data-testid="`${kind.slice(0, -1)}-key`" :class="{ 'is-invalid': Boolean(fieldError(index, 'key')) }" :model-value="row.key" :aria-label="`第 ${index + 1} 行${kind === 'events' ? '事件' : '服务'}标识`" :placeholder="kind === 'events' ? 'overheat' : 'set_mode'" autocomplete="off" :disabled="readonly" @update:model-value="onField(index, 'key', $event)" />
              <p v-if="fieldError(index, 'key')" class="cell-error" role="alert">
                {{ fieldError(index, "key") }}
              </p>
            </td>

            <template v-if="kind === 'events'">
              <td>
                <el-select
                  class="cell-select"
                  data-testid="event-level"
                  :model-value="row.level ?? 'info'"
                  :aria-label="`第 ${index + 1} 行事件级别`"
                  :disabled="readonly"
                  @update:model-value="onSelectField(index, 'level', $event)"
                >
                  <el-option
                    v-for="option in EVENT_LEVEL_OPTIONS"
                    :key="option.value"
                    :label="option.label"
                    :value="option.value"
                  />
                </el-select>
                <p
                  v-if="fieldError(index, 'level')"
                  class="cell-error"
                  role="alert"
                >
                  {{ fieldError(index, "level") }}
                </p>
              </td>
              <td>
                <button
                  v-if="!readonly"
                  type="button"
                  class="param-summary"
                  data-testid="event-params"
                  @click="openDialog(index, 'params')"
                >
                  {{ paramSummary(row.params) }} · 编辑
                </button>
                <span v-else class="param-readonly">
                  {{ paramSummary(row.params) }}
                </span>
                <p
                  v-if="fieldError(index, 'params')"
                  class="cell-error"
                  role="alert"
                >
                  {{ fieldError(index, "params") }}
                </p>
              </td>
            </template>

            <template v-else>
              <td>
                <button
                  v-if="!readonly"
                  type="button"
                  class="param-summary"
                  data-testid="service-input"
                  @click="openDialog(index, 'input')"
                >
                  {{ paramSummary(row.input) }} · 编辑
                </button>
                <span v-else class="param-readonly">
                  {{ paramSummary(row.input) }}
                </span>
                <p
                  v-if="fieldError(index, 'input')"
                  class="cell-error"
                  role="alert"
                >
                  {{ fieldError(index, "input") }}
                </p>
              </td>
              <td>
                <button
                  v-if="!readonly"
                  type="button"
                  class="param-summary"
                  data-testid="service-output"
                  @click="openDialog(index, 'output')"
                >
                  {{ paramSummary(row.output) }} · 编辑
                </button>
                <span v-else class="param-readonly">
                  {{ paramSummary(row.output) }}
                </span>
                <p
                  v-if="fieldError(index, 'output')"
                  class="cell-error"
                  role="alert"
                >
                  {{ fieldError(index, "output") }}
                </p>
              </td>
            </template>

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
            <td :colspan="readonly ? 4 : 5">
              <p class="cell-error" role="alert">{{ otherError(index) }}</p>
            </td>
          </tr>
        </template>
      </tbody>
    </table>

    <ParamFieldsDialog
      v-model:open="dialogOpen"
      :title="dialogTitle"
      :rows="dialogRows"
      :show-required="dialogField === 'input'"
      @save="onSaveParams"
    />
  </div>
</template>

<script setup lang="ts">
import { ref } from "vue";
import ParamFieldsDialog from "./ParamFieldsDialog.vue";
import {
  EVENT_LEVEL_OPTIONS,
  type NamedRow,
  type PropertyRow,
} from "./modelTypes";
import type { ModelIssue } from "./useThingModel";

const props = defineProps<{
  items: NamedRow[];
  kind: "events" | "services";
  issues: ModelIssue[];
  readonly?: boolean;
}>();

const emit = defineEmits<{
  (event: "remove", index: number): void;
  (event: "update", index: number, patch: Partial<NamedRow>): void;
}>();

const OWN_FIELDS: Record<"events" | "services", Set<string>> = {
  events: new Set(["key", "name", "level", "params"]),
  services: new Set(["key", "name", "input", "output"]),
};

type ParamField = "params" | "input" | "output";

const dialogOpen = ref(false);
const dialogIndex = ref(0);
const dialogField = ref<ParamField>("params");
const dialogRows = ref<PropertyRow[]>([]);

const dialogTitle = ref("编辑参数");

function fieldError(index: number, field: string): string {
  return (
    props.issues.find(
      (issue) =>
        issue.collection === props.kind &&
        issue.index === index &&
        issue.field === field,
    )?.message ?? ""
  );
}

function otherError(index: number): string {
  const known = OWN_FIELDS[props.kind];
  return (
    props.issues.find(
      (issue) =>
        issue.collection === props.kind &&
        issue.index === index &&
        !known.has(issue.field),
    )?.message ?? ""
  );
}

function paramSummary(rows: PropertyRow[] | undefined): string {
  const count = rows?.length ?? 0;
  return count === 0 ? "无参数" : `${count} 个参数`;
}

function openDialog(index: number, field: ParamField): void {
  dialogIndex.value = index;
  dialogField.value = field;
  const row = props.items[index];
  dialogRows.value = (row?.[field] ?? []).slice();
  const label = props.kind === "events" ? "事件参数" : field === "input" ? "输入参数" : "输出参数";
  dialogTitle.value = `编辑${label} · ${row?.name || "未命名"}`;
  dialogOpen.value = true;
}

function onSaveParams(rows: PropertyRow[]): void {
  emit("update", dialogIndex.value, {
    [dialogField.value]: rows,
  } as Partial<NamedRow>);
}

function onField(
  index: number,
  field: keyof NamedRow,
  value: string | number | Event,
): void {
  const text =
    typeof value === "object"
      ? (value.target as HTMLInputElement).value
      : String(value);
  emit("update", index, { [field]: text } as Partial<NamedRow>);
}

function onSelectField(
  index: number,
  field: keyof NamedRow,
  value: unknown,
): void {
  emit("update", index, { [field]: String(value) } as Partial<NamedRow>);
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

.cell-input.is-invalid :deep(.el-input__wrapper) {
  box-shadow: 0 0 0 1px color-mix(in srgb, var(--red) 55%, var(--line)) inset;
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

.param-summary {
  padding: 5px 9px;
  border: 1px solid var(--line);
  border-radius: 7px;
  background: var(--card);
  color: var(--ink);
  font-size: 12px;
  white-space: nowrap;
}

.param-summary:hover {
  border-color: color-mix(in srgb, var(--blue) 30%, var(--line));
  color: var(--blue);
}

.param-readonly {
  color: var(--muted);
  font-size: 12px;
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
