<template>
  <div class="users-page">
    <PageHeader
      title="用户管理"
      description="查看租户内的用户账号，创建新用户并分配角色与授权范围。"
    >
      <template #actions>
        <el-button
          v-if="auth.can('iam.user.write')"
          type="primary"
          @click="openCreate"
        >
          新建用户
        </el-button>
        <el-button @click="goToRoles">角色管理</el-button>
      </template>
    </PageHeader>

    <p v-if="actionMessage" class="action-banner is-success" role="status">
      {{ actionMessage }}
    </p>
    <p v-if="actionError" class="action-banner" role="alert">
      {{ actionError }}
    </p>

    <ListSurface>
      <div v-if="loading" class="table-state" role="status">正在加载用户…</div>
      <p v-else-if="error" class="table-error" role="alert">
        <span>{{ error }}</span>
        <AppButton type="button" @click="loadUsers" size="sm">重试</AppButton>
      </p>
      <EmptyState
        v-else-if="users.length === 0"
        title="暂无用户"
        description="创建第一个用户后即可分配角色与授权范围。"
      />

      <div v-else class="table-scroll">
        <table class="data-table">
          <caption class="sr-only">用户列表</caption>
          <thead>
            <tr>
              <th scope="col">用户名</th>
              <th scope="col">邮箱</th>
              <th scope="col">状态</th>
              <th v-if="auth.can('iam.user.write')" scope="col">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="user in users" :key="user.id" data-testid="user-row">
              <td class="mono user-name">{{ user.username }}</td>
              <td class="muted">{{ user.email || "—" }}</td>
              <td>
                <StatusPill :label="statusLabel(user.status)" :tone="statusTone(user.status)" />
              </td>
              <td v-if="auth.can('iam.user.write')" class="actions-cell">
                <div class="row-actions">
                  <AppButton
                    type="button"
                    :aria-label="`编辑 ${user.username}`"
                    @click="openEdit(user)"
                    size="sm"
                  >
                    编辑
                  </AppButton>
                  <AppButton
                    type="button"
                    :aria-label="`重置 ${user.username} 的密码`"
                    @click="openPassword(user)"
                    size="sm"
                  >
                    重置密码
                  </AppButton>
                  <AppButton
                    type="button"
                    :aria-label="`查看 ${user.username} 的角色`"
                    @click="openRoles(user)"
                    size="sm"
                  >
                    角色
                  </AppButton>
                  <AppButton
                    type="button"
                    :aria-label="`为 ${user.username} 分配角色`"
                    @click="openAssign(user)"
                    size="sm"
                  >
                    分配角色
                  </AppButton>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <PaginationBar
        v-if="!loading && !error"
        :page="page"
        :page-size="pageSize"
        :total="total"
        unit="个用户"
        @update:page="changePage"
        @update:page-size="changePageSize"
      />
    </ListSurface>

    <UserCreateDialog v-model="createOpen" @created="onCreated" />
    <UserEditDialog v-model="editOpen" :user="editTarget" @updated="onEdited" />
    <UserPasswordDialog v-model="passwordOpen" :user="passwordTarget" @reset="onPasswordReset" />
    <UserRolesDialog v-model="rolesOpen" :user="rolesTarget" @removed="onRoleRemoved" />
    <AssignRoleDialog v-model="assignOpen" :user="assignTarget" @assigned="onAssigned" />
  </div>
</template>

<script setup lang="ts">
import { AppButton } from "../../components/ui";
import { onMounted, onUnmounted, ref } from "vue";
import { useRouter } from "vue-router";
import PageHeader from "../../components/common/PageHeader.vue";
import ListSurface from "../../components/common/ListSurface.vue";
import EmptyState from "../../components/common/EmptyState.vue";
import StatusPill from "../../components/bento/StatusPill.vue";
import PaginationBar from "../../components/common/PaginationBar.vue";
import AssignRoleDialog from "./AssignRoleDialog.vue";
import UserCreateDialog from "./UserCreateDialog.vue";
import UserEditDialog from "./UserEditDialog.vue";
import UserPasswordDialog from "./UserPasswordDialog.vue";
import UserRolesDialog from "./UserRolesDialog.vue";
import {
  iamApi,
  type Role,
  type User,
  type UserRoleAssignment,
} from "../../api/d3";
import { useAuthStore } from "../../stores/auth";
import {
  apiErrorStatus,
  errorMessage,
  isAbortError,
} from "../../api/errors";

const router = useRouter();
const auth = useAuthStore();

const users = ref<User[]>([]);
const total = ref(0);
const page = ref(1);
const pageSize = ref(20);
const loading = ref(true);
const error = ref("");
const actionMessage = ref("");
const actionError = ref("");

const createOpen = ref(false);
const editOpen = ref(false);
const editTarget = ref<User | null>(null);
const passwordOpen = ref(false);
const passwordTarget = ref<User | null>(null);
const rolesOpen = ref(false);
const rolesTarget = ref<User | null>(null);
const assignOpen = ref(false);
const assignTarget = ref<User | null>(null);

