<template>
  <el-dialog
    v-model="open"
    title="新建用户"
    width="480px"
    destroy-on-close
  >
    <el-form label-width="80px" @submit.prevent>
      <el-form-item label="用户名" :error="usernameError">
        <el-input
          v-model="form.username"
          placeholder="用户名"
          autocomplete="off"
          @input="clearErrors"
        />
      </el-form-item>
      <el-form-item label="密码" :error="passwordError">
        <el-input
          v-model="form.password"
          type="password"
          placeholder="密码"
          autocomplete="new-password"
          show-password
          @input="clearErrors"
        />
      </el-form-item>
      <el-form-item label="邮箱">
        <el-input
          v-model="form.email"
          placeholder="邮箱（可选）"
          autocomplete="off"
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

const props = defineProps<{
  modelValue: boolean;
}>();

const emit = defineEmits<{
  (event: "update:modelValue", value: boolean): void;
  (event: "created", user: User): void;
}>();

const open = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit("update:modelValue", value),
});

const form = reactive({ username: "", password: "", email: "" });
const saving = ref(false);
const usernameError = ref("");
const passwordError = ref("");
const formError = ref("");

watch(
  () => props.modelValue,
  (isOpen) => {
    if (!isOpen) return;
    form.username = "";
    form.password = "";
    form.email = "";
    clearErrors();
    saving.value = false;
  },
);

function clearErrors(): void {
  usernameError.value = "";
  passwordError.value = "";
  formError.value = "";
}

function close(): void {
  open.value = false;
}

function validate(): boolean {
  clearErrors();
  if (!form.username.trim()) {
    usernameError.value = "请输入用户名";
    return false;
  }
  if (!form.password) {
    passwordError.value = "请输入密码";
    return false;
  }
  return true;
}

async function save(): Promise<void> {
  if (!validate()) return;
  saving.value = true;
  try {
    const user = await iamApi.createUser({
      username: form.username.trim(),
      password: form.password,
      email: form.email.trim() || null,
    });
    emit("created", user);
    close();
  } catch (reason) {
    const status = apiErrorStatus(reason);
    if (status === 409) {
      // Duplicate usernames are a field-level conflict, not a generic failure.
      usernameError.value = errorMessage(reason);
    } else if (status === 403) {
      formError.value = "无权创建用户（403）";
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
