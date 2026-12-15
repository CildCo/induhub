<template>
  <div class="group-page">
    <PageHeader
      title="设备分组"
      description="维护租户下的设备分组并管理分组成员。"
    >
      <template v-if="auth.can('device.group.write')" #actions>
        <el-button type="primary" @click="openCreate">新建分组</el-button>
      </template>
    </PageHeader>

    <p v-if="groupActionError" class="action-banner" role="alert">
      {{ groupActionError }}
    </p>

    <ListSurface data-testid="groups-card">
      <template #toolbar>
        <span class="surface-title">分组列表</span>
        <span v-if="!loading && !error" class="toolbar-count">
          共 {{ groups.length }} 个分组
        </span>
      </template>

      <p v-if="error" class="table-error" role="alert">
        <span>{{ error }}</span>
        <button type="button" class="table-retry" @click="loadGroups">
          重试
        </button>
      </p>

      <p v-else-if="loading" class="table-state" role="status">
        正在加载设备分组…
      </p>

      <p v-else-if="groups.length === 0" class="table-state" role="status">
        暂无设备分组
      </p>

      <div v-else class="table-scroll">
        <table class="data-table group-table">
          <caption class="sr-only">设备分组列表</caption>
          <thead>
            <tr>
              <th scope="col">编码</th>
              <th scope="col">名称</th>
              <th scope="col">描述</th>
              <th scope="col">成员数</th>
              <th scope="col">创建时间</th>
              <th scope="col">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="group in groups"
              :key="group.id"
              data-testid="group-row"
              :class="{ 'is-selected': selectedId === group.id }"
            >
              <td class="mono group-code">{{ group.code }}</td>
              <td class="group-name">{{ group.name }}</td>
              <td class="muted group-desc">
                {{ group.description || "—" }}
              </td>
              <td>
                <span
                  v-if="memberCounts[group.id] === null ||
                    memberCounts[group.id] === undefined"
                  class="muted"
                  data-testid="group-count"
                  :aria-label="
                    countErrors[group.id]
                      ? '成员数加载失败'
                      : '正在加载成员数'
                  "
                  :title="
                    countErrors[group.id]
                      ? '成员数加载失败'
                      : '正在加载成员数'
                  "
                >—</span>
                <span v-else class="count-value mono" data-testid="group-count">{{
                  memberCounts[group.id]
                }}</span>
              </td>
              <td class="muted">{{ formatTime(group.created_at) }}</td>
              <td class="actions-cell">
                <AppButton
                  type="button"
                  :aria-label="`查看成员 ${group.name}`"
                  @click="selectGroup(group)"
                  size="sm"
                >
                  查看成员
                </AppButton>
                <AppButton
                  v-if="auth.can('device.group.write')"
                  type="button"
                  :aria-label="`编辑 ${group.name}`"
                  @click="openEdit(group)"
                  size="sm"
                >
                  编辑
                </AppButton>
                <AppButton
                  v-if="auth.can('device.group.write')"
                  type="button"
                  :aria-label="`删除 ${group.name}`"
                  :disabled="deletingId === group.id"
                  @click="requestDelete(group)"
                  variant="danger" size="sm"
                >
                  删除
                </AppButton>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </ListSurface>

    <ListSurface v-if="selectedGroup" data-testid="members-card">
      <template #toolbar>
        <span class="surface-title">
          分组成员 · {{ selectedGroup.name }}
        </span>
        <el-button
          v-if="auth.can('device.group.write')"
          size="small"
          type="primary"
          class="members-add"
          @click="openAddMember"
        >
          添加成员
        </el-button>
      </template>

      <p v-if="membersError" class="table-error" role="alert">
        <span>{{ membersError }}</span>
        <button type="button" class="table-retry" @click="reloadMembers">
          重试
        </button>
      </p>

      <p v-else-if="membersLoading" class="table-state" role="status">
        正在加载分组成员…
      </p>

      <p
        v-else-if="members.length === 0"
        class="table-state"
        role="status"
      >
        该分组暂无设备
      </p>

      <div v-else class="table-scroll">
        <table class="data-table member-table">
          <caption class="sr-only">分组成员列表</caption>
          <thead>
            <tr>
              <th scope="col">编码</th>
              <th scope="col">名称</th>
              <th scope="col">生命周期</th>
              <th scope="col">连接状态</th>
              <th scope="col">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="device in members"
              :key="device.id"
              data-testid="member-row"
            >
              <td class="mono member-code">{{ device.code }}</td>
              <td class="member-name">{{ device.name }}</td>
              <td>
                <StatusPill
                  :label="lifecycleLabel(device.lifecycle_status)"
                  :tone="lifecycleTone(device.lifecycle_status)"
                />
              </td>
              <td>
                <StatusText
                  :label="connectivityLabel(device.connectivity_status)"
                  :tone="connectivityTone(device.connectivity_status) as any"
                />
              </td>
              <td class="actions-cell">
                <AppButton
                  v-if="auth.can('device.group.write')"
                  type="button"
                  :aria-label="`从分组移除 ${device.name}`"
                  @click="removeMember(device)"
                  variant="danger" size="sm"
                >
                  移除
                </AppButton>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <p v-if="memberActionError" class="action-error" role="alert">
        {{ memberActionError }}
      </p>
    </ListSurface>

    <el-dialog
      v-model="dialogOpen"
      :title="dialogTitle"
      width="480px"
      destroy-on-close
    >
      <el-form label-width="80px" @submit.prevent>
        <el-form-item label="编码" :error="codeError">
          <el-input
            v-model="form.code"
            placeholder="编码"
            @input="clearFormErrors"
          />
        </el-form-item>
        <el-form-item label="名称">
          <el-input
            v-model="form.name"
            placeholder="名称"
            @input="clearFormErrors"
          />
        </el-form-item>
        <el-form-item label="描述">
          <el-input
            v-model="form.description"
            type="textarea"
            :rows="2"
            placeholder="描述（可选）"
            @input="clearFormErrors"
          />
        </el-form-item>
        <p v-if="formError" class="form-error" role="alert">
          {{ formError }}
        </p>
      </el-form>
      <template #footer>
        <el-button @click="dialogOpen = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">
          保存
        </el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="addOpen"
      title="添加分组成员"
      width="480px"
      destroy-on-close
    >
      <p class="dialog-hint">
        目标分组：<strong>{{ selectedGroup?.name }}</strong>
      </p>
      <el-form label-width="80px" @submit.prevent>
        <el-form-item label="设备">
          <el-select
            v-model="addDeviceId"
            class="full-width"
            placeholder="搜索设备编码或名称"
            filterable
            :loading="addDevicesLoading"
            :disabled="addDevicesLoading || addCandidates.length === 0"
          >
            <el-option
              v-for="device in addCandidates"
              :key="device.id"
              :label="`${device.name}（${device.code}）`"
              :value="device.id"
            />
          </el-select>
          <p v-if="addDevicesError" class="field-error" role="alert">
            {{ addDevicesError }}
          </p>
          <p
            v-else-if="
              !addDevicesLoading && addCandidates.length === 0
            "
            class="field-hint"
          >
            没有可添加的设备
          </p>
        </el-form-item>
        <p v-if="addError" class="form-error" role="alert">
          {{ addError }}
        </p>
      </el-form>
      <template #footer>
        <el-button @click="addOpen = false">取消</el-button>
        <el-button
          type="primary"
          :loading="addSaving"
          :disabled="addDeviceId === null"
          @click="saveMember"
        >
          添加
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { AppButton } from "../../components/ui";
import { computed, onMounted, onUnmounted, reactive, ref } from "vue";
import StatusPill from "../../components/bento/StatusPill.vue";
import ListSurface from "../../components/common/ListSurface.vue";
import PageHeader from "../../components/common/PageHeader.vue";
import StatusText from "../../components/common/StatusText.vue";
import { confirmDestructive } from "../../components/common/confirmAction";
import { useAuthStore } from "../../stores/auth";
import {
  deviceGroupsApi,
  type DeviceGroup,
  type DeviceGroupUpdateBody,
} from "../../api/d3";
import { devicesApi, type Device } from "../../api/d2";
import {
  apiErrorStatus,
  errorMessage,
  isAbortError,
} from "../../api/errors";
import {
  connectivityLabel,
  connectivityTone,
  lifecycleLabel,
  lifecycleTone,
} from "../devices/useDevices";

