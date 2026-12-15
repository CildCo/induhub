<template>
  <div class="param-editor">
    <div v-if="rows.length === 0" class="empty-params">
      <p>还没有参数。不需要额外参数时可以留空。</p>
      <button
        type="button"
        class="add-param"
        data-testid="param-add"
        @click="add"
      >
        添加参数
      </button>
    </div>

    <template v-else>
      <div class="param-table-wrap">
        <table class="param-table">
          <colgroup>
            <col style="width: 22%" />
            <col style="width: 20%" />
            <col style="width: 14%" />
            <col v-if="showRequired" style="width: 8%" />
            <col style="width: 14%" />
            <col style="width: 14%" />
            <col style="width: 8%" />
          </colgroup>
          <thead>
            <tr>
              <th scope="col">名称</th>
              <th scope="col">标识</th>
              <th scope="col">类型</th>
              <th v-if="showRequired" scope="col" class="center">必填</th>
              <th scope="col">单位</th>
              <th scope="col">约束</th>
              <th scope="col" class="action-head">操作</th>
            </tr>
          </thead>
          <tbody>
            <template v-for="(row, index) in rows" :key="index">
              <tr data-testid="param-row">
                <td>
                  <el-input
                    v-model="row.name"
                    class="cell-input"
                    data-testid="param-name"
                    placeholder="例如 温度"
                    autocomplete="off"
                    @input="onName(row, index)"
                  />
                </td>
                <td>
                  <el-input
                    v-model="row.key"
                    class="cell-input mono"
                    data-testid="param-key"
                    placeholder="自动生成"
                    autocomplete="off"
                    @input="row.autoKey = undefined"
                  />
                </td>
                <td>
                  <el-select
                    v-model="row.type"
                    class="cell-select"
                    data-testid="param-type"
                  >
                    <el-option
                      v-for="option in PROPERTY_TYPE_OPTIONS"
                      :key="option.value"
                      :label="option.label"
                      :value="option.value"
                    />
                  </el-select>
                </td>
                <td v-if="showRequired" class="center">
                  <el-checkbox
                    v-model="row.required"
                    data-testid="param-required"
                  />
                </td>
                <td>
                  <el-input
                    v-model="row.unit"
                    class="cell-input unit-input"
                    data-testid="param-unit"
                    placeholder="°C"
                    autocomplete="off"
                  />
                </td>
                <td>
                  <el-popover
                    v-if="row.type === 'number' || row.type === 'integer'"
                    placement="bottom-end"
                    :width="240"
                    trigger="click"
                    popper-class="param-range-popper"
                  >
                    <template #reference>
                      <button
                        type="button"
                        class="range-button"
                        data-testid="param-range-open"
                      >
                        {{ constraintSummary(row) }}
                      </button>
                    </template>
                    <div class="range-panel" data-testid="param-range-panel">
                      <label class="range-field">
                        <span>最小值</span>
                        <el-input v-model="row.min" class="mono" data-testid="param-min" />
                      </label>
                      <label class="range-field">
                        <span>最大值</span>
                        <el-input v-model="row.max" class="mono" data-testid="param-max" />
                      </label>
                      <label class="range-field">
                        <span>小数位</span>
                        <el-input v-model="row.precision" class="mono" data-testid="param-precision" />
                      </label>
                    </div>
                  </el-popover>
                  <el-popover
                    v-else-if="row.type === 'string'"
                    placement="bottom-end"
                    :width="240"
                    trigger="click"
                    popper-class="param-range-popper"
                  >
                    <template #reference>
                      <button
                        type="button"
                        class="range-button"
                        data-testid="param-range-open"
                      >
                        {{ constraintSummary(row) }}
                      </button>
                    </template>
                    <div class="range-panel" data-testid="param-range-panel">
                      <label class="range-field">
                        <span>最大长度</span>
                        <el-input v-model="row.max_length" class="mono" data-testid="param-max-length" />
                      </label>
                    </div>
                  </el-popover>
                  <el-popover
                    v-else-if="row.type === 'enum'"
                    placement="bottom-end"
                    :width="240"
                    trigger="click"
                    popper-class="param-range-popper"
                  >
                    <template #reference>
                      <button
                        type="button"
                        class="range-button"
                        data-testid="param-range-open"
                      >
                        {{ constraintSummary(row) }}
                      </button>
                    </template>
                    <div class="range-panel" data-testid="param-range-panel">
                      <label class="range-field">
                        <span>选项值</span>
                        <el-input
                          v-model="row.values"
                          placeholder="用英文逗号分隔"
                          data-testid="param-values"
                        />
                      </label>
                    </div>
                  </el-popover>
                  <button
                    v-else-if="row.type === 'object'"
                    type="button"
                    class="range-button"
                    @click="toggleChildren(index)"
                  >
                    {{ row.children.length }} 个子属性 ·
                    {{ expanded[index] ? "收起" : "编辑" }}
                  </button>
                  <span v-else class="muted">—</span>
                </td>
                <td class="action-cell">
                  <button type="button" class="remove" @click="remove(index)">
                    删除
                  </button>
                </td>
              </tr>
              <tr
                v-if="row.type === 'object' && expanded[index]"
                class="child-row"
              >
                <td :colspan="showRequired ? 7 : 6">
                  <ParamFieldsEditor
                    :rows="row.children"
                    :show-required="showRequired"
                  />
                </td>
              </tr>
            </template>
          </tbody>
        </table>
      </div>
      <button
        type="button"
        class="add-param"
        data-testid="param-add"
        @click="add"
      >
        添加参数
      </button>
    </template>
  </div>
