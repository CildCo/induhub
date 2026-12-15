<template>
  <div class="edge-detail" data-testid="edge-detail">
    <DetailHeader
      :title="node?.name || '边缘节点'"
      :subtitle="headerDescription"
      back-to="/edge"
      back-label="返回边缘列表"
    >
      <template v-if="node" #status>
        <StatusText
          :label="statusLabel(node.status)"
          :tone="statusTone(node.status)"
        />
      </template>
      <template v-if="auth.can('edge.node.write')" #actions>
        <AppButton
          type="button"
          :disabled="!node || deleting"
          data-testid="edge-edit-open"
          @click="openEdit"
          size="md"
        >
          编辑
        </AppButton>
        <AppButton
          type="button"
          :disabled="!node || deleting"
          data-testid="edge-delete-open"
          @click="removeNode"
          variant="danger" size="md"
        >
          {{ deleting ? "删除中…" : "删除" }}
        </AppButton>
      </template>
    </DetailHeader>

    <p v-if="actionMessage" class="banner is-success" role="status">
      {{ actionMessage }}
    </p>
    <p v-if="actionError" class="banner" role="alert">{{ actionError }}</p>

    <div v-if="notFound" class="state-surface">
      <EmptyState
        title="节点不存在"
        description="没有找到这个边缘节点，它可能已被删除。"
        icon="alert"
      >
        <RouterLink class="back-link" to="/edge">返回边缘列表</RouterLink>
      </EmptyState>
    </div>
    <p v-else-if="nodeLoading && !node" class="state-note" role="status">
      正在加载节点…
    </p>
    <p v-else-if="nodeError && !node" class="state-error" role="alert">
      {{ nodeError }}
      <AppButton type="button" @click="loadNode" size="md">重试</AppButton>
    </p>

    <template v-else-if="node">
      <DetailTabs
        v-model="activeTab"
        :items="tabItems"
        aria-label="边缘节点详情分区"
        data-testid="edge-tabs"
      />

      <!-- 概览 ------------------------------------------------------------ -->
      <div
        v-show="activeTab === 'overview'"
        id="edge-panel-overview"
        class="tab-panel"
        role="tabpanel"
        aria-label="概览"
        tabindex="0"
      >
        <section class="flat-surface" aria-labelledby="edge-status-title">
          <header class="surface-head">
            <div class="surface-head-text">
              <h2 id="edge-status-title" class="surface-title">节点状态</h2>
              <span class="surface-meta">
                版本 {{ node.version || "未知" }} · 期望修订 #{{ node.desired_revision }}
              </span>
            </div>
          </header>
          <div class="panel-body">
            <dl class="meta-list">
              <div class="meta-item">
                <dt>状态</dt>
                <dd>
                  <StatusText
                    :label="statusLabel(node.status)"
                    :tone="statusTone(node.status)"
                  />
                </dd>
              </div>
              <div class="meta-item">
                <dt>最后在线</dt>
                <dd>{{ formatTime(node.last_seen_at) }}</dd>
              </div>
              <div class="meta-item">
                <dt>期望修订</dt>
                <dd class="mono">#{{ node.desired_revision }}</dd>
              </div>
              <div class="meta-item">
                <dt>已分配实例</dt>
                <dd>{{ node.instance_count }}</dd>
              </div>
              <div class="meta-item">
                <dt>维护模式</dt>
                <dd>
                  <el-switch
                    v-if="auth.can('edge.node.write')"
                    :model-value="node.maintenance_mode"
                    :loading="maintenancePending"
                    :disabled="maintenancePending"
                    aria-label="维护模式"
                    data-testid="edge-maintenance-toggle"
                    @change="onMaintenanceChange"
                  />
                  <span v-else class="muted" data-testid="edge-maintenance-state">
                    {{ node.maintenance_mode ? "已开启" : "未开启" }}
                  </span>
                </dd>
              </div>
            </dl>
            <div
              v-if="auth.can('edge.node.write')"
              class="card-actions-inline"
            >
              <AppButton
                type="button"
                :disabled="rotating"
                data-testid="edge-rotate-token"
                @click="rotateToken"
                size="md"
              >
                {{ rotating ? "轮换中…" : "轮换令牌" }}
              </AppButton>
            </div>
            <p class="surface-note">
              维护模式优先于在线状态展示；轮换令牌会使旧令牌立即失效。
            </p>
          </div>
        </section>

        <section
          class="flat-surface"
          data-testid="edge-capabilities-card"
          aria-labelledby="edge-capabilities-title"
        >
          <header class="surface-head">
            <div class="surface-head-text">
              <h2 id="edge-capabilities-title" class="surface-title">能力</h2>
              <span class="surface-meta">{{ capabilityEntries.length }} 项</span>
            </div>
          </header>
          <div v-if="!nodeLoading && capabilityEntries.length === 0" class="surface-empty">
            <EmptyState title="代理尚未上报能力" />
          </div>
          <ul v-else class="capability-list" data-testid="edge-capabilities">
            <li
              v-for="[key, value] in capabilityEntries"
              :key="key"
              class="capability-item"
            >
              <span class="capability-key mono">{{ key }}</span>
              <span class="capability-value">{{ formatCapability(value) }}</span>
            </li>
          </ul>
        </section>

        <section class="flat-surface" aria-labelledby="edge-metrics-title">
          <header class="surface-head">
            <div class="surface-head-text">
              <h2 id="edge-metrics-title" class="surface-title">资源指标</h2>
              <span class="surface-meta">最近 24 小时</span>
            </div>
            <div class="surface-actions">
              <AppButton
                type="button"
                :disabled="metricsLoading"
                @click="loadMetrics"
                size="md"
              >
                刷新指标
              </AppButton>
            </div>
          </header>

          <p v-if="metricsLoading && !latestMetric" class="state-note" role="status">
            正在加载指标…
          </p>
          <p v-else-if="metricsError" class="state-error" role="alert">
            {{ metricsError }}
            <AppButton type="button" @click="loadMetrics" size="md">重试</AppButton>
          </p>
          <div v-else-if="!latestMetric" class="surface-empty">
            <EmptyState
              title="暂无指标上报"
              description="边缘代理心跳后会写入 CPU、内存、存储和温度。"
            />
          </div>
          <div v-else class="metrics-body">
            <div class="metric-grid">
              <div
                v-for="bar in metricBars"
                :key="bar.label"
                class="metric"
                data-testid="edge-metric"
              >
                <div class="metric-head">
                  <span class="metric-label">{{ bar.label }}</span>
                  <span class="metric-value mono">{{ bar.display }}</span>
                </div>
                <div class="metric-track" aria-hidden="true">
                  <span
                    class="metric-fill"
                    :class="{ 'is-missing': bar.value === null }"
                    :style="{ width: `${bar.width}%` }"
                  />
                </div>
              </div>
              <div class="metric">
                <div class="metric-head">
                  <span class="metric-label">磁盘可用</span>
                  <span class="metric-value mono">{{ diskFreeLabel }}</span>
                </div>
              </div>
            </div>
            <p class="metric-time">
              最近采集：{{ formatTime(latestMetric.time) }}
            </p>
          </div>
        </section>
      </div>

      <!-- 实例 ------------------------------------------------------------ -->
      <div
        v-show="activeTab === 'instances'"
        id="edge-panel-instances"
        class="tab-panel"
        role="tabpanel"
        aria-label="实例"
        tabindex="0"
      >
        <section class="flat-surface" aria-labelledby="edge-instances-title">
          <header class="surface-head">
            <div class="surface-head-text">
              <h2 id="edge-instances-title" class="surface-title">已分配实例</h2>
              <span class="surface-meta">{{ assignedInstances.length }} 个</span>
            </div>
            <div class="surface-actions">
              <AppButton
                v-if="auth.can('edge.node.write')"
                type="button"
                data-testid="edge-assign-open"
                @click="assignOpen = true"
                variant="primary" size="md"
              >
                分配实例
              </AppButton>
              <AppButton
                type="button"
                :disabled="instancesLoading"
                @click="loadInstances"
                size="md"
              >
                刷新
              </AppButton>
            </div>
          </header>

          <p v-if="instancesLoading && instances.length === 0" class="state-note" role="status">
            正在加载实例…
          </p>
          <p v-else-if="instancesError" class="state-error" role="alert">
            {{ instancesError }}
            <AppButton type="button" @click="loadInstances" size="md">重试</AppButton>
          </p>
          <div v-else-if="assignedInstances.length === 0" class="surface-empty">
            <EmptyState title="该节点还没有分配驱动实例" description="在“连接”页创建实例后分配到这里。" />
          </div>
          <div v-else class="table-scroll">
            <table class="data-table instance-table">
              <caption class="sr-only">节点已分配的驱动实例</caption>
              <thead>
                <tr>
                  <th scope="col">名称</th>
                  <th scope="col">ID</th>
                  <th scope="col">状态</th>
                  <th scope="col">操作</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="instance in assignedInstances"
                  :key="instance.id"
                  data-testid="edge-instance-row"
                >
                  <td class="instance-name">{{ instance.name }}</td>
                  <td class="muted mono">#{{ instance.id }}</td>
                  <td>
                    <StatusPill
                      :label="instanceStatusLabel(instance.status)"
                      :tone="instanceStatusTone(instance.status)"
                    />
                  </td>
                  <td class="actions-cell">
                    <template v-if="auth.can('edge.task.write')">
                      <AppButton
                        type="button"
                        :disabled="actionPending !== null"
                        @click="runTask(instance, 'start')"
                        size="sm"
                      >
                        启动
                      </AppButton>
                      <AppButton
                        type="button"
                        :disabled="actionPending !== null"
                        @click="runTask(instance, 'stop')"
                        size="sm"
                      >
                        停止
                      </AppButton>
                      <AppButton
                        type="button"
                        :disabled="actionPending !== null"
                        @click="runTask(instance, 'restart')"
                        size="sm"
                      >
                        重启
                      </AppButton>
                      <AppButton
                        type="button"
                        :disabled="actionPending !== null"
                        @click="runTask(instance, 'upgrade')"
                        size="sm"
                      >
                        升级
                      </AppButton>
                    </template>
                    <AppButton
                      v-if="auth.can('edge.node.write')"
                      type="button"
                      :disabled="actionPending !== null"
                      @click="unassign(instance)"
                      variant="danger" size="sm"
                    >
                      解绑
                    </AppButton>
                    <span
                      v-if="!auth.can('edge.task.write') && !auth.can('edge.node.write')"
                      class="muted"
                      >—</span
                    >
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <p class="surface-note">
            启动、停止、重启和升级会生成任务，由边缘代理执行并回报进度；解绑会生成移除任务。
          </p>
        </section>
      </div>

      <!-- 任务 ------------------------------------------------------------ -->
      <div
        v-show="activeTab === 'tasks'"
        id="edge-panel-tasks"
        class="tab-panel"
        role="tabpanel"
        aria-label="任务"
        tabindex="0"
      >
        <section class="flat-surface" aria-labelledby="edge-tasks-title">
          <header class="surface-head">
            <div class="surface-head-text">
              <h2 id="edge-tasks-title" class="surface-title">任务记录</h2>
              <span class="surface-meta">共 {{ tasksTotal }} 条</span>
            </div>
            <div class="surface-actions">
              <AppButton
                type="button"
                :disabled="tasksLoading"
                data-testid="edge-tasks-refresh"
                @click="loadTasks"
                size="md"
              >
                刷新
              </AppButton>
            </div>
          </header>

          <TaskTable
            :tasks="tasks"
            :loading="tasksLoading"
            :error="tasksError"
            :instance-names="instanceNames"
            @retry="loadTasks"
          />
        </section>

        <PaginationBar
          v-if="!tasksLoading && !tasksError && tasksTotal > 0"
          :page="tasksPage"
          :page-size="tasksLimit"
          :total="tasksTotal"
          unit="条任务"
          @update:page="changeTasksPage"
          @update:page-size="changeTasksPageSize"
        />
      </div>

      <!-- 日志 ------------------------------------------------------------ -->
      <div
        v-show="activeTab === 'logs'"
        id="edge-panel-logs"
        class="tab-panel"
        role="tabpanel"
        aria-label="日志"
        tabindex="0"
      >
        <section class="flat-surface" aria-labelledby="edge-logs-title">
          <header class="surface-head">
            <div class="surface-head-text">
              <h2 id="edge-logs-title" class="surface-title">节点日志</h2>
              <span class="surface-meta">最近 500 行</span>
            </div>
            <div class="surface-actions">
              <el-select
                v-model="logInstanceId"
                class="toolbar-select"
                aria-label="日志实例筛选"
                data-testid="edge-log-filter"
                @change="onLogFilterChange"
              >
                <el-option label="全部实例" :value="null" />
                <el-option
                  v-for="instance in assignedInstances"
                  :key="instance.id"
                  :label="`${instance.name} (#${instance.id})`"
                  :value="instance.id"
                />
              </el-select>
              <AppButton
                type="button"
                :disabled="logsLoading"
                data-testid="edge-logs-refresh"
                @click="loadLogs"
                size="md"
              >
                刷新
              </AppButton>
            </div>
          </header>

          <LogViewer
            :logs="logs"
            :loading="logsLoading"
            :error="logsError"
            :instance-names="instanceNames"
            :empty-text="
              logInstanceId !== null
                ? '该实例暂无日志'
                : '该节点暂无日志。边缘代理上报日志后会显示在这里。'
            "
            @retry="loadLogs"
          />
        </section>
      </div>
    </template>

    <el-dialog
      v-model="editOpen"
      title="编辑边缘节点"
      width="560px"
      :close-on-click-modal="false"
      data-testid="edge-edit-dialog"
    >
      <div class="node-form">
        <p class="dialog-hint">
          节点编码：<strong class="mono">{{ node?.code }}</strong>
        </p>
        <p v-if="editError" class="form-error" role="alert">
          {{ editError }}
        </p>
        <label class="field">
          <span class="field-label">名称</span>
          <el-input
            v-model="editName"
            maxlength="128"
            placeholder="例如 车间边缘网关"
            data-testid="edge-edit-name"
            @input="editError = ''"
          />
        </label>
        <label class="field">
          <span class="field-label">站点（可选）</span>
          <el-select
            v-model="editSiteId"
            clearable
            filterable
            placeholder="不绑定站点"
            data-testid="edge-edit-site"
            @change="editError = ''"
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
          留空表示不绑定站点；修改站点不会迁移已分配的驱动实例。
        </p>
      </div>
      <template #footer>
        <el-button :disabled="editSaving" @click="editOpen = false">
          取消
        </el-button>
        <el-button
          type="primary"
          :loading="editSaving"
          data-testid="edge-edit-save"
          @click="saveEdit"
        >
          保存
        </el-button>
      </template>
    </el-dialog>

    <AssignInstanceDialog
      v-model="assignOpen"
      :node-id="nodeId"
      :node-code="node?.code ?? ''"
      :instances="instances"
      :loading="instancesLoading && instances.length === 0"
      :error="instancesError"
      @assigned="onAssigned"
    />

    <NodeTokenDialog
      v-model="tokenOpen"
      :token="token"
      :node-code="node?.code ?? ''"
      :action="tokenAction"
      @closed="discardToken"
    />
  </div>
