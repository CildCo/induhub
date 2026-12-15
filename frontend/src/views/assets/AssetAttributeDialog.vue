<template>
  <AppDrawer
    v-model="visible"
    title="编辑资产属性"
    size="lg"
  >
    <p class="dialog-intro">
      {{ assetName }}：静态属性直接填写，遥测属性绑定该资产下的设备点位。
    </p>

    <p v-if="loading" class="state" role="status">正在加载属性…</p>
    <p v-else-if="rows.length === 0" class="state">
      该资产类型还没有定义属性。先到「资产类型」里添加属性，再回来填写。
    </p>
    <div v-else class="attr-rows">
      <div
        v-for="row in rows"
        :key="row.definition_id"
        class="attr-row"
        :data-testid="`attr-row-${row.code}`"
      >
        <div class="attr-label">
          <strong>{{ row.name }}</strong>
          <span class="attr-code mono">{{ row.code }}</span>
          <span v-if="row.unit" class="attr-unit">{{ row.unit }}</span>
          <span v-if="row.required" class="attr-required" aria-hidden="true">*</span>
          <span class="attr-source">{{
            row.source === "telemetry" ? "遥测" : "静态"
          }}</span>
        </div>
        <el-input
          v-if="row.source === 'static'"
          v-model="row.value_text"
          maxlength="512"
          :placeholder="`请输入${row.name}`"
          :data-testid="`attr-value-${row.code}`"
        />
        <div v-else class="attr-binding">
          <el-select
            v-model="row.device_id"
            placeholder="选择设备"
            clearable
            filterable
            :data-testid="`attr-device-${row.code}`"
            @change="onDeviceChange(row)"
          >
            <el-option
              v-for="device in devices"
              :key="device.id"
              :label="`${device.name}（${device.code}）`"
              :value="device.id"
            />
          </el-select>
          <el-select
            v-model="row.point_code"
            placeholder="选择点位"
            clearable
            filterable
            :disabled="row.device_id === null"
            :data-testid="`attr-point-${row.code}`"
          >
            <el-option
              v-for="point in pointsFor(row.device_id)"
              :key="point.code"
              :label="pointLabel(point)"
              :value="point.code"
            />
          </el-select>
          <el-select v-model="row.aggregate" style="width: 130px">
            <el-option label="取第一个" value="first" />
            <el-option label="求和" value="sum" />
            <el-option label="平均" value="avg" />
            <el-option label="最小" value="min" />
            <el-option label="最大" value="max" />
            <el-option label="计数" value="count" />
          </el-select>
          <el-input
            v-model="row.formula"
            placeholder="公式，例如 (T01+T02)/2"
            style="width: 180px"
          />
          <AppButton size="sm" @click="addBinding(row)">+ 绑定</AppButton>
          <div v-if="row.bindings.length" class="extra-bindings">
            <div v-for="(binding, index) in row.bindings" :key="index" class="extra-binding">
              <el-select v-model="binding.device_id" placeholder="设备" filterable size="small">
                <el-option v-for="device in devices" :key="device.id" :label="device.code" :value="device.id" />
              </el-select>
              <el-select v-model="binding.point_code" placeholder="点位" filterable size="small">
                <el-option v-for="point in pointsFor(binding.device_id)" :key="point.code" :label="point.code" :value="point.code" />
              </el-select>
              <AppButton size="sm" @click="removeBinding(row, index)">移除</AppButton>
            </div>
          </div>
        </div>
      </div>
    </div>

    <p v-if="loadError" class="form-error" role="alert">{{ loadError }}</p>
    <p v-if="error" class="form-error" role="alert">{{ error }}</p>

    <template #footer>
      <AppButton @click="visible = false">取消</AppButton>
      <AppButton
        variant="primary"
        :loading="saving"
        :disabled="rows.length === 0"
        data-testid="asset-attributes-save"
        @click="save"
      >
        保存
      </AppButton>
    </template>
  </AppDrawer>
</template>

<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import { devicesApi, type Device, type Point } from "../../api/d2";
import {
  assetsApi,
  type AssetAttribute,
  type AssetAttributeValueBody,
} from "../../api/d3";
import { errorMessage } from "../../api/errors";
import { AppButton, AppDrawer } from "../../components/ui";

const props = defineProps<{
  modelValue: boolean;
  assetId: number | null;
  assetName: string;
  attributes: AssetAttribute[];
}>();

const emit = defineEmits<{
  (event: "update:modelValue", value: boolean): void;
  (event: "saved"): void;
}>();

interface AttributeRow {
  definition_id: number;
  code: string;
  name: string;
  unit: string | null;
  source: "static" | "telemetry";
  required: boolean;
  value_text: string;
  device_id: number | null;
  point_code: string | null;
  bindings: Array<{ device_id: number | null; point_code: string | null }>;
  formula: string;
  aggregate: "first" | "sum" | "avg" | "min" | "max" | "count";
}

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit("update:modelValue", value),
});

const rows = reactive<AttributeRow[]>([]);
const devices = ref<Device[]>([]);
const points = ref<Record<number, Point[]>>({});
const loading = ref(false);
const saving = ref(false);
const loadError = ref("");
const error = ref("");

