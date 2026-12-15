<template>
  <div class="edge-page">
    <PageHeader
      title="边缘"
      description="注册边缘节点、分发驱动实例，并查看节点状态、任务与日志。节点令牌仅在创建或轮换时显示一次。"
    >
      <template #actions>
        <el-button
          v-if="auth.can('edge.node.write')"
          type="primary"
          data-testid="edge-create-open"
          @click="openCreate"
        >
          新建节点
        </el-button>
      </template>
    </PageHeader>

    <p v-if="actionMessage" class="banner is-success" role="status">
      {{ actionMessage }}
    </p>
    <p v-if="actionError" class="banner" role="alert">
      {{ actionError }}
    </p>

    <ListSurface>
      <template #toolbar>
        <SearchInput
          v-model="query"
          class="toolbar-search"
          placeholder="搜索编码或名称"
          aria-label="搜索边缘节点"
          data-testid="edge-search"
        />
        <el-select
          v-model="statusFilter"
          class="toolbar-select"
          aria-label="状态筛选"
          data-testid="edge-status-filter"
        >
          <el-option label="全部状态" value="" />
          <el-option label="在线" value="online" />
          <el-option label="离线" value="offline" />
          <el-option label="维护中" value="maintenance" />
        </el-select>
        <AppButton
          type="button"
          data-testid="edge-refresh"
          :disabled="loading"
          @click="load"
          size="sm"
        >
          刷新
        </AppButton>
      </template>

      <p v-if="loading" class="state-note" role="status">正在加载边缘节点…</p>
      <p v-else-if="error" class="state-error" role="alert">
        {{ error }}
        <AppButton type="button" @click="load" size="sm">重试</AppButton>
      </p>
      <div v-else-if="nodes.length === 0" class="surface-empty">
        <EmptyState
          :title="
            statusFilter || query.trim()
              ? '该筛选条件下暂无边缘节点'
              : '暂无边缘节点'
          "
          :description="
            statusFilter || query.trim()
              ? '换一个关键词或状态。'
              : auth.can('edge.node.write')
                ? '点击“新建节点”开始接入。'
                : '边缘节点接入后会显示在这里。'
          "
        />
      </div>
      <div v-else class="table-scroll">
        <table class="data-table node-table">
          <caption class="sr-only">边缘节点列表</caption>
          <thead>
            <tr>
              <th scope="col">编码</th>
              <th scope="col">名称</th>
              <th scope="col">站点</th>
              <th scope="col">状态</th>
              <th scope="col">版本</th>
              <th scope="col">最后在线</th>
              <th scope="col">实例数</th>
              <th scope="col">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="node in nodes" :key="node.id" data-testid="edge-node-row">
              <td class="mono node-code">{{ node.code }}</td>
              <td class="node-name">
                <RouterLink class="node-link" :to="`/edge/${node.id}`">
                  {{ node.name }}
                </RouterLink>
              </td>
              <td class="muted">{{ siteLabel(node.site_id) }}</td>
              <td>
                <StatusText :label="statusLabel(node.status)" :tone="statusTone(node.status)" />
              </td>
              <td class="muted mono">{{ node.version || "—" }}</td>
              <td class="muted">{{ formatTime(node.last_seen_at) }}</td>
              <td class="muted">{{ node.instance_count }}</td>
              <td class="actions-cell">
                <AppButton
                  :to="`/edge/${node.id}`"
                  :aria-label="`查看节点 ${node.name}`"
                  size="sm"
                >
                  查看
                </AppButton>
                <AppButton
                  v-if="auth.can('edge.node.write') && node.instance_count === 0"
                  type="button"
                  :disabled="deletingId !== null"
                  :aria-label="`删除节点 ${node.name}`"
                  data-testid="edge-row-delete"
                  @click="removeNode(node)"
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

    <PaginationBar
      v-if="!loading && !error && total > 0"
      :page="page"
      :page-size="pageSize"
      :total="total"
      unit="个节点"
      @update:page="changePage"
      @update:page-size="changePageSize"
    />

    <el-dialog
      v-model="createOpen"
      title="新建边缘节点"
      width="560px"
      :close-on-click-modal="false"
      data-testid="edge-create-dialog"
      @closed="resetCreate"
    >
      <div class="node-form">
        <p v-if="formError" class="form-error" role="alert">
          {{ formError }}
        </p>
        <label class="field">
          <span class="field-label">编码</span>
          <el-input
            v-model="formCode"
            maxlength="64"
            placeholder="例如 edge-gw-01"
            data-testid="edge-code"
          />
        </label>
        <label class="field">
          <span class="field-label">名称</span>
          <el-input
            v-model="formName"
            maxlength="128"
            placeholder="例如 车间边缘网关"
            data-testid="edge-name"
          />
        </label>
        <label class="field">
          <span class="field-label">站点（可选）</span>
          <el-select
            v-model="formSiteId"
            clearable
            filterable
            placeholder="不绑定站点"
            data-testid="edge-site"
          >
            <el-option
              v-for="site in sites"
              :key="site.id"
              :label="site.name"
              :value="site.id"
            />
          </el-select>
        </label>
        <p class="field-hint">
          创建后会显示一次节点令牌，请立即保存并配置到边缘代理；令牌不会在列表中再次出现。
        </p>
      </div>
      <template #footer>
        <el-button :disabled="saving" @click="createOpen = false">
          取消
        </el-button>
        <el-button
          type="primary"
          :loading="saving"
          data-testid="edge-save"
          @click="saveNode"
        >
          创建
        </el-button>
      </template>
    </el-dialog>

    <NodeTokenDialog
      v-model="tokenOpen"
      :token="createdToken"
      :node-code="createdNodeCode"
      @closed="discardToken"
    />
  </div>
