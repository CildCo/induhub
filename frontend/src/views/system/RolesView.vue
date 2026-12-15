<template>
  <div class="roles-page">
    <PageHeader
      title="角色管理"
      description="查看租户内的角色及其权限字符串，创建自定义角色。"
    >
      <template #actions>
        <el-button
          v-if="auth.can('iam.role.write')"
          type="primary"
          @click="openCreate"
        >
          新建角色
        </el-button>
        <el-button @click="goToUsers">用户管理</el-button>
      </template>
    </PageHeader>

    <p v-if="actionMessage" class="action-banner is-success" role="status">
      {{ actionMessage }}
    </p>
    <p v-if="actionError" class="action-banner" role="alert">
      {{ actionError }}
    </p>

    <ListSurface>
      <div v-if="loading" class="table-state" role="status">正在加载角色…</div>
      <p v-else-if="error" class="table-error" role="alert">
        <span>{{ error }}</span>
        <AppButton type="button" @click="loadRoles" size="sm">重试</AppButton>
      </p>
      <EmptyState
        v-else-if="roles.length === 0"
        title="暂无角色"
        description="创建角色后即可为用户分配权限。"
      />

      <div v-else class="table-scroll">
        <table class="data-table">
          <caption class="sr-only">角色列表</caption>
          <thead>
            <tr>
              <th scope="col">编码</th>
              <th scope="col">名称</th>
              <th scope="col">权限</th>
              <th v-if="auth.can('iam.role.write')" scope="col">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="role in roles" :key="role.id" data-testid="role-row">
              <td class="mono role-code">{{ role.code }}</td>
              <td class="role-name">{{ role.name }}</td>
              <td>
                <div
                  v-if="role.permissions.length"
                  class="perm-chips"
                  data-testid="role-permissions"
                >
                  <code
                    v-for="permission in visiblePermissions(role)"
                    :key="permission"
                    class="perm-chip"
                  >
                    {{ permission }}
                  </code>
                  <span
                    v-if="hiddenCount(role) > 0"
                    class="perm-chip perm-more"
                    role="note"
                    tabindex="0"
                    :title="hiddenPermissions(role).join('、')"
                    :aria-label="hiddenPermissionLabel(role)"
                  >
                    +{{ hiddenCount(role) }}
                  </span>
                </div>
                <span v-else class="muted">—</span>
              </td>
              <td v-if="auth.can('iam.role.write')" class="actions-cell">
                <div class="row-actions">
                  <AppButton
                    type="button"
                    :aria-label="`编辑角色 ${role.name}`"
                    @click="openEdit(role)"
                    size="sm"
                  >
                    编辑
                  </AppButton>
                  <AppButton
                    type="button"
                    :aria-label="`删除角色 ${role.name}`"
                    @click="removeRole(role)"
                    variant="danger" size="sm"
                  >
                    删除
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
        unit="个角色"
        @update:page="changePage"
        @update:page-size="changePageSize"
      />
    </ListSurface>

    <RoleFormDialog
      v-model="formOpen"
      :role="editingRole"
      @created="onCreated"
      @updated="onUpdated"
    />
  </div>
</template>

<script setup lang="ts">
import { AppButton } from "../../components/ui";
import { onMounted, onUnmounted, ref } from "vue";
import { useRouter } from "vue-router";
import PageHeader from "../../components/common/PageHeader.vue";
import ListSurface from "../../components/common/ListSurface.vue";
import EmptyState from "../../components/common/EmptyState.vue";
import PaginationBar from "../../components/common/PaginationBar.vue";
import RoleFormDialog from "./RoleFormDialog.vue";
import { confirmDestructive } from "../../components/common/confirmAction";
import { iamApi, type Role } from "../../api/d3";
import { useAuthStore } from "../../stores/auth";
import {
  apiErrorStatus,
  errorMessage,
  isAbortError,
} from "../../api/errors";

/* Show at most four permission strings per row; the remainder collapses into
   a `+N` chip whose tooltip lists the hidden strings. The full list is never
   replaced by an invented summary. */
const MAX_CHIPS = 4;

const router = useRouter();
const auth = useAuthStore();

const roles = ref<Role[]>([]);
const total = ref(0);
const page = ref(1);
const pageSize = ref(20);
const loading = ref(true);
const error = ref("");
const actionMessage = ref("");
const actionError = ref("");
const formOpen = ref(false);
const editingRole = ref<Role | null>(null);

