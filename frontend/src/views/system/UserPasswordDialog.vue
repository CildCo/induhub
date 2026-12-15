<template>
  <el-dialog
    v-model="open"
    title="重置密码"
    width="480px"
    destroy-on-close
  >
    <p v-if="user" class="dialog-hint">
      目标用户：<strong>{{ user.username }}</strong>
    </p>

    <el-form label-width="80px" @submit.prevent>
      <el-form-item label="新密码" :error="passwordError">
        <el-input
          v-model="form.password"
          type="password"
          placeholder="新密码（至少 8 位）"
          autocomplete="new-password"
          show-password
          @input="clearErrors"
        />
      </el-form-item>
      <el-form-item label="确认密码" :error="confirmError">
        <el-input
          v-model="form.confirm"
          type="password"
          placeholder="再次输入新密码"
          autocomplete="new-password"
          show-password
          @input="clearErrors"
        />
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
import { iamApi, type User } from "../../api/d3";
import { apiErrorStatus, errorMessage } from "../../api/errors";

const MIN_LENGTH = 8;

const props = defineProps<{
  modelValue: boolean;
  user: User | null;
}>();

const emit = defineEmits<{
  (event: "update:modelValue", value: boolean): void;
  (event: "reset", user: User): void;
}>();

const open = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit("update:modelValue", value),
});

const form = reactive({ password: "", confirm: "" });
const saving = ref(false);
const passwordError = ref("");
const confirmError = ref("");
const formError = ref("");

watch(
  () => props.modelValue,
  (isOpen) => {
    if (!isOpen) return;
    form.password = "";
    form.confirm = "";
    clearErrors();
    saving.value = false;
  },
);

function clearErrors(): void {
  passwordError.value = "";
  confirmError.value = "";
  formError.value = "";
}

function close(): void {
  open.value = false;
}

function validate(): boolean {
  clearErrors();
  if (!form.password) {
    passwordError.value = "请输入新密码";
    return false;
  }
  if (form.password.length < MIN_LENGTH) {
    passwordError.value = `密码至少 ${MIN_LENGTH} 位`;
    return false;
  }
  if (form.confirm !== form.password) {
    confirmError.value = "两次输入的密码不一致";
    return false;
  }
  return true;
}

async function save(): Promise<void> {
  const target = props.user;
  if (target === null || saving.value) return;
  if (!validate()) return;

  saving.value = true;
  try {
    await iamApi.resetPassword(target.id, { password: form.password });
    emit("reset", target);
    close();
  } catch (reason) {
    const status = apiErrorStatus(reason);
    if (status === 403) {
      formError.value = "无权重置密码（403）";
    } else if (status === 404) {
      formError.value = "用户不存在，可能已被其他操作移除";
    } else {
      formError.value = `重置失败：${errorMessage(reason)}`;
    }
  } finally {
    saving.value = false;
  }
}
</script>

<style scoped>
.dialog-hint {
  margin: 0 0 12px;
  color: var(--muted);
  font-size: 12px;
}

.form-error {
  margin: 4px 0 0;
  color: var(--red);
  font-size: 12px;
}
</style>