</template>

<script setup lang="ts">
import { AppButton, SearchInput } from "../../components/ui";
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import ListSurface from "../../components/common/ListSurface.vue";
import EmptyState from "../../components/common/EmptyState.vue";
import StatusText from "../../components/common/StatusText.vue";
import PageHeader from "../../components/common/PageHeader.vue";
import PaginationBar from "../../components/common/PaginationBar.vue";
import NodeTokenDialog from "./components/NodeTokenDialog.vue";
import { confirmDestructive } from "../../components/common/confirmAction";
import { edgeNodeDeleteMessage } from "./nodeDelete";
import { useAuthStore } from "../../stores/auth";
import { edgeApi, type EdgeNode, type EdgeNodeStatus } from "../../api/edge";
import { sitesApi, type Site } from "../../api/d3";
import {
  apiErrorStatus,
  errorMessage,
  isAbortError,
} from "../../api/errors";

type StatusTone = "online" | "offline" | "warning" | "error" | "neutral";

const CODE_RE = /^[A-Za-z0-9_.-]+$/;

const nodes = ref<EdgeNode[]>([]);
const total = ref(0);
const page = ref(1);
const pageSize = ref(20);
const auth = useAuthStore();
const query = ref("");
const statusFilter = ref<"" | EdgeNodeStatus>("");
const loading = ref(false);
const error = ref("");
const actionMessage = ref("");
const actionError = ref("");

const sites = ref<Site[]>([]);

const createOpen = ref(false);
const formCode = ref("");
const formName = ref("");
const formSiteId = ref<number | null>(null);
const formError = ref("");
const saving = ref(false);
const deletingId = ref<number | null>(null);

const tokenOpen = ref(false);
const createdToken = ref("");
const createdNodeCode = ref("");

let listController: AbortController | null = null;
let sitesController: AbortController | null = null;
let searchTimer: ReturnType<typeof setTimeout> | undefined;

const siteNames = computed(
  () => new Map(sites.value.map((site) => [site.id, site.name])),
);

function siteLabel(siteId: number | null): string {
  if (siteId === null) return "—";
  return siteNames.value.get(siteId) ?? `#${siteId}`;
}

function statusLabel(status: string): string {
  switch (status) {
    case "online":
      return "在线";
    case "offline":
      return "离线";
    case "maintenance":
      return "维护中";
    default:
      return status || "未知";
  }
}

function statusTone(status: string): StatusTone {
  switch (status) {
    case "online":
      return "online";
    case "offline":
      return "offline";
    case "maintenance":
      return "warning";
    default:
      return "neutral";
  }
}

function formatTime(raw: string | null): string {
  if (!raw) return "从未上线";
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/.test(raw);
  const date = new Date(hasZone ? raw : `${raw}Z`);
  if (Number.isNaN(date.getTime())) return raw;
  return date.toLocaleString("zh-CN", { hour12: false });
}

async function load(): Promise<void> {
  listController?.abort();
  const controller = new AbortController();
  listController = controller;
  loading.value = true;
  error.value = "";
  try {
    const result = await edgeApi.list(
      {
        q: query.value.trim() || undefined,
        status: statusFilter.value || undefined,
        page: page.value,
        limit: pageSize.value,
      },
      controller.signal,
    );
    if (controller.signal.aborted || listController !== controller) return;
    nodes.value = result.items;
    total.value = result.total;
  } catch (reason) {
    if (isAbortError(reason) || controller.signal.aborted) return;
    error.value = `边缘节点加载失败：${errorMessage(reason)}`;
  } finally {
    if (listController === controller) loading.value = false;
  }
}

async function loadSites(): Promise<void> {
  sitesController?.abort();
  const controller = new AbortController();
  sitesController = controller;
  try {
    const items = await sitesApi.list(controller.signal);
    if (controller.signal.aborted || sitesController !== controller) return;
    sites.value = items;
  } catch (reason) {
    // Sites only label the table and populate the optional select; a failure
    // leaves the `#id` fallback instead of failing the page.
    if (isAbortError(reason) || controller.signal.aborted) return;
  }
}

function changePage(value: number): void {
  page.value = value;
  void load();
}

function changePageSize(value: number): void {
  pageSize.value = value;
  page.value = 1;
  void load();
}