</template>

<script setup lang="ts">
import { AppButton } from "../../components/ui";
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import DetailHeader from "../../components/common/DetailHeader.vue";
import DetailTabs from "../../components/common/DetailTabs.vue";
import EmptyState from "../../components/common/EmptyState.vue";
import StatusText from "../../components/common/StatusText.vue";
import StatusPill from "../../components/bento/StatusPill.vue";
import PaginationBar from "../../components/common/PaginationBar.vue";
import { confirmDestructive } from "../../components/common/confirmAction";
import { useAuthStore } from "../../stores/auth";
import AssignInstanceDialog from "./components/AssignInstanceDialog.vue";
import NodeTokenDialog from "./components/NodeTokenDialog.vue";
import TaskTable from "./components/TaskTable.vue";
import LogViewer from "./components/LogViewer.vue";
import { edgeNodeDeleteMessage } from "./nodeDelete";
import {
  edgeApi,
  type EdgeLog,
  type EdgeMetric,
  type EdgeNode,
  type EdgeTask,
  type EdgeTaskAction,
} from "../../api/edge";
import {
  driversApi,
  sitesApi,
  type DriverInstance,
  type Site,
} from "../../api/d3";
import {
  apiErrorStatus,
  errorMessage,
  isAbortError,
} from "../../api/errors";

