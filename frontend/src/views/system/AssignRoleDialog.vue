<template>
  <el-dialog
    v-model="open"
    title="分配角色"
    width="560px"
    destroy-on-close
  >
    <p v-if="user" class="dialog-hint">
      目标用户：<strong>{{ user.username }}</strong>
    </p>

    <el-form label-width="88px" @submit.prevent>
      <el-form-item label="角色" :error="roleError">
        <p v-if="rolesLoading" class="field-hint" role="status">
          正在加载角色…
        </p>
        <div v-else-if="rolesError" class="field-error" role="alert">
          <span>{{ rolesError }}</span>
          <button type="button" class="retry" @click="loadRoles">重试</button>
        </div>
        <p v-else-if="roles.length === 0" class="field-hint">
          暂无角色，请先在「角色管理」中创建角色。
        </p>
        <template v-else>
          <el-select
            v-model="roleId"
            class="full-width"
            placeholder="选择角色"
            aria-label="角色"
            filterable
          >
            <el-option
              v-for="role in roles"
              :key="role.id"
              :label="`${role.name}（${role.code}）`"
              :value="role.id"
            />
          </el-select>
          <p v-if="rolesTruncated" class="field-hint">
            仅显示前 {{ roles.length }} 个角色，共 {{ rolesTotal }} 个。
          </p>
        </template>
      </el-form-item>

      <ScopePicker v-model="scope" />

      <p v-if="formError" class="form-error" role="alert">
        {{ formError }}
      </p>
    </el-form>

    <template #footer>
      <el-button @click="close">取消</el-button>
      <el-button
        type="primary"
        :loading="saving"
        :disabled="roleId === null || rolesLoading || roles.length === 0"
        @click="submit"
      >
        分配角色
      </el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import ScopePicker from "../../components/common/ScopePicker.vue";
import {
  iamApi,
  type Role,
  type ScopeValue,
  type User,
} from "../../api/d3";
import { apiErrorStatus, errorMessage } from "../../api/errors";

const props = defineProps<{
  modelValue: boolean;
  user: User | null;
}>();

const emit = defineEmits<{
  (event: "update:modelValue", value: boolean): void;
  (event: "assigned", payload: { user: User; role: Role }): void;
}>();

const open = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit("update:modelValue", value),
});

const roles = ref<Role[]>([]);
const rolesTotal = ref(0);
const rolesLoading = ref(false);
const rolesError = ref("");
const roleId = ref<number | null>(null);
const scope = ref<ScopeValue>({ scope_type: "tenant", scope_id: null });
const roleError = ref("");
const formError = ref("");
const saving = ref(false);

let rolesController: AbortController | null = null;

const rolesTruncated = computed(
  () => rolesTotal.value > roles.value.length,
);

watch(
  () => props.modelValue,
  (isOpen) => {
    if (!isOpen) return;
    roleId.value = null;
    scope.value = { scope_type: "tenant", scope_id: null };
    roleError.value = "";
    formError.value = "";
    saving.value = false;
    void loadRoles();
  },
);

async function loadRoles(): Promise<void> {
  rolesController?.abort();
  const controller = new AbortController();
  rolesController = controller;
  rolesLoading.value = true;
  rolesError.value = "";
  try {
    const data = await iamApi.roles(1, 100, controller.signal);
    if (controller.signal.aborted) return;
    roles.value = data.items;
    rolesTotal.value = data.total;
  } catch (reason) {
    if (controller.signal.aborted) return;
    if (apiErrorStatus(reason) === 403) {
      rolesError.value = "无权查看角色（403）";
    } else {
      rolesError.value = `角色加载失败：${errorMessage(reason)}`;
    }
  } finally {
    if (rolesController === controller) {
      rolesLoading.value = false;
    }
  }
}

function close(): void {
  open.value = false;
}

async function submit(): Promise<void> {
  const target = props.user;
  if (target === null || roleId.value === null) return;
  roleError.value = "";
  formError.value = "";

  if (scope.value.scope_type !== "tenant" && scope.value.scope_id === null) {
    formError.value = "请选择授权对象";
    return;
  }

  saving.value = true;
  try {
    await iamApi.assignRole(target.id, {
      role_id: roleId.value,
      scope_type: scope.value.scope_type,
      scope_id:
        scope.value.scope_type === "tenant" ? null : scope.value.scope_id,
    });
    const role = roles.value.find((item) => item.id === roleId.value);
    if (role) emit("assigned", { user: target, role });
    close();
  } catch (reason) {
    const status = apiErrorStatus(reason);
    if (status === 404) {
      // The role or user no longer exists on the server.
      roleError.value = errorMessage(reason);
    } else if (status === 403) {
      formError.value = "无权分配角色（403）";
    } else {
      formError.value = `分配失败：${errorMessage(reason)}`;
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

.field-hint {
  margin: 2px 0 0;
  color: var(--muted);
  font-size: 12px;
}

.field-error {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  color: var(--red);
  font-size: 12px;
}

.form-error {
  margin: 4px 0 0;
  color: var(--red);
  font-size: 12px;
}

.retry {
  padding: 3px 10px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--card);
  color: var(--ink);
  font-size: 12px;
}

.retry:hover {
  border-color: color-mix(in srgb, var(--blue) 30%, var(--line));
  color: var(--blue);
}

.full-width {
  width: 100%;
}
</style>
