<template>
  <el-dialog
    v-model="visible"
    :title="`属性模板 · ${type?.name ?? ''}`"
    width="720px"
    destroy-on-close
  >
    <p class="dialog-intro">
      属性模板定义在资产类型上。静态属性由人工填写，遥测属性绑定该资产下设备的点位。
      删除模板会同时清除所有资产上已填写的值。
    </p>

    <el-form label-width="72px" class="attr-form" @submit.prevent>
      <div class="form-grid">
        <el-form-item label="编码" :error="formErrors.code">
          <el-input
            v-model="form.code"
            placeholder="如 rated_power"
            @input="formErrors.code = ''"
          />
        </el-form-item>
        <el-form-item label="名称" :error="formErrors.name">
          <el-input
            v-model="form.name"
            placeholder="如 额定功率"
            @input="formErrors.name = ''"
          />
        </el-form-item>
        <el-form-item label="类型">
          <el-select v-model="form.dataType" class="full-width">
            <el-option label="数值" value="number" />
            <el-option label="文本" value="string" />
            <el-option label="布尔" value="boolean" />
          </el-select>
        </el-form-item>
        <el-form-item label="单位">
          <el-input v-model="form.unit" placeholder="如 kW" maxlength="32" />
        </el-form-item>
        <el-form-item label="来源">
          <el-select v-model="form.source" class="full-width">
            <el-option label="静态填写" value="static" />
            <el-option label="绑定点位" value="telemetry" />
          </el-select>
        </el-form-item>
        <el-form-item label="排序">
          <el-input
            v-model="form.sortOrder"
            type="number"
            min="0"
            max="999"
          />
        </el-form-item>
      </div>
      <label class="required-field">
        <el-switch v-model="form.required" />
        <span>必填（保存资产属性时校验）</span>
      </label>
      <div class="form-actions">
        <el-button type="primary" :loading="saving" @click="save">
          {{ editingId === null ? "添加属性" : "保存修改" }}
        </el-button>
        <el-button v-if="editingId !== null" @click="resetForm">
          取消编辑
        </el-button>
      </div>
      <p v-if="formErrors.form" class="form-error" role="alert">
        {{ formErrors.form }}
      </p>
    </el-form>

    <div class="attr-list">
      <p v-if="loading" class="list-state" role="status">正在加载属性…</p>
      <p v-else-if="loadError" class="list-state is-error" role="alert">
        {{ loadError }}
      </p>
      <p v-else-if="definitions.length === 0" class="list-state">
        还没有属性，先在上面添加一个。
      </p>
      <ul v-else class="attr-rows" aria-label="属性模板列表">
        <li
          v-for="definition in definitions"
          :key="definition.id"
          class="attr-row"
          :class="{ 'is-editing': editingId === definition.id }"
        >
          <code class="attr-code mono">{{ definition.code }}</code>
          <span class="attr-name">{{ definition.name }}</span>
          <span class="attr-meta">{{ dataTypeLabel(definition.data_type) }}</span>
          <span v-if="definition.unit" class="attr-meta">{{ definition.unit }}</span>
          <span class="attr-meta">{{ definition.source === "telemetry" ? "遥测" : "静态" }}</span>
          <span v-if="definition.required" class="attr-required">必填</span>
          <div class="attr-actions">
            <AppButton type="button" @click="startEdit(definition)" size="sm">
              编辑
            </AppButton>
            <AppButton
              type="button"
              @click="requestDelete(definition)"
              variant="danger" size="sm"
            >
              删除
            </AppButton>
          </div>
        </li>
      </ul>
    </div>

    <p v-if="deleteError" class="form-error" role="alert">{{ deleteError }}</p>

    <template #footer>
      <el-button @click="visible = false">关闭</el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { AppButton } from "../../components/ui";
import { computed, reactive, ref, watch } from "vue";
import {
  assetsApi,
  type AssetAttributeDefinition,
  type AssetAttributeDataType,
  type AssetAttributeSource,
  type AssetType,
} from "../../api/d3";
import { apiErrorStatus, errorMessage } from "../../api/errors";
import { confirmDestructive } from "../../components/common/confirmAction";

const props = defineProps<{
  modelValue: boolean;
  type: AssetType | null;
}>();

const emit = defineEmits<{
  (event: "update:modelValue", value: boolean): void;
  (event: "changed"): void;
}>();

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit("update:modelValue", value),
});

const definitions = ref<AssetAttributeDefinition[]>([]);
const loading = ref(false);
const loadError = ref("");
const saving = ref(false);
const deleteError = ref("");
const editingId = ref<number | null>(null);

const form = reactive({
  code: "",
  name: "",
  dataType: "number" as AssetAttributeDataType,
  unit: "",
  source: "static" as AssetAttributeSource,
  required: false,
  sortOrder: "0",
});

const formErrors = reactive({ code: "", name: "", form: "" });

const DATA_TYPE_LABELS: Record<string, string> = {
  number: "数值",
  string: "文本",
  boolean: "布尔",
};

function dataTypeLabel(value: string): string {
  return DATA_TYPE_LABELS[value] ?? value;
}

