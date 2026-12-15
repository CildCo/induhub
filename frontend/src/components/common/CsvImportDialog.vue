<template>
  <el-dialog
    v-model="visible"
    :title="title"
    width="720px"
    :close-on-click-modal="false"
    destroy-on-close
    :data-testid="`${testId}-dialog`"
  >
    <div class="csv-import">
      <section class="import-source">
        <div class="source-head">
          <div>
            <p class="field-label">CSV 文件</p>
            <p class="source-hint">
              首行必须是表头；下方把每个字段映射到 CSV 中的列。
            </p>
          </div>
          <label class="file-picker">
            <input
              ref="fileInputEl"
              type="file"
              accept=".csv,text/csv,text/plain"
              class="file-input"
              :data-testid="`${testId}-file`"
              :disabled="submitting"
              @change="onFileChange"
            />
            <span class="file-picker-button">
              {{ fileName ? "重新选择" : "选择 CSV 文件" }}
            </span>
          </label>
        </div>

        <p v-if="fileName" class="file-name mono" :title="fileName">
          {{ fileName }} · {{ rowCount }} 行数据
        </p>
        <p v-if="fileError" class="form-error" role="alert">{{ fileError }}</p>

        <div v-if="headers.length > 0" class="mapping-grid">
          <div
            v-for="field in fields"
            :key="field.key"
            class="mapping-field"
          >
            <label class="field-label" :for="`${testId}-map-${field.key}`">
              {{ field.label }}
              <span v-if="field.required" class="required-mark">*</span>
            </label>
            <el-select
              :id="`${testId}-map-${field.key}`"
              :model-value="mapping[field.key] ?? ''"
              class="mapping-select"
              placeholder="未映射"
              :data-testid="`${testId}-map-${field.key}`"
              @update:model-value="(value: unknown) => onMapChange(field.key, value)"
            >
              <el-option label="未映射" value="" />
              <el-option
                v-for="header in headers"
                :key="header"
                :label="header"
                :value="header"
              />
            </el-select>
          </div>
        </div>

        <el-checkbox
          v-if="skipExisting"
          v-model="skipExistingChecked"
          class="skip-checkbox"
          :data-testid="`${testId}-skip-existing`"
          @change="clearResult"
        >
          跳过已存在
        </el-checkbox>
      </section>

      <section
        v-if="previewRows.length > 0"
        class="preview-block"
        :data-testid="`${testId}-preview`"
      >
        <p class="section-title">前 {{ previewRows.length }} 行预览</p>
        <div class="table-scroll">
          <table class="preview-table">
            <thead>
              <tr>
                <th
                  v-for="(header, index) in headers"
                  :key="`${header}-${index}`"
                  scope="col"
                >
                  {{ header }}
                </th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="(row, rowIndex) in previewRows"
                :key="rowIndex"
                :data-testid="`${testId}-preview-row`"
              >
                <td
                  v-for="(_, cellIndex) in headers"
                  :key="cellIndex"
                  class="mono"
                >
                  {{ row[cellIndex] ?? "" }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <p v-if="formError" class="form-error" role="alert">{{ formError }}</p>
      <p v-if="apiError" class="form-error" role="alert">{{ apiError }}</p>

      <section
        v-if="result"
        class="result-block"
        :data-testid="`${testId}-results`"
      >
        <p class="section-title" :data-testid="`${testId}-summary`">
          已创建 {{ result.created }} · 已跳过 {{ result.skipped }} · 失败
          {{ result.failed }}
        </p>
        <div class="table-scroll">
          <table class="result-table">
            <thead>
              <tr>
                <th scope="col">行</th>
                <th scope="col">编码</th>
                <th scope="col">状态</th>
                <th scope="col">说明</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="item in result.items"
                :key="item.row"
                :data-testid="`${testId}-result-row`"
              >
                <td class="mono">{{ item.row }}</td>
                <td class="mono">{{ item.code || "—" }}</td>
                <td>
                  <StatusPill
                    :label="statusLabel(item.status)"
                    :tone="statusTone(item.status)"
                  />
                </td>
                <td class="result-error">{{ item.error || "—" }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </div>

    <template #footer>
      <el-button :disabled="submitting" @click="visible = false">
        关闭
      </el-button>
      <el-button
        type="primary"
        :loading="submitting"
        :disabled="!canSubmit"
        :data-testid="`${testId}-submit`"
        @click="submit"
      >
        {{ importLabel }}
      </el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import StatusPill from "../bento/StatusPill.vue";
import { errorMessage } from "../../api/errors";
import type { ImportBatch, ImportStatus } from "../../api/d2";
import type { CsvImportField, CsvImportPayload } from "./csvImport";

/**
 * Reusable CSV import dialog.
 *
 * The component owns file reading, header detection, mapping and the preview;
 * the caller owns the endpoint and the meaning of each logical field. The raw
 * CSV is sent unchanged so the server stays the single source of truth for
 * row validation and idempotency. Results are always shown per row; a batch is
 * never collapsed into a single "failed" banner.
 */

const props = withDefaults(
  defineProps<{
    modelValue: boolean;
    title: string;
    fields: CsvImportField[];
    importBatch: (payload: CsvImportPayload) => Promise<ImportBatch>;
    /** Prefix for every data-testid in the dialog. */
    testId: string;
    skipExisting?: boolean;
    importLabel?: string;
  }>(),
  {
    skipExisting: false,
    importLabel: "开始导入",
  },
);

const emit = defineEmits<{
  (event: "update:modelValue", value: boolean): void;
  (event: "imported", result: ImportBatch): void;
}>();

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit("update:modelValue", value),
});