let listController: AbortController | null = null;

function statusLabel(status: string): string {
  if (status === "active") return "启用";
  if (status === "disabled") return "停用";
  return status;
}

function statusTone(status: string): "online" | "error" | "neutral" {
  if (status === "active") return "online";
  if (status === "disabled") return "error";
  return "neutral";
}

async function loadUsers(): Promise<void> {
  listController?.abort();
  const controller = new AbortController();
  listController = controller;
  loading.value = true;
  error.value = "";
  try {
    const data = await iamApi.users(page.value, pageSize.value, controller.signal);
    if (controller.signal.aborted || listController !== controller) return;
    users.value = data.items;
    total.value = data.total;
    page.value = data.page;
  } catch (reason) {
    if (isAbortError(reason) || controller.signal.aborted) return;
    if (apiErrorStatus(reason) === 403) {
      error.value = "无权访问此功能（403）";
    } else {
      error.value = `用户加载失败：${errorMessage(reason)}`;
    }
  } finally {
    if (listController === controller) {
      loading.value = false;
    }
  }
}

function changePage(value: number): void {
  if (value === page.value) return;
  page.value = value;
  void loadUsers();
}

function changePageSize(value: number): void {
  if (value === pageSize.value) return;
  pageSize.value = value;
  page.value = 1;
  void loadUsers();
}

async function onCreated(user: User): Promise<void> {
  actionError.value = "";
  actionMessage.value = `已创建用户 ${user.username}`;
  page.value = 1;
  await loadUsers();
  // New rows are appended by the server; when the first page is full, follow
  // the new user to the last page instead of silently hiding it.
  if (!users.value.some((item) => item.id === user.id) && total.value > 0) {
    const lastPage = Math.max(1, Math.ceil(total.value / pageSize.value));
    if (lastPage !== page.value) {
      page.value = lastPage;
      await loadUsers();
    }
  }
}

function openCreate(): void {
  actionMessage.value = "";
  actionError.value = "";
  createOpen.value = true;
}

function openEdit(user: User): void {
  actionMessage.value = "";
  actionError.value = "";
  editTarget.value = user;
  editOpen.value = true;
}

async function onEdited(user: User): Promise<void> {
  actionError.value = "";
  actionMessage.value = `已更新用户 ${user.username}`;
  // Re-read the list so the row reflects the server's saved values.
  await loadUsers();
}

function openPassword(user: User): void {
  actionMessage.value = "";
  actionError.value = "";
  passwordTarget.value = user;
  passwordOpen.value = true;
}

function onPasswordReset(user: User): void {
  actionError.value = "";
  actionMessage.value = `已重置用户 ${user.username} 的密码`;
}

function openRoles(user: User): void {
  actionMessage.value = "";
  actionError.value = "";
  rolesTarget.value = user;
  rolesOpen.value = true;
}

function onRoleRemoved(payload: {
  user: User;
  assignment: UserRoleAssignment;
}): void {
  actionError.value = "";
  actionMessage.value = `已移除用户 ${payload.user.username} 的角色 ${payload.assignment.role_name}`;
}

function openAssign(user: User): void {
  actionMessage.value = "";
  actionError.value = "";
  assignTarget.value = user;
  assignOpen.value = true;
}

function onAssigned(payload: { user: User; role: Role }): void {
  actionError.value = "";
  actionMessage.value = `已为用户 ${payload.user.username} 分配角色 ${payload.role.name}`;
}

function goToRoles(): void {
  void router.push("/admin/roles");
}

onMounted(loadUsers);

onUnmounted(() => listController?.abort());
</script>

<style scoped>
.users-page {
  display: flex;
  flex-direction: column;
  gap: var(--page-gap);
}

.action-banner {
  margin: 0;
  padding: 9px 14px;
  border: 1px solid color-mix(in srgb, var(--red) 30%, var(--line));
  border-radius: var(--radius);
  background: color-mix(in srgb, var(--red) 6%, var(--card));
  color: var(--red);
  font-size: var(--text-sm);
}

.action-banner.is-success {
  border-color: color-mix(in srgb, var(--green) 30%, var(--line));
  background: color-mix(in srgb, var(--green) 6%, var(--card));
  color: var(--green);
}

.toolbar-count {
  margin-left: auto;
  color: var(--muted);
  font-size: var(--text-xs);
  white-space: nowrap;
}

.table-scroll {
  overflow-x: auto;
}

.table-state {
  padding: 18px 16px;
  color: var(--muted);
  font-size: var(--text-sm);
}

.table-error {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  margin: 0;
  padding: 9px 16px;
  border-bottom: 1px solid color-mix(in srgb, var(--red) 20%, var(--line));
  background: color-mix(in srgb, var(--red) 6%, var(--card));
  color: var(--red);
  font-size: var(--text-sm);
}

.user-name {
  color: var(--ink);
  font-weight: 600;
}

.actions-cell {
  text-align: right;
  white-space: nowrap;
}
</style>
