<template>
  <el-dialog
    v-model="visible"
    title="资产类型"
    width="560px"
    destroy-on-close
  >
    <p class="dialog-intro">
      资产类型是租户级字典；被资产引用的类型不能删除。
    </p>

    <el-form label-width="64px" class="type-form" @submit.prevent>
      <div class="type-form-grid">
        <el-form-item label="编码" :error="codeError">
          <el-input
            v-model="form.code"
            placeholder="编码"
            @input="codeError = ''"
          />
        </el-form-item>
        <el-form-item label="名称" :error="nameError">
          <el-input
            v-model="form.name"
            placeholder="名称"
            @input="nameError = ''"
          />
        </el-form-item>
      </div>
      <div class="type-form-actions">
        <el-button type="primary" :loading="saving" @click="save">
          {{ editingId === null ? "保存" : "保存修改" }}
        </el-button>
        <el-button v-if="editingId !== null" @click="resetForm">
          取消编辑
        </el-button>
        <span v-if="editingCode" class="editing-hint">
          正在编辑 {{ editingCode }}
        </span>
      </div>
      <p v-if="formError" class="form-error" role="alert">{{ formError }}</p>
    </el-form>

    <div class="type-list">
      <div v-if="loading" class="type-status" role="status">
        正在加载资产类型…
      </div>
      <div v-else-if="error" class="type-status is-error" role="alert">
        <span>{{ error }}</span>
        <button type="button" class="retry" @click="emit('retry')">
          重试
        </button>
      </div>
      <div v-else-if="!loaded" class="type-status" role="status">
        正在加载资产类型…
      </div>
      <div v-else-if="types.length === 0" class="type-status">
        暂无资产类型
      </div>
      <ul v-else class="type-rows" aria-label="资产类型列表">
        <li
          v-for="type in types"
          :key="type.id"
          class="type-row"
          :class="{ 'is-editing': editingId === type.id }"
        >
          <code class="type-code mono">{{ type.code }}</code>
          <span class="type-name">{{ type.name }}</span>
          <div class="type-actions">
            <AppButton
              type="button"
              data-testid="type-attributes"
              @click="openAttributes(type)"
              size="sm"
            >
              属性
            </AppButton>
            <AppButton type="button" @click="startEdit(type)" size="sm">
              编辑
            </AppButton>
            <AppButton
              type="button"
              @click="requestDelete(type)"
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

    <AssetTypeAttributeDialog
      v-model="attrOpen"
      :type="attrType"
      @changed="emit('changed')"
    />
  </el-dialog>
</template>

<script setup lang="ts">
import { AppButton } from "../../components/ui";
import { computed, reactive, ref, watch } from "vue";
import { assetsApi, type AssetType } from "../../api/d3";
import { confirmDestructive } from "../../components/common/confirmAction";
import { apiErrorStatus, errorMessage } from "../../api/errors";
import AssetTypeAttributeDialog from "./AssetTypeAttributeDialog.vue";

const props = defineProps<{
  modelValue: boolean;
  types: AssetType[];
  loading: boolean;
  loaded: boolean;
  error: string;
}>();

const emit = defineEmits<{
  (event: "update:modelValue", value: boolean): void;
  (event: "changed"): void;
  (event: "retry"): void;
}>();

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit("update:modelValue", value),
});

const form = reactive({ code: "", name: "" });
const editingId = ref<number | null>(null);
const editingCode = ref("");
const saving = ref(false);
const codeError = ref("");
const nameError = ref("");
const formError = ref("");
const deleteError = ref("");
const attrOpen = ref(false);
const attrType = ref<AssetType | null>(null);

function openAttributes(type: AssetType): void {
  attrType.value = type;
  attrOpen.value = true;
}

function resetForm(): void {
  editingId.value = null;
  editingCode.value = "";
  form.code = "";
  form.name = "";
  codeError.value = "";
  nameError.value = "";
  formError.value = "";
  deleteError.value = "";
}

/* `destroy-on-close` only tears down the dialog slot; component state lives
   outside it. Reset on every open/close so a reopened dialog always starts in
   create mode without the previous edit or error state. */
watch(
  () => props.modelValue,
  () => {
    attrOpen.value = false;
    resetForm();
  },
);

function startEdit(type: AssetType): void {
  editingId.value = type.id;
  editingCode.value = type.code;
  form.code = type.code;
  form.name = type.name;
  codeError.value = "";
  nameError.value = "";
  formError.value = "";
  deleteError.value = "";
}

function validate(): boolean {
  codeError.value = "";
  nameError.value = "";
  formError.value = "";
  if (!form.code.trim()) {
    codeError.value = "请输入编码";
    return false;
  }
  if (!form.name.trim()) {
    nameError.value = "请输入名称";
    return false;
  }
  return true;
}

async function save(): Promise<void> {
  if (!validate()) return;
  saving.value = true;
  deleteError.value = "";
  const body = { code: form.code.trim(), name: form.name.trim() };
  try {
    if (editingId.value === null) {
      await assetsApi.createType(body);
    } else {
      await assetsApi.updateType(editingId.value, body);
    }
    resetForm();
    emit("changed");
  } catch (reason) {
    if (apiErrorStatus(reason) === 409) {
      codeError.value = errorMessage(reason);
    } else {
      formError.value = `保存失败：${errorMessage(reason)}`;
    }
  } finally {
    saving.value = false;
  }
}

async function requestDelete(type: AssetType): Promise<void> {
  deleteError.value = "";
  const confirmed = await confirmDestructive(
    `确定删除资产类型「${type.name}」？被资产引用的类型不能删除。`,
    "删除资产类型",
    { confirmButtonText: "删除", cancelButtonText: "取消" },
  );
  if (!confirmed) return;
  try {
    await assetsApi.removeType(type.id);
    if (editingId.value === type.id) resetForm();
    emit("changed");
  } catch (reason) {
    deleteError.value = `删除失败：${errorMessage(reason)}`;
  }
}
</script>

<style scoped>
.dialog-intro {
  margin: 0 0 12px;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.5;
}

.type-form {
  padding-bottom: 12px;
  border-bottom: 1px solid var(--line);
}

.type-form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 12px;
}

.type-form-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.editing-hint {
  color: var(--muted);
  font-size: 12px;
}

.form-error {
  margin: 6px 0 0;
  color: var(--red);
  font-size: 12px;
  line-height: 1.5;
}

.type-list {
  margin-top: 12px;
}

.type-status {
  display: flex;
  min-height: 64px;
  align-items: center;
  justify-content: center;
  gap: 8px;
  color: var(--muted);
  font-size: 12px;
}

.type-status.is-error {
  color: var(--red);
}

.retry {
  padding: 3px 10px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--card);
  color: var(--ink);
  font-size: 12px;
}

.type-rows {
  max-height: 260px;
  padding: 0;
  margin: 0;
  overflow-y: auto;
  list-style: none;
}

.type-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 10px;
  border-radius: 8px;
}

.type-row + .type-row {
  border-top: 1px dashed var(--line);
}

.type-row.is-editing {
  background: color-mix(in srgb, var(--blue) 7%, var(--card));
}

.type-code {
  flex: none;
  color: var(--muted);
  font-size: 12px;
}

.type-name {
  min-width: 0;
  flex: 1;
  overflow: hidden;
  color: var(--ink);
  font-size: 12px;
  font-weight: 550;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.type-actions {
  display: flex;
  flex: none;
  gap: 4px;
}

.mono {
  font-family: var(--font-mono);
}

@media (max-width: 560px) {
  .type-form-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