const fileInputEl = ref<HTMLInputElement | null>(null);
const fileName = ref("");
const csvText = ref("");
const headers = ref<string[]>([]);
const rows = ref<string[][]>([]);
const mapping = reactive<Record<string, string | null>>({});
const skipExistingChecked = ref(false);
const submitting = ref(false);
const fileError = ref("");
const formError = ref("");
const apiError = ref("");
const result = ref<ImportBatch | null>(null);

const rowCount = computed(() => rows.value.length);
const previewRows = computed(() => rows.value.slice(0, 3));
const missingRequired = computed(() =>
  props.fields.filter((field) => field.required && !mapping[field.key]),
);
const canSubmit = computed(
  () =>
    !submitting.value &&
    csvText.value.trim() !== "" &&
    headers.value.length > 0 &&
    missingRequired.value.length === 0,
);

const STATUS_LABELS: Record<ImportStatus, string> = {
  created: "已创建",
  skipped: "已跳过",
  failed: "失败",
};

function statusLabel(status: ImportStatus): string {
  return STATUS_LABELS[status] ?? status;
}

function statusTone(status: ImportStatus): "online" | "neutral" | "error" {
  if (status === "created") return "online";
  if (status === "skipped") return "neutral";
  return "error";
}

function normalizeHeader(value: string): string {
  return value.toLowerCase().replace(/[\s_-]+/g, "");
}

/** CSV reader that understands quoted commas, escaped quotes and CRLF. */
function parseCsv(text: string): string[][] {
  const parsed: string[][] = [];
  let row: string[] = [];
  let field = "";
  let inQuotes = false;

  for (let index = 0; index < text.length; index += 1) {
    const char = text[index];
    if (inQuotes) {
      if (char === '"') {
        if (text[index + 1] === '"') {
          field += '"';
          index += 1;
        } else {
          inQuotes = false;
        }
      } else {
        field += char;
      }
      continue;
    }
    if (char === '"') {
      inQuotes = true;
    } else if (char === ",") {
      row.push(field);
      field = "";
    } else if (char === "\r") {
      if (text[index + 1] === "\n") index += 1;
      row.push(field);
      field = "";
      parsed.push(row);
      row = [];
    } else if (char === "\n") {
      row.push(field);
      field = "";
      parsed.push(row);
      row = [];
    } else {
      field += char;
    }
  }
  if (field !== "" || row.length > 0) {
    row.push(field);
    parsed.push(row);
  }
  return parsed.filter((line) => line.some((cell) => cell.trim() !== ""));
}

function autoMap(): void {
  const normalized = new Map<string, string>();
  for (const header of headers.value) {
    const key = normalizeHeader(header);
    if (key && !normalized.has(key)) normalized.set(key, header);
  }
  for (const field of props.fields) {
    const candidates = [
      field.key,
      field.label,
      ...(field.aliases ?? []),
    ]
      .map(normalizeHeader)
      .filter((candidate) => candidate !== "");
    let found: string | null = null;
    for (const candidate of candidates) {
      const exact = normalized.get(candidate);
      if (exact) {
        found = exact;
        break;
      }
    }
    // Only exact normalized headers are auto-mapped. A fuzzy match can bind
    // an optional field such as site_code to an unrelated `code` column.
    mapping[field.key] = found;
  }
}

function clearResult(): void {
  result.value = null;
  apiError.value = "";
  formError.value = "";
}

