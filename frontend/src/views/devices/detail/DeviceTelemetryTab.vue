<template>
  <div data-testid="device-telemetry">
    <div class="tab-sections">
      <BentoCard variant="section"
        title="遥测趋势"
      >
        <template v-if="auth.can('device.point.write')" #actions>
          <AppButton
            v-if="auth.can('device.telemetry.write')"
            type="button"
            data-testid="telemetry-backfill-open"
            @click="backfillOpen = true"
            size="md"
          >
            补录读数
          </AppButton>
          <AppButton
            type="button"
            data-testid="point-import-open"
            @click="importOpen = true"
            size="md"
          >
            批量导入测点
          </AppButton>
          <AppButton
            type="button"
            data-testid="open-add-point"
            @click="openAddPoint"
            size="md"
          >
            添加测点
          </AppButton>
        </template>

        <div
          v-if="error && points.length === 0"
          class="inline-error"
          role="alert"
        >
          <span>{{ error }}</span>
          <AppButton type="button" @click="$emit('retry')" size="md">
            重试
          </AppButton>
        </div>

        <div v-else-if="points.length === 0" class="state-block">
          <p data-testid="telemetry-no-points">
            {{
              auth.can("device.point.write")
                ? "暂无测点，添加测点后才能查看遥测趋势。"
                : "暂无测点"
            }}
          </p>
          <AppButton
            v-if="auth.can('device.point.write')"
            type="button"
            @click="openAddPoint"
            variant="primary" size="md"
          >
            添加测点
          </AppButton>
        </div>

        <template v-else>
          <div class="telemetry-controls">
            <div class="control-field">
              <label class="control-label" for="telemetry-point">测点</label>
              <el-select
                id="telemetry-point"
                :model-value="selectedPoint"
                class="point-select"
                placeholder="选择测点"
                data-testid="telemetry-point-select"
                @update:model-value="onPointChange"
              >
                <el-option
                  v-for="point in points"
                  :key="point.code"
                  :label="`${point.code} · ${point.name}`"
                  :value="point.code"
                />
              </el-select>
            </div>

            <div
              class="range-group"
              role="group"
              aria-label="遥测时间范围"
            >
              <button
                v-for="option in TELEMETRY_RANGES"
                :key="option.key"
                type="button"
                class="range-button"
                :class="{ 'is-active': range === option.key }"
                :aria-pressed="range === option.key"
                :data-testid="`telemetry-range-${option.key}`"
                @click="$emit('select-range', option.key)"
              >
                {{ option.label }}
              </button>
            </div>
          </div>

          <p v-if="loading" class="state-line" role="status">
            正在加载遥测数据…
          </p>

          <div v-else-if="error" class="inline-error" role="alert">
            <span>{{ error }}</span>
            <AppButton type="button" @click="$emit('retry')" size="md">
              重试
            </AppButton>
          </div>

          <template v-else>
            <div data-testid="telemetry-chart">
              <TelemetryChart :points="series" :unit="selectedUnit" />
            </div>
            <p
              class="resolution-note"
              data-testid="telemetry-resolution"
            >
              {{ resolutionLabel }}
            </p>
            <p
              v-if="stats"
              class="chart-stats"
              data-testid="telemetry-stats"
            >
              共 {{ stats.count }} 个数据点 · 最小
              {{ formatNumber(stats.min) }}{{ unitSuffix }} · 最大
              {{ formatNumber(stats.max) }}{{ unitSuffix }}
            </p>
            <p
              v-if="truncated"
              class="truncation-note"
              data-testid="telemetry-truncated"
            >
              仅显示前 2000 个点，请缩小时间范围
            </p>
          </template>
        </template>
      </BentoCard>

      <BentoCard variant="section"
        title="最新读数"
        :loading="latestLoading"
        :error="latestError"
        :empty="!latestLoading && !latestError && latest.length === 0"
        empty-text="暂无读数"
        flush
        @retry="$emit('retry-latest')"
      >
        <div class="table-scroll">
          <table class="data-table reading-table" data-testid="telemetry-latest">
            <caption class="sr-only">最新读数</caption>
            <thead>
              <tr>
                <th scope="col">测点</th>
                <th scope="col">值</th>
                <th scope="col">质量</th>
                <th scope="col">设备时间</th>
                <th scope="col">接收时间</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="reading in sortedLatest" :key="reading.point_code">
                <td>
                  <span class="reading-name">
                    {{ reading.point_name || reading.point_code }}
                  </span>
                  <span class="reading-code mono">{{ reading.point_code }}</span>
                </td>
                <td class="reading-value">
                  {{ formatReadingValue(reading.value) }}
                  <span v-if="reading.unit" class="reading-unit">
                    {{ reading.unit }}
                  </span>
                </td>
                <td>
                  <StatusText
                    :label="qualityLabel(reading.quality)"
                    :tone="qualityTone(reading.quality) as any"
                  />
                </td>
                <td class="muted">{{ formatReadingTime(reading.device_ts) }}</td>
                <td class="muted">
                  {{ formatReadingTime(reading.received_ts) }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </BentoCard>
    </div>

    <el-dialog
      v-model="dialogOpen"
      title="添加测点"
      width="480px"
      :close-on-click-modal="false"
    >
      <div class="point-form">
        <div class="form-field">
          <label class="control-label" for="point-code">编码</label>
          <el-input
            id="point-code"
            v-model="form.code"
            placeholder="编码"
            data-testid="point-code"
          />
        </div>
        <div class="form-field">
          <label class="control-label" for="point-name">名称</label>
          <el-input
            id="point-name"
            v-model="form.name"
            placeholder="名称"
            data-testid="point-name"
          />
        </div>
        <div class="form-field">
          <label class="control-label" for="point-type">数据类型</label>
          <el-select
            id="point-type"
            v-model="form.data_type"
            class="type-select"
            data-testid="point-type"
          >
            <el-option label="数值（number）" value="number" />
            <el-option label="整数（integer）" value="integer" />
            <el-option label="文本（string）" value="string" />
            <el-option label="布尔（boolean）" value="boolean" />
          </el-select>
        </div>
        <div class="form-field">
          <label class="control-label" for="point-unit">单位</label>
          <el-input
            id="point-unit"
            v-model="form.unit"
            placeholder="单位（可选）"
            data-testid="point-unit"
          />
        </div>
        <p v-if="formError" class="form-error" role="alert">{{ formError }}</p>
      </div>

      <template #footer>
        <el-button @click="dialogOpen = false">取消</el-button>
        <el-button
          type="primary"
          :loading="saving"
          data-testid="save-point"
          @click="submitPoint"
        >
          保存
        </el-button>
      </template>
    </el-dialog>

    <AppDialog v-model="backfillOpen" title="补录历史读数" size="md">
      <p class="backfill-hint">
        每行 JSON：{"point_code":"T01","time":"2026-12-07T08:00:00Z","value":42,"quality":"GOOD"}。
        补录不会触发规则告警。
      </p>
      <el-input
        v-model="backfillText"
        type="textarea"
        :rows="8"
        placeholder='[{"point_code":"T01","time":"2026-12-07T08:00:00Z","value":42}]'
      />
      <p v-if="backfillError" class="inline-error" role="alert">{{ backfillError }}</p>
      <template #footer>
        <AppButton @click="backfillOpen = false">取消</AppButton>
        <AppButton variant="primary" :loading="backfillBusy" @click="submitBackfill">
          导入
        </AppButton>
      </template>
    </AppDialog>

    <CsvImportDialog
      v-model="importOpen"
      title="批量导入测点"
      test-id="point-import"
      :fields="POINT_IMPORT_FIELDS"
      :import-batch="importPoints"
      import-label="导入测点"
      @imported="onPointsImported"
    />
  </div>
</template>

<script setup lang="ts">
import { AppButton, AppDialog } from "../../../components/ui";
import { computed, reactive, ref, watch } from "vue";
import BentoCard from "../../../components/bento/BentoCard.vue";
import StatusText from "../../../components/common/StatusText.vue";
import TelemetryChart from "../../../components/common/TelemetryChart.vue";
import CsvImportDialog from "../../../components/common/CsvImportDialog.vue";
import type {
  CsvImportField,
  CsvImportPayload,
} from "../../../components/common/csvImport";
import { useAuthStore } from "../../../stores/auth";
import { devicesApi } from "../../../api/d2";
import { errorMessage } from "../../../api/errors";
import { ElMessage } from "element-plus";
import type {
  Device,
  ImportBatch,
  LatestReading,
  Point,
  PointCreateBody,
  ResolvedResolution,
  SeriesItem,
} from "../../../api/d2";
import {
  formatReadingTime,
  formatReadingValue,
  qualityLabel,
  qualityTone,
  TELEMETRY_RANGES,
  type TelemetryRange,
} from "../useDeviceDetail";

const props = withDefaults(
  defineProps<{
    device: Device;
    points: Point[];
    latest: LatestReading[];
    series: SeriesItem[];
    range: TelemetryRange;
    selectedPoint: string;
    resolution?: ResolvedResolution;
    loading?: boolean;
    error?: string;
    latestLoading?: boolean;
    latestError?: string;
    truncated?: boolean;
  }>(),
  {
    resolution: "raw",
    loading: false,
    error: "",
    latestLoading: false,
    latestError: "",
    truncated: false,
  },
);

const backfillOpen = ref(false);
const backfillText = ref("");
const backfillBusy = ref(false);
const backfillError = ref("");

const emit = defineEmits<{
  (event: "select-point", code: string): void;
  (event: "select-range", range: TelemetryRange): void;
  (event: "retry"): void;
  (event: "retry-latest"): void;
  (
    event: "add-point",
    body: PointCreateBody,
    done: (error: string) => void,
  ): void;
  (event: "points-imported", result: ImportBatch): void;
}>();

const POINT_IMPORT_FIELDS: CsvImportField[] = [
  {
    key: "code",
    label: "编码",
    required: true,
    aliases: ["code", "测点编码", "编号"],
  },
  {
    key: "name",
    label: "名称",
    required: true,
    aliases: ["name", "测点名称"],
  },
  {
    key: "data_type",
    label: "数据类型",
    aliases: ["type", "data_type", "数据类型", "类型"],
  },
  {
    key: "unit",
    label: "单位",
    aliases: ["unit", "单位"],
  },
];

const dialogOpen = ref(false);
const importOpen = ref(false);
const saving = ref(false);
const formError = ref("");
const auth = useAuthStore();
const form = reactive({
  code: "",
  name: "",
  data_type: "number",
  unit: "",
});

const sortedLatest = computed(() =>
  [...props.latest].sort((left, right) =>
    left.point_code.localeCompare(right.point_code),
  ),
);

// A param-only navigation can reuse this component; an add-point dialog left
// open for the previous device must not stay open against the new one.
watch(
  () => props.device.id,
  () => {
    dialogOpen.value = false;
    importOpen.value = false;
    saving.value = false;
    formError.value = "";
  },
);

const selectedUnit = computed(
  () =>
    props.points.find((point) => point.code === props.selectedPoint)?.unit ??
    "",
);

const resolutionLabel = computed(() =>
  props.resolution === "raw" ? "原始点" : `按 ${props.resolution} 聚合`,
);

const unitSuffix = computed(() =>
  selectedUnit.value ? ` ${selectedUnit.value}` : "",
);

const stats = computed(() => {
  const values: number[] = [];
  for (const item of props.series) {
    const raw = item.value;
    const value =
      typeof raw === "number"
        ? raw
        : typeof raw === "string" && raw.trim() !== ""
          ? Number(raw)
          : Number.NaN;
    if (Number.isFinite(value)) values.push(value);
  }
  if (values.length === 0) return null;
  return {
    count: values.length,
    min: Math.min(...values),
    max: Math.max(...values),
  };
});

function formatNumber(value: number): string {
  return value.toLocaleString("zh-CN", { maximumFractionDigits: 2 });
}

function onPointChange(value: unknown): void {
  if (typeof value === "string") emit("select-point", value);
}

function openAddPoint(): void {
  form.code = "";
  form.name = "";
  form.data_type = "number";
  form.unit = "";
  formError.value = "";
  dialogOpen.value = true;
}

async function importPoints(payload: CsvImportPayload): Promise<ImportBatch> {
  const mapping = payload.mapping;
  return devicesApi.importPoints(props.device.id, {
    csv: payload.csv,
    mapping: {
      code: mapping.code ?? "",
      name: mapping.name ?? "",
      data_type: mapping.data_type ?? null,
      unit: mapping.unit ?? null,
    },
  });
}

function onPointsImported(batch: ImportBatch): void {
  if (batch.created > 0) emit("points-imported", batch);
}

function submitPoint(): void {
  if (saving.value) return;
  formError.value = "";
  const code = form.code.trim();
  const name = form.name.trim();
  if (!code) {
    formError.value = "请输入测点编码";
    return;
  }
  if (!name) {
    formError.value = "请输入测点名称";
    return;
  }
  saving.value = true;
  emit(
    "add-point",
    {
      code,
      name,
      data_type: form.data_type,
      unit: form.unit.trim() === "" ? null : form.unit.trim(),
    },
    (error: string) => {
      saving.value = false;
      if (error) {
        formError.value = error;
        return;
      }
      dialogOpen.value = false;
    },
  );
}
async function submitBackfill(): Promise<void> {
  backfillBusy.value = true;
  backfillError.value = "";
  try {
    const parsed = JSON.parse(backfillText.value || "[]");
    if (!Array.isArray(parsed) || parsed.length === 0) {
      throw new Error("请输入非空 JSON 数组");
    }
    const result = await devicesApi.backfill(props.device.id, parsed);
    backfillOpen.value = false;
    backfillText.value = "";
    ElMessage.success(`已补录 ${result.accepted} 条读数`);
    emit("retry");
  } catch (err) {
    backfillError.value = err instanceof Error ? err.message : errorMessage(err);
  } finally {
    backfillBusy.value = false;
  }
}
</script>

<style scoped>
.tab-sections {
  display: grid;
  gap: var(--space-4);
}

.telemetry-controls {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 14px;
}

.control-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.control-label {
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
}

.point-select {
  width: 230px;
}

.range-group {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  padding: 3px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--surface-muted);
}

