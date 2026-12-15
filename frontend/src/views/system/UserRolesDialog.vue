<template>
  <el-dialog
    v-model="open"
    title="用户角色"
    width="560px"
    destroy-on-close
    @closed="onClosed"
  >
    <p v-if="user" class="dialog-hint">
      目标用户：<strong>{{ user.username }}</strong>
    </p>

    <div v-if="loading" class="state-hint" role="status">
      正在加载角色分配…
    </div>
    <div v-else-if="loadError" class="field-error" role="alert">
      <span>{{ loadError }}</span>
      <button type="button" class="retry" @click="loadAssignments">
        重试
      </button>
    </div>
    <p v-else-if="assignments.length === 0" class="state-hint">
      该用户暂无角色分配
    </p>
    <div v-else class="table-scroll">
      <table class="assignment-table">
        <caption class="sr-only">
          用户角色分配
        </caption>
        <thead>
          <tr>
            <th scope="col">角色</th>
            <th scope="col">编码</th>
            <th scope="col">授权范围</th>
            <th scope="col">操作</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="assignment in assignments"
            :key="assignment.id"
            data-testid="user-role-row"
          >
            <td class="role-name">{{ assignment.role_name }}</td>
            <td class="mono">{{ assignment.role_code }}</td>
            <td class="muted">{{ scopeLabel(assignment) }}</td>
            <td class="actions-cell">
              <AppButton
                type="button"
                :aria-label="`移除角色 ${assignment.role_name}`"
                @click="remove(assignment)"
                size="sm"
              >
                移除
              </AppButton>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <p v-if="removeError" class="form-error" role="alert">
      {{ removeError }}
    </p>

    <template #footer>
      <el-button @click="close">关闭</el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { AppButton } from "../../components/ui";
import { computed, ref, watch } from "vue";
import {
  iamApi,
  type User,
  type UserRoleAssignment,
} from "../../api/d3";
import { confirmDestructive } from "../../components/common/confirmAction";
import {
  apiErrorStatus,
  errorMessage,
  isAbortError,
} from "../../api/errors";

const SCOPE_LABELS: Record<string, string> = {
  tenant: "租户",
  site: "站点",
  asset: "资产",
  device: "设备",
  device_group: "设备分组",
};

const props = defineProps<{
  modelValue: boolean;
  user: User | null;
}>();

const emit = defineEmits<{
  (event: "update:modelValue", value: boolean): void;
  (
    event: "removed",
    payload: { user: User; assignment: UserRoleAssignment },
  ): void;
}>();

const open = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit("update:modelValue", value),
});

const assignments = ref<UserRoleAssignment[]>([]);
const loading = ref(false);
const loadError = ref("");
const removeError = ref("");

let listController: AbortController | null = null;

watch(
  () => props.modelValue,
  (isOpen) => {
    if (!isOpen) return;
    assignments.value = [];
    removeError.value = "";
    void loadAssignments();
  },
);

function scopeLabel(assignment: UserRoleAssignment): string {
  const label = SCOPE_LABELS[assignment.scope_type] ?? assignment.scope_type;
  return assignment.scope_id === null
    ? label
    : `${label} #${assignment.scope_id}`;
}

async function loadAssignments(): Promise<void> {
  const target = props.user;
  if (target === null) return;
  listController?.abort();
  const controller = new AbortController();
  listController = controller;
  loading.value = true;
  loadError.value = "";
  try {
    const items = await iamApi.userRoles(target.id, controller.signal);
    if (controller.signal.aborted || listController !== controller) return;
    assignments.value = items;
  } catch (reason) {
    if (isAbortError(reason) || controller.signal.aborted) return;
    if (apiErrorStatus(reason) === 403) {
      loadError.value = "无权查看用户角色（403）";
    } else if (apiErrorStatus(reason) === 404) {
      loadError.value = "用户不存在，可能已被其他操作移除";
    } else {
      loadError.value = `角色加载失败：${errorMessage(reason)}`;
    }
  } finally {
    if (listController === controller) {
      loading.value = false;
    }
  }
}

function close(): void {
  open.value = false;
}

function onClosed(): void {
  listController?.abort();
  listController = null;
  assignments.value = [];
  loading.value = false;
  loadError.value = "";
  removeError.value = "";
}

async function remove(assignment: UserRoleAssignment): Promise<void> {
  const target = props.user;
  if (target === null) return;

  const confirmed = await confirmDestructive(
    `确定要移除角色「${assignment.role_name}」的分配吗？`,
    "移除角色",
    { confirmButtonText: "移除", cancelButtonText: "取消" },
  );
  if (!confirmed) return;

  removeError.value = "";
  try {
    await iamApi.removeUserRole(target.id, assignment.id);
    emit("removed", { user: target, assignment });
    await loadAssignments();
  } catch (reason) {
    const status = apiErrorStatus(reason);
    if (status === 403) {
      removeError.value = "无权移除用户角色（403）";
    } else if (status === 404) {
      removeError.value = "角色分配不存在，可能已被其他操作移除";
      await loadAssignments();
    } else {
      removeError.value = `移除失败：${errorMessage(reason)}`;
    }
  }
}
</script>

<style scoped>
.dialog-hint {
  margin: 0 0 12px;
  color: var(--muted);
  font-size: 12px;
}

.state-hint {
  margin: 0;
  padding: 14px 0;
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

.table-scroll {
  overflow-x: auto;
}

.assignment-table {
  width: 100%;
  min-width: 440px;
  border-collapse: collapse;
}

.assignment-table th {
  padding: 8px 12px;
  border-bottom: 1px solid var(--line);
  background: #fafcfe;
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
  text-align: left;
  white-space: nowrap;
}

.assignment-table td {
  padding: 8px 12px;
  border-bottom: 1px solid var(--line);
  font-size: 12px;
  white-space: nowrap;
}

.assignment-table tbody tr:last-child td {
  border-bottom: 0;
}

.role-name {
  color: var(--ink);
  font-weight: 550;
}

.actions-cell {
  text-align: right;
}

.form-error {
  margin: 8px 0 0;
  color: var(--red);
  font-size: 12px;
}

.muted {
  color: var(--muted);
}

.mono {
  font-family: var(--font-mono);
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