function hydrate(): void {
  rows.splice(0, rows.length);
  for (const attribute of props.attributes) {
    rows.push({
      definition_id: attribute.definition_id,
      code: attribute.code,
      name: attribute.name,
      unit: attribute.unit,
      source: attribute.source,
      required: attribute.required,
      value_text: attribute.value_text ?? "",
      device_id: attribute.device_id,
      point_code: attribute.point_code,
      bindings: (attribute.bindings ?? []).map((binding) => ({ ...binding })),
      formula: attribute.formula ?? "",
      aggregate: (attribute.aggregate as AttributeRow["aggregate"]) ?? "first",
    });
  }
}

function pointsFor(deviceId: number | null): Point[] {
  const id = typeof deviceId === "number" ? deviceId : Number.NaN;
  return Number.isFinite(id) ? points.value[id] ?? [] : [];
}

function pointLabel(point: Point): string {
  const unit = point.unit ? ` (${point.unit})` : "";
  return `${point.code} ${point.name}${unit}`;
}

function addBinding(row: AttributeRow): void {
  row.bindings.push({ device_id: row.device_id, point_code: null });
}

function removeBinding(row: AttributeRow, index: number): void {
  row.bindings.splice(index, 1);
}

function onDeviceChange(row: AttributeRow): void {
  const options = pointsFor(row.device_id);
  if (row.point_code && !options.some((item) => item.code === row.point_code)) {
    row.point_code = null;
  }
}

async function loadBindings(): Promise<void> {
  loadError.value = "";
  devices.value = [];
  points.value = {};
  if (props.assetId === null) return;
  loading.value = true;
  try {
    devices.value = await devicesApi.list({ asset_id: props.assetId });
    const loaded = await Promise.all(
      devices.value.map(async (device) => ({
        id: device.id,
        items: await devicesApi.points(device.id),
      })),
    );
    points.value = Object.fromEntries(
      loaded.map((entry) => [entry.id, entry.items]),
    );
  } catch (reason) {
    loadError.value = `加载设备与点位失败：${errorMessage(reason)}`;
  } finally {
    loading.value = false;
  }
}

function payload(): AssetAttributeValueBody[] {
  return rows.map((row) => {
    if (row.source === "telemetry") {
      const bindings = row.bindings
        .filter(
          (binding) =>
            typeof binding.device_id === "number" && binding.point_code,
        )
        .map((binding) => ({
          device_id: binding.device_id as number,
          point_code: binding.point_code as string,
        }));
      return {
        definition_id: row.definition_id,
        device_id:
          typeof row.device_id === "number" ? row.device_id : null,
        point_code:
          typeof row.point_code === "string" && row.point_code
            ? row.point_code
            : null,
        bindings,
        formula: row.formula.trim() || null,
        aggregate: row.aggregate,
      };
    }
    return {
      definition_id: row.definition_id,
      value_text: row.value_text.trim() === "" ? null : row.value_text,
    };
  });
}

async function save(): Promise<void> {
  if (props.assetId === null) return;
  saving.value = true;
  error.value = "";
  try {
    await assetsApi.saveAttributes(props.assetId, payload());
    visible.value = false;
    emit("saved");
  } catch (reason) {
    error.value = errorMessage(reason);
  } finally {
    saving.value = false;
  }
}

watch(
  () => props.modelValue,
  (open) => {
    if (!open) return;
    hydrate();
    error.value = "";
    void loadBindings();
  },
);
</script>

<style scoped>
.dialog-intro {
  margin: 0 0 14px;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.6;
}

.state {
  margin: 0;
  padding: 18px 0;
  color: var(--muted);
  font-size: 12px;
}

.attr-rows {
  display: flex;
  flex-direction: column;
  gap: 2px;
  max-height: 52vh;
  overflow-y: auto;
}

.attr-row {
  display: grid;
  grid-template-columns: minmax(0, 220px) minmax(0, 1fr);
  gap: 12px;
  align-items: center;
  padding: 9px 2px;
  border-bottom: 1px solid var(--line-soft);
}

.attr-label {
  display: flex;
  min-width: 0;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.attr-label strong {
  color: var(--ink);
  font-size: 12px;
  font-weight: 600;
}

.attr-code {
  color: var(--muted);
  font-size: 12px;
}

.attr-unit {
  color: var(--muted);
  font-size: 12px;
}

.attr-required {
  color: var(--red);
}

.attr-source {
  padding: 1px 6px;
  border-radius: 999px;
  background: var(--surface-muted);
  color: var(--muted);
  font-size: 12px;
}

.attr-binding {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}
.extra-bindings {
  display: flex;
  flex-direction: column;
  gap: 6px;
  width: 100%;
}
.extra-binding {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) auto;
  gap: 6px;
}

.form-error {
  margin: 10px 0 0;
  color: var(--red);
  font-size: 12px;
  line-height: 1.5;
}

.mono {
  font-family: var(--font-mono);
}

@media (max-width: 720px) {
  .attr-row {
    grid-template-columns: minmax(0, 1fr);
    gap: 6px;
  }
}
</style>