type StatusTone = "online" | "offline" | "warning" | "error" | "neutral";

const route = useRoute();
const router = useRouter();
const nodeId = Number(route.params.id);
const auth = useAuthStore();

const node = ref<EdgeNode | null>(null);
const nodeLoading = ref(true);
const nodeError = ref("");
const notFound = ref(false);

const sites = ref<Site[]>([]);

const activeTab = ref<string>("overview");

const actionMessage = ref("");
const actionError = ref("");
const maintenancePending = ref(false);
const rotating = ref(false);

const editOpen = ref(false);
const editName = ref("");
const editSiteId = ref<number | null>(null);
const editError = ref("");
const editSaving = ref(false);
const deleting = ref(false);

const tokenOpen = ref(false);
const token = ref("");
const tokenAction = ref<"created" | "rotated">("rotated");

const metrics = ref<EdgeMetric[]>([]);
const metricsLoading = ref(false);
const metricsError = ref("");

const instances = ref<DriverInstance[]>([]);
const instancesLoading = ref(false);
const instancesError = ref("");
const assignOpen = ref(false);
const actionPending = ref<number | null>(null);

const tasks = ref<EdgeTask[]>([]);
const tasksTotal = ref(0);
const tasksPage = ref(1);
const tasksLimit = ref(20);
const tasksLoading = ref(false);
const tasksError = ref("");
const tasksLoaded = ref(false);