const groups = ref<DeviceGroup[]>([]);
const loading = ref(false);
const error = ref("");
const groupActionError = ref("");
const deletingId = ref<number | null>(null);
const auth = useAuthStore();

/* Member counts are loaded per group from the same members endpoint the panel
   uses. A missing value means "not loaded yet" and renders as `—`; a failed
   fetch keeps the dash and records the reason for the title tooltip. Only the
   loaded list length is ever shown, never an inferred number. */
const memberCounts = ref<Record<number, number | null>>({});
const countErrors = ref<Record<number, boolean>>({});

const selectedId = ref<number | null>(null);
const members = ref<Device[]>([]);
const membersLoading = ref(false);
const membersError = ref("");
const memberActionError = ref("");

const selectedGroup = computed(
  () => groups.value.find((group) => group.id === selectedId.value) ?? null,
);

let listController: AbortController | null = null;
let countsController: AbortController | null = null;
let membersController: AbortController | null = null;

const dialogOpen = ref(false);
const editingId = ref<number | null>(null);
const saving = ref(false);
const codeError = ref("");
const formError = ref("");
const form = reactive({ code: "", name: "", description: "" });
const original = reactive<{
  code: string;
  name: string;
  description: string | null;
}>({ code: "", name: "", description: null });

const dialogTitle = computed(() =>
  editingId.value === null ? "新建分组" : "编辑分组",
);