watch(query, () => {
  if (searchTimer) clearTimeout(searchTimer);
  searchTimer = setTimeout(() => {
    page.value = 1;
    void load();
  }, 250);
});

watch(statusFilter, () => {
  page.value = 1;
  void load();
});

function openCreate(): void {
  resetCreate();
  createOpen.value = true;
}

function resetCreate(): void {
  formCode.value = "";
  formName.value = "";
  formSiteId.value = null;
  formError.value = "";
  saving.value = false;
}

async function saveNode(): Promise<void> {
  formError.value = "";
  const code = formCode.value.trim();
  const name = formName.value.trim();
  if (!code) {
    formError.value = "请输入节点编码";
    return;
  }
  if (code.length > 64 || !CODE_RE.test(code)) {
    formError.value = "编码必须为 1-64 位字母、数字、下划线、点或短横线";
    return;
  }
  if (!name) {
    formError.value = "请输入节点名称";
    return;
  }
  saving.value = true;
  actionError.value = "";
  try {
    const result = await edgeApi.create({
      code,
      name,
      site_id: formSiteId.value,
    });
    createOpen.value = false;
    createdNodeCode.value = result.node.code;
    createdToken.value = result.token;
    tokenOpen.value = true;
    actionMessage.value = `节点「${result.node.name}」已创建`;
    page.value = 1;
    await load();
  } catch (reason) {
    formError.value = errorMessage(reason);
  } finally {
    saving.value = false;
  }
}

function discardToken(): void {
  createdToken.value = "";
  createdNodeCode.value = "";
}

async function removeNode(node: EdgeNode): Promise<void> {
  if (deletingId.value !== null) return;
  const confirmed = await confirmDestructive(
    edgeNodeDeleteMessage(node),
    "删除边缘节点",
    { confirmButtonText: "删除", cancelButtonText: "取消" },
  );
  if (!confirmed) return;
  deletingId.value = node.id;
  actionError.value = "";
  try {
    await edgeApi.remove(node.id);
    actionMessage.value = `节点「${node.name}」已删除`;
    if (nodes.value.length === 1 && page.value > 1) page.value -= 1;
    await load();
  } catch (reason) {
    // The server refuses (409) while instances are still assigned; show its
    // message because it names the concrete reason.
    actionError.value =
      apiErrorStatus(reason) === 409
        ? errorMessage(reason)
        : `删除节点失败：${errorMessage(reason)}`;
  } finally {
    deletingId.value = null;
  }
}

onMounted(() => {
  void load();
  void loadSites();
});

onBeforeUnmount(() => {
  listController?.abort();
  sitesController?.abort();
  if (searchTimer) clearTimeout(searchTimer);
});
</script>

<style scoped>
.edge-page {
  display: flex;
  flex-direction: column;
  gap: var(--page-gap);
}

.toolbar-search {
  width: 240px;
}

.toolbar-select {
  width: 140px;
}

.toolbar-count {
  color: var(--muted);
  font-size: var(--text-xs);
  white-space: nowrap;
}

.push-right {
  margin-left: auto;
}

.banner {
  margin: 0;
  padding: 9px 12px;
  border: 1px solid color-mix(in srgb, var(--red) 30%, var(--line));
  border-radius: var(--radius);
  background: color-mix(in srgb, var(--red) 6%, var(--card));
  color: var(--red);
  font-size: var(--text-sm);
}

.banner.is-success {
  border-color: color-mix(in srgb, var(--green) 30%, var(--line));
  background: color-mix(in srgb, var(--green) 6%, var(--card));
  color: var(--green);
}

.surface-empty {
  padding: 6px 14px;
}

.state-note {
  margin: 0;
  padding: 14px;
  color: var(--muted);
  font-size: var(--text-sm);
}

.state-error {
  margin: 0;
  padding: 14px;
  color: var(--red);
  font-size: var(--text-sm);
}

.table-scroll {
  overflow-x: auto;
}

.node-table {
  min-width: 860px;
}

.node-code {
  color: var(--muted);
}

.node-name {
  color: var(--ink);
  font-weight: 600;
}

.node-link {
  color: var(--ink);
}

.node-link:hover {
  color: var(--blue);
}

.actions-cell {
  text-align: right;
  white-space: nowrap;
}

.actions-cell .app-button + .app-button {
  margin-left: 6px;
}

.node-form {
  display: grid;
  gap: 11px;
}

.field {
  display: grid;
  gap: 6px;
}

.field-label {
  color: var(--muted);
  font-size: var(--text-xs);
  font-weight: 600;
}

.field-hint {
  margin: 0;
  color: var(--muted);
  font-size: var(--text-xs);
  line-height: 1.55;
}

.form-error {
  margin: 0;
  color: var(--red);
  font-size: var(--text-sm);
  line-height: 1.5;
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
  .toolbar-search {
    width: 100%;
  }

  .push-right {
    margin-left: 0;
  }
}

.state-error .app-button { margin-left: 8px; }
</style>