const logs = ref<EdgeLog[]>([]);
const logsLoading = ref(false);
const logsError = ref("");
const logsLoaded = ref(false);
const logInstanceId = ref<number | null>(null);

let nodeController: AbortController | null = null;
let sitesController: AbortController | null = null;
let metricsController: AbortController | null = null;
let instancesController: AbortController | null = null;
let tasksController: AbortController | null = null;
let logsController: AbortController | null = null;

const headerDescription = computed(() => {
  if (!node.value) return "";
  const site = siteLabel(node.value.site_id);
  return site ? `${node.value.code} · ${site}` : node.value.code;
});

const assignedInstances = computed(() =>
  instances.value.filter((instance) => instance.edge_node_id === nodeId),
);

const instanceNames = computed<Record<number, string>>(() => {
  const names: Record<number, string> = {};
  for (const instance of instances.value) names[instance.id] = instance.name;
  return names;
});

const tabItems = computed(() => [
  { key: "overview", label: "概览" },
  { key: "instances", label: "实例", count: assignedInstances.value.length },
  { key: "tasks", label: "任务", count: tasksTotal.value || undefined },
  { key: "logs", label: "日志" },
]);

const capabilityEntries = computed<[string, unknown][]>(() =>
  Object.entries(node.value?.capabilities ?? {}),
);

