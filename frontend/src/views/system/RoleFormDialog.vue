<template>
  <el-dialog
    v-model="open"
    :title="isEdit ? '编辑角色' : '新建角色'"
    width="640px"
    destroy-on-close
  >
    <el-form label-width="80px" @submit.prevent>
      <el-form-item label="编码" :error="codeError">
        <el-input
          v-model="form.code"
          placeholder="编码"
          autocomplete="off"
          :disabled="isEdit"
          @input="clearErrors"
        />
      </el-form-item>
      <el-form-item label="名称" :error="nameError">
        <el-input
          v-model="form.name"
          placeholder="名称"
          autocomplete="off"
          @input="clearErrors"
        />
      </el-form-item>
      <el-form-item label="权限">
        <PermissionPicker v-model="permissions" />
      </el-form-item>
      <p v-if="formError" class="form-error" role="alert">
        {{ formError }}
      </p>
    </el-form>
    <template #footer>
      <el-button @click="close">取消</el-button>
      <el-button type="primary" :loading="saving" @click="save">
        保存
      </el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import PermissionPicker from "../../components/common/PermissionPicker.vue";
import { iamApi, type Role } from "../../api/d3";
import { apiErrorStatus, errorMessage } from "../../api/errors";

const props = defineProps<{
  modelValue: boolean;
  /** When present the dialog edits this role; otherwise it creates one. */
  role?: Role | null;
}>();

const emit = defineEmits<{
  (event: "update:modelValue", value: boolean): void;
  (event: "created", role: Role): void;
  (event: "updated", role: Role): void;
}>();

const open = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit("update:modelValue", value),
});

const isEdit = computed(() => Boolean(props.role));

const form = reactive({ code: "", name: "" });
const permissions = ref<string[]>([]);
const saving = ref(false);
const codeError = ref("");
const nameError = ref("");
const formError = ref("");

watch(
  () => props.modelValue,
  (isOpen) => {
    if (!isOpen) return;
    if (props.role) {
      form.code = props.role.code;
      form.name = props.role.name;
      permissions.value = [...props.role.permissions];
    } else {
      form.code = "";
      form.name = "";
      permissions.value = [];
    }
    clearErrors();
    saving.value = false;
  },
);

function clearErrors(): void {
  codeError.value = "";
  nameError.value = "";
  formError.value = "";
}

function close(): void {
  open.value = false;
}

function validate(): boolean {
  clearErrors();
  if (!isEdit.value && !form.code.trim()) {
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
  try {
    if (isEdit.value && props.role) {
      const role = await iamApi.updateRole(props.role.id, {
        name: form.name.trim(),
        permissions: permissions.value,
      });
      emit("updated", role);
    } else {
      const role = await iamApi.createRole({
        code: form.code.trim(),
        name: form.name.trim(),
        permissions: permissions.value,
      });
      emit("created", role);
    }
    close();
  } catch (reason) {
    const status = apiErrorStatus(reason);
    if (status === 409) {
      codeError.value = errorMessage(reason);
    } else if (status === 403) {
      formError.value = isEdit.value
        ? "无权编辑角色（403）"
        : "无权创建角色（403）";
    } else if (status === 404) {
      formError.value = "角色不存在，可能已被其他操作移除";
    } else {
      formError.value = `保存失败：${errorMessage(reason)}`;
    }
  } finally {
    saving.value = false;
  }
}
</script>

<style scoped>
.form-error {
  margin: 4px 0 0;
  color: var(--red);
  font-size: 12px;
}
</style>