const addOpen = ref(false);
const addDeviceId = ref<number | null>(null);
const addDevices = ref<Device[]>([]);
const addDevicesLoading = ref(false);
const addDevicesError = ref("");
const addSaving = ref(false);
const addError = ref("");
let addDevicesController: AbortController | null = null;

const addCandidates = computed(() => {
  const memberIds = new Set(members.value.map((device) => device.id));
  return addDevices.value.filter((device) => !memberIds.has(device.id));
});

function formatTime(raw: string): string {
  if (!raw) return "—";
  // The API returns naive UTC timestamps; append the zone when it is absent so
  // the browser does not read them as local time.
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/.test(raw);
  const date = new Date(hasZone ? raw : `${raw}Z`);
  if (Number.isNaN(date.getTime())) return raw;
  return date.toLocaleString("zh-CN", { hour12: false });
}

async function loadCounts(list: DeviceGroup[]): Promise<void> {
  countsController?.abort();
  const controller = new AbortController();
  countsController = controller;
  const pending: Record<number, number | null> = {};
  for (const group of list) pending[group.id] = null;
  memberCounts.value = pending;
  countErrors.value = {};

  await Promise.all(
    list.map(async (group) => {
      try {
        const loaded = await deviceGroupsApi.members(
          group.id,
          controller.signal,
        );
        if (controller.signal.aborted) return;
        // A fresh members load for the selected group is newer than this
        // count request; never let the older count overwrite it.
        const count =
          selectedId.value === group.id && !membersLoading.value
            ? members.value.length
            : loaded.length;
        memberCounts.value = {
          ...memberCounts.value,
          [group.id]: count,
        };
      } catch (reason) {
        if (isAbortError(reason) || controller.signal.aborted) return;
        countErrors.value = { ...countErrors.value, [group.id]: true };
      }
    }),
  );
}

async function loadGroups(): Promise<void> {
  listController?.abort();
  const controller = new AbortController();
  listController = controller;
  loading.value = true;
  error.value = "";
  groupActionError.value = "";
  try {
    const items = await deviceGroupsApi.list(controller.signal);
    if (controller.signal.aborted || listController !== controller) return;
    groups.value = items;
    if (
      selectedId.value !== null &&
      !items.some((group) => group.id === selectedId.value)
    ) {
      selectedId.value = null;
      members.value = [];
      membersError.value = "";
    }
    loading.value = false;
    void loadCounts(items);
  } catch (reason) {
    if (isAbortError(reason) || controller.signal.aborted) return;
    error.value = `设备分组加载失败：${errorMessage(reason)}`;
  } finally {
    if (listController === controller) {
      loading.value = false;
    }
  }
}