const latestMetric = computed<EdgeMetric | null>(
  () => metrics.value[metrics.value.length - 1] ?? null,
);

interface MetricBar {
  label: string;
  value: number | null;
  display: string;
  width: number;
}

function metricBar(
  label: string,
  value: number | null | undefined,
  suffix: string,
): MetricBar {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return { label, value: null, display: "—", width: 0 };
  }
  return {
    label,
    value,
    display: `${value.toFixed(1)}${suffix}`,
    width: Math.min(100, Math.max(0, value)),
  };
}

const metricBars = computed<MetricBar[]>(() => {
  const metric = latestMetric.value;
  return [
    metricBar("CPU", metric?.cpu, "%"),
    metricBar("内存", metric?.memory, "%"),
    metricBar("存储", metric?.storage, "%"),
    metricBar("温度", metric?.temperature, "°C"),
  ];
});

const diskFreeLabel = computed(() => {
  const bytes = latestMetric.value?.disk_free;
  if (bytes === null || bytes === undefined) return "—";
  const gib = bytes / 1024 ** 3;
  if (gib >= 1) return `${gib.toFixed(1)} GiB`;
  return `${(bytes / 1024 ** 2).toFixed(0)} MiB`;
});

function siteLabel(siteId: number | null): string {
  if (siteId === null) return "";
  const site = sites.value.find((entry) => entry.id === siteId);
  return site ? site.name : `#${siteId}`;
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

function instanceStatusLabel(status: string): string {
  switch (status) {
    case "running":
    case "connected":
      return "运行中";
    case "error":
    case "failed":
      return "异常";
    case "stopped":
    case "inactive":
      return "已停止";
    default:
      return status || "未知";
  }
}

function instanceStatusTone(status: string): StatusTone {
  switch (status) {
    case "running":
    case "connected":
      return "online";
    case "error":
    case "failed":
      return "error";
    case "stopped":
    case "inactive":
      return "offline";
    default:
      return "warning";
  }
}

function formatTime(raw: string | null): string {
  if (!raw) return "从未上线";
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/.test(raw);
  const date = new Date(hasZone ? raw : `${raw}Z`);
  if (Number.isNaN(date.getTime())) return raw;
  return date.toLocaleString("zh-CN", { hour12: false });
}

function formatCapability(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "string") return value;
  if (typeof value === "number" || typeof value === "boolean") {
    return String(value);
  }
  try {
    return JSON.stringify(value);
  } catch {
    return String(value);
  }
}

async function loadNode(): Promise<void> {
  if (!Number.isFinite(nodeId)) {
    notFound.value = true;
    nodeLoading.value = false;
    return;
  }
  nodeController?.abort();
  const controller = new AbortController();
  nodeController = controller;
  nodeLoading.value = true;
  nodeError.value = "";
  notFound.value = false;
  try {
    const data = await edgeApi.get(nodeId, controller.signal);
    if (controller.signal.aborted || nodeController !== controller) return;
    node.value = data;
  } catch (reason) {
    if (isAbortError(reason) || controller.signal.aborted) return;
    if (apiErrorStatus(reason) === 404) {
      notFound.value = true;
    } else {
      nodeError.value = `节点加载失败：${errorMessage(reason)}`;
    }
  } finally {
    if (nodeController === controller) nodeLoading.value = false;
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
    if (isAbortError(reason) || controller.signal.aborted) return;
  }
}

