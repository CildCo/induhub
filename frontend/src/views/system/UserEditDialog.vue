<template>
  <el-dialog
    v-model="open"
    title="编辑用户"
    width="480px"
    destroy-on-close
  >
    <p v-if="user" class="dialog-hint">
      目标用户：<strong>{{ user.username }}</strong>
    </p>

    <el-form label-width="80px" @submit.prevent>
      <el-form-item label="邮箱">
        <el-input
          v-model="form.email"
          placeholder="邮箱（可选）"
          autocomplete="off"
          @input="formError = ''"
        />
      </el-form-item>
      <el-form-item label="状态">
        <el-select v-model="form.status" class="status-select" aria-label="用户状态">
          <el-option label="启用" value="active" />
          <el-option label="停用" value="disabled" />
        </el-select>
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
import { confirmDestructive } from "../../components/common/confirmAction";
import { apiErrorStatus, errorMessage } from "../../api/errors";

type UserStatus = "active" | "disabled";

const props = defineProps<{
  modelValue: boolean;
  user: User | null;
}>();

const emit = defineEmits<{
  (event: "update:modelValue", value: boolean): void;
  (event: "updated", user: User): void;
}>();

const open = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit("update:modelValue", value),
});

const form = reactive({ email: "", status: "active" as UserStatus });
const saving = ref(false);
const formError = ref("");

watch(
  () => props.modelValue,
  (isOpen) => {
    if (!isOpen) return;
    form.email = props.user?.email ?? "";
    form.status = props.user?.status === "disabled" ? "disabled" : "active";
    formError.value = "";
    saving.value = false;
  },
);

function close(): void {
  open.value = false;
}

async function save(): Promise<void> {
  const target = props.user;
  if (target === null || saving.value) return;

  formError.value = "";
  // A disable is a destructive change: confirm before it reaches the server.
  if (form.status === "disabled" && target.status !== "disabled") {
    const confirmed = await confirmDestructive(
      `停用后该用户将无法登录。确定要停用用户「${target.username}」吗？`,
      "停用用户",
      { confirmButtonText: "停用", cancelButtonText: "取消" },
    );
    if (!confirmed) return;
  }

  saving.value = true;
  try {
    const updated = await iamApi.updateUser(target.id, {
      email: form.email.trim() || null,
      status: form.status,
    });
    emit("updated", updated);
    close();
  } catch (reason) {
    const status = apiErrorStatus(reason);
    if (status === 403) {
      formError.value = "无权编辑用户（403）";
    } else if (status === 404) {
      formError.value = "用户不存在，可能已被其他操作移除";
    } else {
      // Includes CANNOT_DISABLE_SELF: the server message is authoritative.
      formError.value = errorMessage(reason);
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

.status-select {
  width: 100%;
}

.form-error {
  margin: 4px 0 0;
  color: var(--red);
  font-size: 12px;
}
</style>