async function loadMembers(groupId: number): Promise<void> {
  membersController?.abort();
  const controller = new AbortController();
  membersController = controller;
  membersLoading.value = true;
  membersError.value = "";
  memberActionError.value = "";
  members.value = [];
  try {
    const items = await deviceGroupsApi.members(groupId, controller.signal);
    if (controller.signal.aborted || selectedId.value !== groupId) return;
    members.value = items;
    memberCounts.value = { ...memberCounts.value, [groupId]: items.length };
    countErrors.value = { ...countErrors.value, [groupId]: false };
  } catch (reason) {
    if (
      isAbortError(reason) ||
      controller.signal.aborted ||
      selectedId.value !== groupId
    ) {
      return;
    }
    membersError.value = `分组成员加载失败：${errorMessage(reason)}`;
  } finally {
    if (membersController === controller) {
      membersLoading.value = false;
    }
  }
}

function reloadMembers(): void {
  if (selectedId.value !== null) void loadMembers(selectedId.value);
}

function selectGroup(group: DeviceGroup): void {
  selectedId.value = group.id;
  void loadMembers(group.id);
}

function resetFormState(): void {
  codeError.value = "";
  formError.value = "";
}

function clearFormErrors(): void {
  resetFormState();
}

function openCreate(): void {
  editingId.value = null;
  Object.assign(form, { code: "", name: "", description: "" });
  original.code = "";
  original.name = "";
  original.description = null;
  resetFormState();
  dialogOpen.value = true;
}

function openEdit(group: DeviceGroup): void {
  editingId.value = group.id;
  Object.assign(form, {
    code: group.code,
    name: group.name,
    description: group.description ?? "",
  });
  original.code = group.code;
  original.name = group.name;
  original.description = group.description ?? null;
  resetFormState();
  dialogOpen.value = true;
}

function validate(): boolean {
  resetFormState();
  if (!form.code.trim()) {
    codeError.value = "请输入编码";
    return false;
  }
  if (!form.name.trim()) {
    formError.value = "请输入名称";
    return false;
  }
  return true;
}