async function loadMetrics(): Promise<void> {
  if (!Number.isFinite(nodeId)) return;
  metricsController?.abort();
  const controller = new AbortController();
  metricsController = controller;
  metricsLoading.value = true;
  metricsError.value = "";
  try {
    const rows = await edgeApi.metrics(nodeId, 24, controller.signal);
    if (controller.signal.aborted || metricsController !== controller) return;
    metrics.value = rows;
  } catch (reason) {
    if (isAbortError(reason) || controller.signal.aborted) return;
    metricsError.value = `指标加载失败：${errorMessage(reason)}`;
  } finally {
    if (metricsController === controller) metricsLoading.value = false;
  }
}

async function loadInstances(): Promise<void> {
  instancesController?.abort();
  const controller = new AbortController();
  instancesController = controller;
  instancesLoading.value = true;
  instancesError.value = "";
  try {
    const items = await driversApi.instances(controller.signal);
    if (controller.signal.aborted || instancesController !== controller) return;
    instances.value = items;
  } catch (reason) {
    if (isAbortError(reason) || controller.signal.aborted) return;
    instancesError.value = `驱动实例加载失败：${errorMessage(reason)}`;
  } finally {
    if (instancesController === controller) instancesLoading.value = false;
  }
}

async function loadTasks(): Promise<void> {
  if (!Number.isFinite(nodeId)) return;
  tasksController?.abort();
  const controller = new AbortController();
  tasksController = controller;
  tasksLoading.value = true;
  tasksError.value = "";
  try {
    const result = await edgeApi.tasks(
      nodeId,
      { page: tasksPage.value, limit: tasksLimit.value },
      controller.signal,
    );
    if (controller.signal.aborted || tasksController !== controller) return;
    tasks.value = result.items;
    tasksTotal.value = result.total;
    tasksLoaded.value = true;
  } catch (reason) {
    if (isAbortError(reason) || controller.signal.aborted) return;
    tasksError.value = `任务加载失败：${errorMessage(reason)}`;
  } finally {
    if (tasksController === controller) tasksLoading.value = false;
  }
}

async function loadLogs(): Promise<void> {
  if (!Number.isFinite(nodeId)) return;
  logsController?.abort();
  const controller = new AbortController();
  logsController = controller;
  logsLoading.value = true;
  logsError.value = "";
  try {
    const rows = await edgeApi.logs(
      nodeId,
      {
        instance_id: logInstanceId.value ?? undefined,
        limit: 500,
      },
      controller.signal,
    );
    if (controller.signal.aborted || logsController !== controller) return;
    logs.value = rows;
    logsLoaded.value = true;
  } catch (reason) {
    if (isAbortError(reason) || controller.signal.aborted) return;
    logsError.value = `日志加载失败：${errorMessage(reason)}`;
  } finally {
    if (logsController === controller) logsLoading.value = false;
  }
}

function changeTasksPage(value: number): void {
  tasksPage.value = value;
  void loadTasks();
}

function changeTasksPageSize(value: number): void {
  tasksLimit.value = value;
  tasksPage.value = 1;
  void loadTasks();
}

function onLogFilterChange(): void {
  logsLoaded.value = false;
  void loadLogs();
}

watch(activeTab, (tab) => {
  if (tab === "tasks" && !tasksLoaded.value) void loadTasks();
  if (tab === "logs" && !logsLoaded.value) void loadLogs();
});

async function onMaintenanceChange(
  value: boolean | string | number,
): Promise<void> {
  if (!node.value || maintenancePending.value) return;
  const enabled = Boolean(value);
  if (enabled) {
    const confirmed = await confirmDestructive(
      `开启节点「${node.value.name}」的维护模式？节点将显示为维护中。`,
      "开启维护模式",
      { confirmButtonText: "开启", cancelButtonText: "取消" },
    );
    if (!confirmed) return;
  }
  maintenancePending.value = true;
  actionError.value = "";
  try {
    const updated = await edgeApi.update(nodeId, {
      maintenance_mode: enabled,
    });
    node.value = updated;
    actionMessage.value = enabled ? "已开启维护模式" : "已关闭维护模式";
  } catch (reason) {
    actionError.value = `维护模式更新失败：${errorMessage(reason)}`;
  } finally {
    maintenancePending.value = false;
  }
}

async function rotateToken(): Promise<void> {
  if (!node.value || rotating.value) return;
  const confirmed = await confirmDestructive(
    `轮换节点「${node.value.name}」的令牌？旧令牌会立即失效，边缘代理需要更新配置。`,
    "轮换节点令牌",
    { confirmButtonText: "轮换", cancelButtonText: "取消" },
  );
  if (!confirmed) return;
  rotating.value = true;
  actionError.value = "";
  try {
    const fresh = await edgeApi.rotateToken(nodeId);
    token.value = fresh;
    tokenAction.value = "rotated";
    tokenOpen.value = true;
    actionMessage.value = "节点令牌已轮换";
  } catch (reason) {
    actionError.value = `令牌轮换失败：${errorMessage(reason)}`;
  } finally {
    rotating.value = false;
  }
}