function resetForm(): void {
  editingId.value = null;
  form.code = "";
  form.name = "";
  form.dataType = "number";
  form.unit = "";
  form.source = "static";
  form.required = false;
  form.sortOrder = "0";
  formErrors.code = "";
  formErrors.name = "";
  formErrors.form = "";
}

function startEdit(definition: AssetAttributeDefinition): void {
  editingId.value = definition.id;
  form.code = definition.code;
  form.name = definition.name;
  form.dataType = definition.data_type;
  form.unit = definition.unit ?? "";
  form.source = definition.source;
  form.required = definition.required;
  form.sortOrder = String(definition.sort_order);
  formErrors.code = "";
  formErrors.name = "";
  formErrors.form = "";
  deleteError.value = "";
}

async function load(): Promise<void> {
  if (!props.type) {
    definitions.value = [];
    return;
  }
  loading.value = true;
  loadError.value = "";
  try {
    definitions.value = await assetsApi.definitions(props.type.id);
  } catch (reason) {
    loadError.value = `加载失败：${errorMessage(reason)}`;
  } finally {
    loading.value = false;
  }
}

async function save(): Promise<void> {
  if (!props.type) return;
  formErrors.code = "";
  formErrors.name = "";
  formErrors.form = "";
  if (!form.code.trim()) {
    formErrors.code = "请输入编码";
    return;
  }
  if (!form.name.trim()) {
    formErrors.name = "请输入名称";
    return;
  }
  const sortOrder = Number(form.sortOrder);
  const body = {
    code: form.code.trim(),
    name: form.name.trim(),
    data_type: form.dataType,
    unit: form.unit.trim() === "" ? null : form.unit.trim(),
    source: form.source,
    required: form.required,
    sort_order: Number.isFinite(sortOrder)
      ? Math.min(999, Math.max(0, Math.round(sortOrder)))
      : 0,
  };
  saving.value = true;
  try {
    if (editingId.value === null) {
      await assetsApi.createDefinition(props.type.id, body);
    } else {
      await assetsApi.updateDefinition(props.type.id, editingId.value, body);
    }
    resetForm();
    await load();
    emit("changed");
  } catch (reason) {
    if (apiErrorStatus(reason) === 409) {
      formErrors.code = errorMessage(reason);
    } else {
      formErrors.form = `保存失败：${errorMessage(reason)}`;
    }
  } finally {
    saving.value = false;
  }
}

async function requestDelete(definition: AssetAttributeDefinition): Promise<void> {
  if (!props.type) return;
  deleteError.value = "";
  const confirmed = await confirmDestructive(
    `确定删除属性「${definition.name}」？所有资产上已填写的值会一起清除。`,
    "删除属性",
    { confirmButtonText: "删除", cancelButtonText: "取消" },
  );
  if (!confirmed) return;
  try {
    await assetsApi.removeDefinition(props.type.id, definition.id);
    if (editingId.value === definition.id) resetForm();
    await load();
    emit("changed");
  } catch (reason) {
    deleteError.value = `删除失败：${errorMessage(reason)}`;
  }
}

watch(
  () => props.modelValue,
  (open) => {
    if (!open) return;
    resetForm();
    deleteError.value = "";
    void load();
  },
);
</script>

<style scoped>
.dialog-intro {
  margin: 0 0 12px;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.6;
}

.attr-form {
  padding-bottom: 12px;
  border-bottom: 1px solid var(--line);
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 12px;
}

.required-field {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
  color: var(--muted);
  font-size: 12px;
}

.form-actions {
  display: flex;
  gap: 8px;
}

.full-width {
  width: 100%;
}

.form-error {
  margin: 6px 0 0;
  color: var(--red);
  font-size: 12px;
  line-height: 1.5;
}

.attr-list {
  margin-top: 12px;
}

.list-state {
  margin: 0;
  padding: 14px 0;
  color: var(--muted);
  font-size: 12px;
}

.list-state.is-error {
  color: var(--red);
}

.attr-rows {
  max-height: 240px;
  padding: 0;
  margin: 0;
  overflow-y: auto;
  list-style: none;
}

.attr-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 7px 8px;
  border-radius: 8px;
}

.attr-row + .attr-row {
  border-top: 1px dashed var(--line);
}

.attr-row.is-editing {
  background: color-mix(in srgb, var(--blue) 7%, var(--card));
}

.attr-code {
  flex: none;
  color: var(--muted);
  font-size: 12px;
}

.attr-name {
  min-width: 0;
  flex: 1;
  overflow: hidden;
  color: var(--ink);
  font-size: 12px;
  font-weight: 550;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.attr-meta {
  flex: none;
  color: var(--muted);
  font-size: 12px;
}

.attr-required {
  flex: none;
  padding: 1px 6px;
  border-radius: 999px;
  background: color-mix(in srgb, var(--red) 8%, var(--card));
  color: var(--red);
  font-size: 12px;
}

.attr-actions {
  display: flex;
  flex: none;
  gap: 4px;
}

.mono {
  font-family: var(--font-mono);
}

@media (max-width: 640px) {
  .form-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