function onMapChange(key: string, value: unknown): void {
  mapping[key] = typeof value === "string" && value !== "" ? value : null;
  clearResult();
}

function loadCsv(text: string): void {
  csvText.value = text.replace(/^﻿/, "");
  const parsed = parseCsv(csvText.value);
  headers.value = (parsed[0] ?? []).map((header) => header.trim());
  rows.value = parsed.slice(1);
  if (headers.value.length === 0) {
    fileError.value = "CSV 缺少表头";
    return;
  }
  autoMap();
}

async function onFileChange(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  if (!file) return;
  fileError.value = "";
  clearResult();
  fileName.value = file.name;
  try {
    loadCsv(await file.text());
  } catch {
    csvText.value = "";
    headers.value = [];
    rows.value = [];
    fileError.value = "无法读取 CSV 文件";
  }
}

function reset(): void {
  fileName.value = "";
  csvText.value = "";
  headers.value = [];
  rows.value = [];
  skipExistingChecked.value = false;
  submitting.value = false;
  fileError.value = "";
  formError.value = "";
  apiError.value = "";
  result.value = null;
  for (const key of Object.keys(mapping)) delete mapping[key];
  if (fileInputEl.value) fileInputEl.value.value = "";
}

watch(
  () => props.modelValue,
  (open) => {
    if (open) reset();
  },
);

async function submit(): Promise<void> {
  formError.value = "";
  apiError.value = "";
  if (csvText.value.trim() === "") {
    formError.value = "请选择 CSV 文件";
    return;
  }
  if (missingRequired.value.length > 0) {
    formError.value = `请映射必填列：${missingRequired.value
      .map((field) => field.label)
      .join("、")}`;
    return;
  }

  const mapped: Record<string, string | null> = {};
  for (const field of props.fields) mapped[field.key] = mapping[field.key] ?? null;

  submitting.value = true;
  try {
    const batch = await props.importBatch({
      csv: csvText.value,
      mapping: mapped,
      skip_existing: props.skipExisting ? skipExistingChecked.value : false,
    });
    result.value = batch;
    emit("imported", batch);
  } catch (reason) {
    apiError.value = `导入失败：${errorMessage(reason)}`;
  } finally {
    submitting.value = false;
  }
}
</script>

<style scoped>
.csv-import {
  display: grid;
  gap: 16px;
}

.import-source {
  display: grid;
  gap: 12px;
}

.source-head {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.field-label {
  margin: 0;
  color: var(--ink);
  font-size: 12px;
  font-weight: 600;
}

.required-mark {
  margin-left: 2px;
  color: var(--red);
}

.source-hint {
  margin: 3px 0 0;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.5;
}

.file-picker {
  position: relative;
  display: inline-flex;
  flex: none;
}

.file-input {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  border: 0;
  clip: rect(0 0 0 0);
}

.file-picker-button {
  display: inline-flex;
  align-items: center;
  padding: 6px 12px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--card);
  color: var(--ink);
  cursor: pointer;
  font-size: 12px;
  font-weight: 600;
}

.file-picker-button:hover {
  border-color: color-mix(in srgb, var(--blue) 30%, var(--line));
  color: var(--blue);
}

.file-name {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
  overflow-wrap: anywhere;
}

.mapping-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 10px;
}

.mapping-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.mapping-select {
  width: 100%;
}

.skip-checkbox {
  justify-self: start;
}

.section-title {
  margin: 0 0 8px;
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.06em;
  text-transform: uppercase;
}

.preview-block,
.result-block {
  padding-top: 12px;
  border-top: 1px solid var(--line);
}

.table-scroll {
  overflow-x: auto;
}

.preview-table,
.result-table {
  width: 100%;
  border-collapse: collapse;
}

.preview-table {
  min-width: 420px;
}

.result-table {
  min-width: 460px;
}

.preview-table th,
.result-table th {
  padding: 7px 10px;
  border-bottom: 1px solid var(--line);
  background: #fafcfe;
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
  text-align: left;
  white-space: nowrap;
}

.preview-table td,
.result-table td {
  max-width: 220px;
  padding: 7px 10px;
  overflow: hidden;
  border-bottom: 1px solid var(--line);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.preview-table tbody tr:last-child td,
.result-table tbody tr:last-child td {
  border-bottom: 0;
}

.result-error {
  color: var(--muted);
  white-space: normal;
}

.form-error {
  margin: 0;
  color: var(--red);
  font-size: 12px;
  line-height: 1.5;
}

.mono {
  font-family: var(--font-mono);
}
</style>
