<template>
  <el-dialog
    v-model="visible"
    title="从采集点生成属性"
    width="720px"
    class="model-dialog"
    append-to-body
    data-testid="point-import-dialog"
    @open="load"
  >
    <p class="dialog-hint">
      把该产品下所有设备已有的采集点直接变成物模型属性，不用再填一遍。已存在的标识会自动跳过。
    </p>

    <p v-if="loading" class="state-note" role="status">正在读取采集点…</p>
    <p v-else-if="error" class="dialog-error" role="alert">
      {{ error }}
      <button type="button" class="retry" @click="load">重试</button>
    </p>
    <template v-else>
      <p v-if="rows.length === 0" class="state-note" data-testid="point-import-empty">
        这个产品下还没有采集点。先在「数据采集」里给设备添加标签，再回来生成属性。
      </p>
      <template v-else>
        <label class="select-all">
          <el-checkbox
            :model-value="allSelected"
            :indeterminate="someSelected"
            data-testid="point-import-all"
            @update:model-value="toggleAll"
          >
            全选新增点位
          </el-checkbox>
          <span class="count">{{ selectedCount }} / {{ availableCount }} 个可导入</span>
        </label>
        <div class="point-table-wrap">
          <table class="point-table">
            <thead>
              <tr>
                <th scope="col" class="check-col"></th>
                <th scope="col">点位</th>
                <th scope="col">名称</th>
                <th scope="col">类型</th>
                <th scope="col">单位</th>
                <th scope="col">量程</th>
                <th scope="col">状态</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="row in rows"
                :key="row.point.code"
                :data-testid="`point-import-row`"
              >
                <td class="check-col">
                  <el-checkbox
                    v-model="row.selected"
                    :disabled="row.exists"
                    :data-testid="`point-import-check-${row.point.code}`"
                  />
                </td>
                <td class="mono">{{ row.point.code }}</td>
                <td>
                  {{ row.point.name }}
                  <span class="mapped-key">→ {{ row.key }}</span>
                </td>
                <td>{{ typeLabel(row.point.data_type) }}</td>
                <td>{{ row.point.unit || "—" }}</td>
                <td class="mono">{{ rangeLabel(row.point) }}</td>
                <td>
                  <span v-if="row.exists" class="chip muted-chip">已存在</span>
                  <span v-else class="chip new-chip">新增</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>
    </template>

    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button
        type="primary"
        data-testid="point-import-apply"
        :disabled="selectedCount === 0 || loading"
        @click="apply"
      >
        生成 {{ selectedCount }} 个属性
      </el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed, ref } from "vue";
import { productsApi, type ProductPoint } from "../../api/d2";
import { errorMessage } from "../../api/errors";
import {
  keyFromPointCode,
  propertyRow,
  propertyTypeFromPoint,
  PROPERTY_TYPE_OPTIONS,
  type PropertyRow,
} from "./modelTypes";

interface ImportRow {
  point: ProductPoint;
  key: string;
  exists: boolean;
  selected: boolean;
}

const props = defineProps<{
  open: boolean;
  productId: number;
  existingKeys: string[];
}>();

const emit = defineEmits<{
  (event: "update:open", value: boolean): void;
  (event: "import", rows: PropertyRow[]): void;
}>();

const visible = computed({
  get: () => props.open,
  set: (value: boolean) => emit("update:open", value),
});

const rows = ref<ImportRow[]>([]);
const loading = ref(false);
const error = ref("");

const availableCount = computed(
  () => rows.value.filter((row) => !row.exists).length,
);
const selectedCount = computed(
  () => rows.value.filter((row) => row.selected && !row.exists).length,
);
const allSelected = computed(
  () => availableCount.value > 0 && selectedCount.value === availableCount.value,
);
const someSelected = computed(
  () => selectedCount.value > 0 && selectedCount.value < availableCount.value,
);

function typeLabel(dataType: string): string {
  const type = propertyTypeFromPoint(dataType);
  return PROPERTY_TYPE_OPTIONS.find((option) => option.value === type)?.label ?? type;
}

function rangeLabel(point: ProductPoint): string {
  if (point.range_min === null && point.range_max === null) return "—";
  return `${point.range_min ?? "…"} ~ ${point.range_max ?? "…"}`;
}

async function load(): Promise<void> {
  if (!props.productId) return;
  loading.value = true;
  error.value = "";
  try {
    const points = await productsApi.points(props.productId);
    const existing = new Set(props.existingKeys.filter(Boolean));
    const used = new Set(existing);
    rows.value = points.map((point) => {
      const natural = keyFromPointCode(point.code, point.name, new Set());
      const exists = existing.has(natural);
      let key = natural;
      if (!exists) {
        key = dedupeKey(natural, used);
        used.add(key);
      }
      return { point, key, exists, selected: !exists };
    });
  } catch (reason) {
    error.value = `采集点读取失败：${errorMessage(reason)}`;
    rows.value = [];
  } finally {
    loading.value = false;
  }
}

function dedupeKey(base: string, used: Set<string>): string {
  if (!used.has(base)) return base;
  let index = 2;
  while (used.has(`${base}_${index}`)) index += 1;
  return `${base}_${index}`;
}

function toggleAll(value: unknown): void {
  const checked = value === true;
  for (const row of rows.value) {
    if (!row.exists) row.selected = checked;
  }
}

function apply(): void {
  const picked = rows.value.filter((row) => row.selected && !row.exists);
  if (picked.length === 0) return;
  emit(
    "import",
    picked.map((row) =>
      propertyRow({
        key: row.key,
        name: row.point.name || row.point.code,
        type: propertyTypeFromPoint(row.point.data_type),
        access: "r",
        unit: row.point.unit ?? "",
        min: row.point.range_min ?? undefined,
        max: row.point.range_max ?? undefined,
      }),
    ),
  );
  visible.value = false;
}
</script>

<style scoped>
.dialog-hint {
  margin: 0 0 12px;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.6;
}

.state-note {
  color: var(--muted);
  font-size: 12px;
}

.dialog-error {
  color: var(--red);
  font-size: 12px;
}

.retry {
  margin-left: 8px;
  border: 1px solid var(--line);
  border-radius: 7px;
  background: var(--card);
  color: var(--red);
  font-size: 12px;
  padding: 3px 8px;
}

.select-all {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 8px;
}

.count {
  color: var(--muted);
  font-size: 12px;
}

.point-table-wrap {
  max-height: 420px;
  overflow: auto;
  border: 1px solid var(--line);
  border-radius: 10px;
}

.point-table {
  width: 100%;
  min-width: 620px;
  border-collapse: collapse;
}

.point-table th {
  position: sticky;
  top: 0;
  z-index: 1;
  padding: 8px 10px;
  border-bottom: 1px solid var(--line);
  background: var(--surface-head);
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
  text-align: left;
  white-space: nowrap;
}

.point-table td {
  padding: 8px 10px;
  border-bottom: 1px solid var(--line-soft);
  font-size: 12px;
}

.point-table tbody tr:last-child td {
  border-bottom: 0;
}

.check-col {
  width: 34px;
}

.mapped-key {
  margin-left: 6px;
  color: var(--faint);
  font-size: 12px;
}

.chip {
  padding: 2px 7px;
  border-radius: 999px;
  font-size: 12px;
}

.new-chip {
  background: color-mix(in srgb, var(--green) 12%, transparent);
  color: var(--green);
}

.muted-chip {
  background: var(--surface-head);
  color: var(--muted);
}
</style>