.range-button {
  padding: 5px 10px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
}

.range-button:hover {
  color: var(--ink);
}

.range-button.is-active {
  background: color-mix(in srgb, var(--blue) 10%, var(--card));
  color: var(--blue);
}

.state-block {
  display: grid;
  justify-items: start;
  gap: 10px;
  padding: 14px 0;
  color: var(--muted);
  font-size: 12px;
}

.state-block p {
  margin: 0;
}

.state-line {
  margin: 0;
  padding: 22px 0;
  color: var(--muted);
  font-size: 12px;
  text-align: center;
}

.backfill-hint {
  margin: 0 0 10px;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.6;
}
.inline-error {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border: 1px solid color-mix(in srgb, var(--red) 25%, var(--line));
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--red) 5%, var(--card));
  color: var(--red);
  font-size: 12px;
  line-height: 1.5;
}

.chart-stats {
  margin: 8px 0 0;
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 12px;
}

.resolution-note {
  margin: 8px 0 0;
  color: var(--muted);
  font-size: 12px;
}

.truncation-note {
  margin: 6px 0 0;
  padding: 6px 9px;
  border: 1px solid color-mix(in srgb, var(--amber) 28%, var(--line));
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--amber) 6%, var(--card));
  color: var(--amber);
  font-size: 12px;
  line-height: 1.5;
}

.table-scroll {
  overflow-x: auto;
}

.reading-table {
  min-width: 620px;
}

.reading-name {
  display: block;
  color: var(--ink);
  font-weight: 600;
}

.reading-code {
  display: block;
  color: var(--muted);
  font-size: 12px;
}

.reading-value {
  color: var(--ink);
  font-family: var(--font-mono);
  font-size: 14px;
  font-weight: 600;
}

.reading-unit {
  margin-left: 3px;
  color: var(--muted);
  font-size: 12px;
  font-weight: 400;
}

.mono {
  font-family: var(--font-mono);
}

.muted {
  color: var(--muted);
}

.point-form {
  display: grid;
  gap: 12px;
}

.form-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.type-select {
  width: 100%;
}

.form-error {
  margin: 0;
  color: var(--red);
  font-size: 12px;
  line-height: 1.5;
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