</template>

<script setup lang="ts">
import { reactive } from "vue";
import {
  PROPERTY_TYPE_OPTIONS,
  splitValues,
  suggestKey,
  type PropertyRow,
} from "./modelTypes";

defineOptions({ name: "ParamFieldsEditor" });

const props = defineProps<{
  rows: PropertyRow[];
  showRequired?: boolean;
}>();

const expanded = reactive<Record<number, boolean>>({});

function usedKeys(skipIndex: number): Set<string> {
  return new Set(
    props.rows
      .filter((_, index) => index !== skipIndex)
      .map((row) => row.key)
      .filter(Boolean),
  );
}

function onName(row: PropertyRow, index: number): void {
  if (row.key.trim() && row.key !== row.autoKey) return;
  row.key = suggestKey(row.name, "p", usedKeys(index));
  row.autoKey = row.key;
}

function constraintSummary(row: PropertyRow): string {
  if (row.type === "number" || row.type === "integer") {
    if (!row.min && !row.max && !row.precision) return "范围";
    const low = row.min || "…";
    const high = row.max || "…";
    return `${low} ~ ${high}`;
  }
  if (row.type === "string") {
    return row.max_length ? `≤ ${row.max_length}` : "长度";
  }
  if (row.type === "enum") {
    const count = splitValues(row.values).length;
    return count > 0 ? `${count} 个选项` : "选项值";
  }
  return "—";
}

function add(): void {
  props.rows.push({
    key: "",
    name: "",
    type: "number",
    access: props.showRequired ? "w" : "r",
    unit: "",
    min: "",
    max: "",
    precision: "",
    max_length: "",
    values: "",
    children: [],
    required: false,
  });
}

function remove(index: number): void {
  props.rows.splice(index, 1);
}

function toggleChildren(index: number): void {
  expanded[index] = !expanded[index];
}
</script>

<style scoped>
.param-table-wrap {
  overflow-x: auto;
}

.param-table {
  width: 100%;
  min-width: 0;
  table-layout: fixed;
  border-collapse: collapse;
}

.param-table th {
  padding: 8px 8px;
  border-bottom: 1px solid var(--line);
  background: var(--surface-head);
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
  text-align: left;
  white-space: nowrap;
}

.param-table td {
  padding: 8px 8px;
  border-bottom: 1px solid var(--line);
  vertical-align: middle;
  font-size: 12px;
}

.param-table tbody tr:last-child td {
  border-bottom: 0;
}

.param-table th.center,
.param-table td.center {
  text-align: center;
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

.unit-input {
  min-width: 0;
}

.range-button {
  max-width: 100%;
  padding: 4px 8px;
  overflow: hidden;
  border: 1px solid var(--line);
  border-radius: 7px;
  background: var(--card);
  color: var(--ink);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.range-button:hover {
  border-color: color-mix(in srgb, var(--blue) 30%, var(--line));
  color: var(--blue);
}

.range-panel {
  display: grid;
  gap: 10px;
}

.range-field {
  display: grid;
  gap: 3px;
  color: var(--muted);
  font-size: 12px;
}

.add-param {
  margin-top: 10px;
  padding: 5px 10px;
  border: 1px solid var(--line);
  border-radius: 7px;
  background: var(--card);
  color: var(--ink);
  font-size: 12px;
}

.add-param:hover {
  border-color: color-mix(in srgb, var(--blue) 30%, var(--line));
  color: var(--blue);
}

.empty-params {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 16px;
  border: 1px dashed var(--line);
  border-radius: 10px;
  background: color-mix(in srgb, var(--blue) 2%, var(--card));
}

.empty-params p {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
}

.empty-params .add-param {
  margin-top: 0;
}

.child-row td {
  padding: 8px 10px 12px;
  background: color-mix(in srgb, var(--blue) 2%, var(--card));
}

.action-head {
  text-align: right;
}

.action-cell {
  text-align: right;
}

.remove {
  border: 0;
  background: none;
  color: var(--red);
  font-size: 12px;
  padding: 4px 2px;
}

.muted {
  color: var(--muted);
}
</style>