async function save(): Promise<void> {
  if (!validate()) return;
  saving.value = true;
  try {
    if (editingId.value === null) {
      await deviceGroupsApi.create({
        code: form.code.trim(),
        name: form.name.trim(),
        description: form.description.trim() || null,
      });
    } else {
      // Send only the fields the user changed; the backend applies exactly
      // the provided fields and rejects nothing else.
      const body: DeviceGroupUpdateBody = {};
      const code = form.code.trim();
      const name = form.name.trim();
      const description = form.description.trim() || null;
      if (code !== original.code) body.code = code;
      if (name !== original.name) body.name = name;
      if (description !== original.description) body.description = description;
      if (Object.keys(body).length > 0) {
        await deviceGroupsApi.update(editingId.value, body);
      }
    }
    dialogOpen.value = false;
    await loadGroups();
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

async function requestDelete(group: DeviceGroup): Promise<void> {
  const confirmed = await confirmDestructive(
    `确定删除设备分组「${group.name}」？分组成员关系会一并移除。`,
    "删除设备分组",
    { confirmButtonText: "删除", cancelButtonText: "取消" },
  );
  if (!confirmed) return;
  deletingId.value = group.id;
  groupActionError.value = "";
  try {
    await deviceGroupsApi.remove(group.id);
    if (selectedId.value === group.id) {
      selectedId.value = null;
      members.value = [];
      membersError.value = "";
      memberActionError.value = "";
    }
    await loadGroups();
  } catch (reason) {
    groupActionError.value = `删除失败：${errorMessage(reason)}`;
  } finally {
    deletingId.value = null;
  }
}

async function openAddMember(): Promise<void> {
  if (selectedId.value === null) return;
  addOpen.value = true;
  addDeviceId.value = null;
  addError.value = "";
  addDevicesError.value = "";
  addDevicesLoading.value = true;
  addDevicesController?.abort();
  const controller = new AbortController();
  addDevicesController = controller;
  try {
    const items = await devicesApi.list({}, controller.signal);
    if (controller.signal.aborted) return;
    addDevices.value = items;
  } catch (reason) {
    if (isAbortError(reason) || controller.signal.aborted) return;
    addDevicesError.value = `设备列表加载失败：${errorMessage(reason)}`;
  } finally {
    if (addDevicesController === controller) {
      addDevicesLoading.value = false;
    }
  }
}

async function saveMember(): Promise<void> {
  const groupId = selectedId.value;
  if (groupId === null || addDeviceId.value === null) return;
  addSaving.value = true;
  addError.value = "";
  try {
    await deviceGroupsApi.addMember(groupId, addDeviceId.value);
    addOpen.value = false;
    if (selectedId.value === groupId) await loadMembers(groupId);
  } catch (reason) {
    addError.value = `添加失败：${errorMessage(reason)}`;
  } finally {
    addSaving.value = false;
  }
}

async function removeMember(device: Device): Promise<void> {
  const groupId = selectedId.value;
  if (groupId === null) return;
  const confirmed = await confirmDestructive(
    `确定将设备「${device.name}」移出该分组？`,
    "移除分组成员",
    { confirmButtonText: "移除", cancelButtonText: "取消" },
  );
  if (!confirmed) return;
  memberActionError.value = "";
  try {
    await deviceGroupsApi.removeMember(groupId, device.id);
    if (selectedId.value === groupId) await loadMembers(groupId);
  } catch (reason) {
    memberActionError.value = `移除失败：${errorMessage(reason)}`;
  }
}

onMounted(loadGroups);

onUnmounted(() => {
  listController?.abort();
  countsController?.abort();
  membersController?.abort();
  addDevicesController?.abort();
});
</script>

<style scoped>
.group-page {
  display: flex;
  flex-direction: column;
  gap: var(--page-gap);
}

.action-banner {
  padding: 9px 14px;
  margin: 0;
  border: 1px solid color-mix(in srgb, var(--red) 30%, var(--line));
  border-radius: var(--radius);
  background: color-mix(in srgb, var(--red) 6%, var(--card));
  color: var(--red);
  font-size: var(--text-sm);
}

.surface-title {
  color: var(--ink);
  font-size: var(--text-base);
  font-weight: 650;
}

.toolbar-count {
  margin-left: auto;
  color: var(--muted);
  font-size: var(--text-xs);
  white-space: nowrap;
}

.members-add {
  margin-left: auto;
}

.table-error,
.table-state {
  margin: 0;
  padding: 14px 17px;
  color: var(--muted);
  font-size: var(--text-sm);
  line-height: 1.5;
}

.table-error {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  color: var(--red);
}

.table-retry {
  padding: 2px 9px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--card);
  color: var(--ink);
  font-size: var(--text-xs);
}

.table-retry:hover {
  border-color: var(--blue);
  color: var(--blue);
}

.table-scroll {
  overflow-x: auto;
}

.group-table {
  min-width: 720px;
}

.member-table {
  min-width: 620px;
}

.group-table tbody tr.is-selected td {
  background: color-mix(in srgb, var(--blue) 5%, var(--card));
}

.group-code,
.member-code {
  color: var(--muted);
  font-size: var(--text-xs);
}

.group-name,
.member-name {
  color: var(--ink);
  font-weight: 550;
}

.group-desc {
  max-width: 260px;
  overflow: hidden;
  text-overflow: ellipsis;
}

.count-value {
  color: var(--ink);
  font-size: var(--text-sm);
}

.actions-cell {
  text-align: right;
  white-space: nowrap;
}

.actions-cell .app-button + .app-button {
  margin-left: 6px;
}

.action-error {
  padding: 9px 17px;
  margin: 0;
  border-top: 1px solid var(--line-soft);
  color: var(--red);
  font-size: var(--text-sm);
}

.form-error {
  margin: 4px 0 0;
  color: var(--red);
  font-size: var(--text-sm);
}

.field-error {
  margin: 2px 0 0;
  color: var(--red);
  font-size: var(--text-xs);
}

.field-hint {
  margin: 2px 0 0;
  color: var(--muted);
  font-size: var(--text-xs);
}

.dialog-hint {
  margin: 0 0 12px;
  color: var(--muted);
  font-size: var(--text-sm);
}

.full-width {
  width: 100%;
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

@media (max-width: 760px) {
  .toolbar-count,
  .members-add {
    margin-left: 0;
  }
}
</style>