function discardToken(): void {
  token.value = "";
}

function openEdit(): void {
  if (!node.value) return;
  actionError.value = "";
  editName.value = node.value.name;
  editSiteId.value = node.value.site_id;
  editError.value = "";
  editSaving.value = false;
  editOpen.value = true;
}

async function saveEdit(): Promise<void> {
  if (!node.value || editSaving.value) return;
  editError.value = "";
  const name = editName.value.trim();
  if (!name) {
    editError.value = "请输入节点名称";
    return;
  }
  if (name.length > 128) {
    editError.value = "名称不能超过 128 个字符";
    return;
  }
  editSaving.value = true;
  try {
    const updated = await edgeApi.update(nodeId, {
      name,
      // Element Plus clears a single select to `undefined`; send an explicit
      // null so the backend removes the site binding instead of leaving it.
      site_id: editSiteId.value ?? null,
    });
    node.value = updated;
    actionMessage.value = `节点「${updated.name}」已更新`;
    editOpen.value = false;
  } catch (reason) {
    editError.value = errorMessage(reason);
  } finally {
    editSaving.value = false;
  }
}

async function removeNode(): Promise<void> {
  if (!node.value || deleting.value) return;
  const confirmed = await confirmDestructive(
    edgeNodeDeleteMessage(node.value),
    "删除边缘节点",
    { confirmButtonText: "删除", cancelButtonText: "取消" },
  );
  if (!confirmed) return;
  deleting.value = true;
  actionError.value = "";
  try {
    await edgeApi.remove(nodeId);
    actionMessage.value = `节点「${node.value.name}」已删除`;
    await router.push("/edge");
  } catch (reason) {
    // A node with assigned instances answers 409; the server message is the
    // actionable explanation, so it is shown verbatim.
    actionError.value =
      apiErrorStatus(reason) === 409
        ? errorMessage(reason)
        : `删除节点失败：${errorMessage(reason)}`;
  } finally {
    deleting.value = false;
  }
}

const ACTION_LABELS: Record<EdgeTaskAction, string> = {
  start: "启动",
  stop: "停止",
  restart: "重启",
  upgrade: "升级",
};

async function runTask(
  instance: DriverInstance,
  action: EdgeTaskAction,
): Promise<void> {
  if (!node.value || actionPending.value !== null) return;
  const label = ACTION_LABELS[action];
  const confirmed = await confirmDestructive(
    `向节点「${node.value.name}」下发${label}任务：实例「${instance.name}」？任务由边缘代理执行并回报进度。`,
    `下发${label}任务`,
    { confirmButtonText: label, cancelButtonText: "取消" },
  );
  if (!confirmed) return;
  actionPending.value = instance.id;
  actionError.value = "";
  try {
    await edgeApi.createTask(nodeId, {
      instance_id: instance.id,
      action,
    });
    actionMessage.value = `已下发${label}任务：${instance.name}`;
    await Promise.all([
      loadNode(),
      loadInstances(),
      tasksLoaded.value ? loadTasks() : Promise.resolve(),
    ]);
  } catch (reason) {
    actionError.value = `${label}任务下发失败：${errorMessage(reason)}`;
  } finally {
    actionPending.value = null;
  }
}

async function unassign(instance: DriverInstance): Promise<void> {
  if (!node.value || actionPending.value !== null) return;
  const confirmed = await confirmDestructive(
    `从节点「${node.value.name}」解绑实例「${instance.name}」？将生成移除任务，容器由边缘代理清理。`,
    "解绑实例",
    { confirmButtonText: "解绑", cancelButtonText: "取消" },
  );
  if (!confirmed) return;
  actionPending.value = instance.id;
  actionError.value = "";
  try {
    const updated = await edgeApi.unassignInstance(nodeId, instance.id);
    node.value = updated;
    actionMessage.value = `已解绑实例：${instance.name}`;
    if (logInstanceId.value === instance.id) {
      logInstanceId.value = null;
      if (logsLoaded.value) void loadLogs();
    }
    await Promise.all([
      loadInstances(),
      tasksLoaded.value ? loadTasks() : Promise.resolve(),
    ]);
  } catch (reason) {
    actionError.value = `解绑失败：${errorMessage(reason)}`;
  } finally {
    actionPending.value = null;
  }
}