let listController: AbortController | null = null;

function visiblePermissions(role: Role): string[] {
  return role.permissions.slice(0, MAX_CHIPS);
}

function hiddenPermissions(role: Role): string[] {
  return role.permissions.slice(MAX_CHIPS);
}

function hiddenCount(role: Role): number {
  return Math.max(0, role.permissions.length - MAX_CHIPS);
}

function hiddenPermissionLabel(role: Role): string {
  return `另有 ${hiddenCount(role)} 项权限：${hiddenPermissions(role).join("、")}`;
}

function openCreate(): void {
  actionMessage.value = "";
  actionError.value = "";
  editingRole.value = null;
  formOpen.value = true;
}

function openEdit(role: Role): void {
  actionMessage.value = "";
  actionError.value = "";
  editingRole.value = role;
  formOpen.value = true;
}

async function loadRoles(): Promise<void> {
  listController?.abort();
  const controller = new AbortController();
  listController = controller;
  loading.value = true;
  error.value = "";
  try {
    const data = await iamApi.roles(page.value, pageSize.value, controller.signal);
    if (controller.signal.aborted || listController !== controller) return;
    roles.value = data.items;
    total.value = data.total;
    page.value = data.page;
  } catch (reason) {
    if (isAbortError(reason) || controller.signal.aborted) return;
    if (apiErrorStatus(reason) === 403) {
      error.value = "无权访问此功能（403）";
    } else {
      error.value = `角色加载失败：${errorMessage(reason)}`;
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
  void loadRoles();
}

function changePageSize(value: number): void {
  if (value === pageSize.value) return;
  pageSize.value = value;
  page.value = 1;
  void loadRoles();
}

async function onCreated(role: Role): Promise<void> {
  actionError.value = "";
  actionMessage.value = `已创建角色 ${role.name}`;
  page.value = 1;
  await loadRoles();
  // New rows are appended by the server; when the first page is full, follow
  // the new role to the last page instead of silently hiding it.
  if (!roles.value.some((item) => item.id === role.id) && total.value > 0) {
    const lastPage = Math.max(1, Math.ceil(total.value / pageSize.value));
    if (lastPage !== page.value) {
      page.value = lastPage;
      await loadRoles();
    }
  }
}

async function onUpdated(role: Role): Promise<void> {
  actionError.value = "";
  actionMessage.value = `已更新角色 ${role.name}`;
  // Re-read the list so the row reflects the server's saved values.
  await loadRoles();
}

async function removeRole(role: Role): Promise<void> {
  actionMessage.value = "";
  actionError.value = "";

  const confirmed = await confirmDestructive(
    `删除后该角色将从角色列表移除，且不可恢复。确定要删除角色「${role.name}」吗？`,
    "删除角色",
    { confirmButtonText: "删除", cancelButtonText: "取消" },
  );
  if (!confirmed) return;

  try {
    await iamApi.deleteRole(role.id);
    actionMessage.value = `已删除角色 ${role.name}`;
    await loadRoles();
  } catch (reason) {
    const status = apiErrorStatus(reason);
    if (status === 409 || status === 400) {
      // ROLE_IN_USE / ROLE_PROTECTED: the server message is authoritative.
      actionError.value = errorMessage(reason);
    } else if (status === 403) {
      actionError.value = "无权删除角色（403）";
    } else if (status === 404) {
      actionError.value = "角色不存在，可能已被其他操作移除";
      await loadRoles();
    } else {
      actionError.value = `删除失败：${errorMessage(reason)}`;
    }
  }
}

function goToUsers(): void {
  void router.push("/admin/users");
}

onMounted(loadRoles);

onUnmounted(() => listController?.abort());
</script>

<style scoped>
.roles-page {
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

.role-code {
  color: var(--muted);
  white-space: nowrap;
}

.role-name {
  color: var(--ink);
  font-weight: 600;
  white-space: nowrap;
}

.perm-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  padding: 6px 0;
}

.perm-chip {
  padding: 2px 8px;
  border: 1px solid var(--line);
  border-radius: 999px;
  background: var(--surface-muted);
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  white-space: nowrap;
}

.perm-more {
  cursor: help;
  background: var(--blue-soft);
  color: var(--blue);
}

.perm-more:focus-visible {
  outline: 2px solid var(--blue);
  outline-offset: 2px;
}

.actions-cell {
  text-align: right;
  white-space: nowrap;
}
</style>