async function onAssigned(updated: EdgeNode): Promise<void> {
  node.value = updated;
  actionMessage.value = "实例已分配到节点";
  await Promise.all([
    loadInstances(),
    tasksLoaded.value ? loadTasks() : Promise.resolve(),
  ]);
}

onMounted(() => {
  void loadNode();
  void loadSites();
  void loadMetrics();
  void loadInstances();
});

onBeforeUnmount(() => {
  nodeController?.abort();
  sitesController?.abort();
  metricsController?.abort();
  instancesController?.abort();
  tasksController?.abort();
  logsController?.abort();
});
</script>

<style scoped>
.edge-detail {
  display: flex;
  flex-direction: column;
  gap: var(--page-gap);
}

.back-link {
  color: var(--muted);
  font-size: var(--text-sm);
}

.back-link:hover {
  color: var(--blue);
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

.state-surface {
  padding: 4px 16px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--card);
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

.flat-surface {
  overflow: hidden;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--card);
}

.surface-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  padding: 12px 14px;
  border-bottom: 1px solid var(--line-soft);
}

.surface-head-text {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: var(--space-2);
  min-width: 0;
}

.surface-title {
  margin: 0;
  color: var(--ink);
  font-size: var(--text-md);
  font-weight: 600;
}

.surface-meta {
  color: var(--muted);
  font-size: var(--text-xs);
}

.surface-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-left: auto;
}

.surface-note {
  padding: 10px 14px;
  margin: 0;
  border-top: 1px solid var(--line-soft);
  color: var(--muted);
  font-size: var(--text-xs);
  line-height: 1.5;
}

.surface-empty {
  padding: 6px 14px;
}

.panel-body {
  display: grid;
  gap: 12px;
  padding: 14px;
}

.tab-panel {
  display: grid;
  gap: var(--page-gap);
  min-width: 0;
}

.tab-panel:focus-visible {
  outline: 2px solid color-mix(in srgb, var(--blue) 55%, transparent);
  outline-offset: 3px;
  border-radius: var(--radius);
}

.meta-list {
  display: grid;
  gap: 9px;
  margin: 0;
}

.meta-item {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding-bottom: 7px;
  border-bottom: 1px solid var(--line-soft);
}

.meta-item:last-of-type {
  border-bottom: 0;
  padding-bottom: 0;
}

.meta-item dt {
  color: var(--muted);
  font-size: var(--text-xs);
}

.meta-item dd {
  margin: 0;
  color: var(--ink);
  font-size: var(--text-sm);
}

.card-actions-inline {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.node-form {
  display: grid;
  gap: 11px;
}

.dialog-hint {
  margin: 0;
  color: var(--muted);
  font-size: var(--text-sm);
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

.capability-list {
  display: grid;
  padding: 0;
  margin: 0;
  list-style: none;
}

.capability-item {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
  padding: 9px 14px;
  border-bottom: 1px solid var(--line-soft);
  font-size: var(--text-sm);
}

.capability-item:last-child {
  border-bottom: 0;
}

.capability-key {
  color: var(--muted);
  font-size: var(--text-xs);
}

.capability-value {
  min-width: 0;
  color: var(--ink);
  overflow-wrap: anywhere;
}

.metrics-body {
  display: grid;
  gap: 10px;
  padding: 14px;
}

.metric-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 12px;
}

.metric {
  display: grid;
  gap: 6px;
  min-width: 0;
}

.metric-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}

.metric-label {
  color: var(--muted);
  font-size: var(--text-xs);
}

.metric-value {
  color: var(--ink);
  font-size: var(--text-md);
  font-weight: 600;
}

.metric-track {
  height: 6px;
  overflow: hidden;
  border-radius: 999px;
  background: var(--line-soft);
}

.metric-fill {
  display: block;
  height: 100%;
  border-radius: 999px;
  background: var(--blue);
}

.metric-fill.is-missing {
  background: var(--line);
}

.metric-time {
  margin: 0;
  color: var(--muted);
  font-size: var(--text-xs);
}

.table-scroll {
  overflow-x: auto;
}

.instance-table {
  width: 100%;
  min-width: 640px;
}

.instance-name {
  color: var(--ink);
  font-weight: 600;
}

.actions-cell {
  text-align: right;
  white-space: nowrap;
}

.actions-cell .app-button + .app-button {
  margin-left: 6px;
}

.toolbar-select {
  width: 220px;
  max-width: 100%;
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
  .surface-actions {
    margin-left: 0;
  }

  .toolbar-select {
    max-width: 100%;
    width: 100%;
  }
}

.state-error .app-button { margin-left: 8px; }
</style>
