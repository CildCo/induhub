<template>
  <div data-testid="approval-center">
    <PageHeader
      title="审批中心"
      description="危险写入和关键命令由另一名用户复核；通过后在这里执行。"
    />

    <div class="filters">
      <el-select v-model="statusFilter" clearable placeholder="全部状态" style="width: 160px">
        <el-option label="待审批" value="pending" />
        <el-option label="已通过" value="approved" />
        <el-option label="已拒绝" value="rejected" />
        <el-option label="已执行" value="executed" />
        <el-option label="已过期" value="expired" />
      </el-select>
      <el-select v-model="kindFilter" clearable placeholder="全部类型" style="width: 140px">
        <el-option label="点位写入" value="write" />
        <el-option label="设备命令" value="command" />
        <el-option label="采集器部署" value="deploy" />
      </el-select>
      <AppButton size="sm" :loading="loading" @click="load">刷新</AppButton>
    </div>

    <p v-if="message" class="banner is-success" role="status">{{ message }}</p>
    <p v-if="error" class="banner" role="alert">{{ error }}</p>

    <section class="flat-surface">
      <p v-if="loading" class="table-state">正在加载…</p>
      <div v-else class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>类型</th>
              <th>内容</th>
              <th>申请人</th>
              <th>原因</th>
              <th>状态</th>
              <th>过期</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in rows" :key="item.id">
              <td>{{ kindLabel(item.kind) }}</td>
              <td class="mono summary">{{ summary(item) }}</td>
              <td class="muted">{{ item.requested_by ?? "—" }}</td>
              <td class="muted">{{ item.reason || "—" }}</td>
              <td><StatusText :label="statusLabel(item.status)" :tone="statusTone(item.status)" /></td>
              <td class="muted">{{ formatTime(item.expires_at) }}</td>
              <td class="actions-cell">
                <div class="row-actions">
                  <AppButton
                    v-if="item.status === 'pending' && canDecide && item.requested_by !== myId"
                    size="sm"
                    variant="primary"
                    @click="decide(item, true)"
                  >
                    通过
                  </AppButton>
                  <AppButton
                    v-if="item.status === 'pending' && canDecide && item.requested_by !== myId"
                    size="sm"
                    @click="decide(item, false)"
                  >
                    拒绝
                  </AppButton>
                  <AppButton
                    v-if="item.status === 'approved' && canWrite"
                    size="sm"
                    variant="primary"
                    @click="execute(item)"
                  >
                    执行
                  </AppButton>
                  <AppButton
                    v-if="['pending', 'approved'].includes(item.status) && item.requested_by === myId"
                    size="sm"
                    @click="cancel(item)"
                  >
                    取消
                  </AppButton>
                  <span v-if="item.status === 'executed' && resultText(item)" class="muted">
                    {{ resultText(item) }}
                  </span>
                </div>
              </td>
            </tr>
            <tr v-if="rows.length === 0"><td colspan="7" class="muted">暂无审批请求</td></tr>
          </tbody>
        </table>
      </div>
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import PageHeader from "../../components/common/PageHeader.vue";
import StatusText from "../../components/common/StatusText.vue";
import { AppButton } from "../../components/ui";
import { useAuthStore } from "../../stores/auth";
import { errorMessage } from "../../api/errors";
import {
  approvalsApi,
  type ApprovalKind,
  type ApprovalRequest,
  type ApprovalStatus,
} from "../../api/approvals";

const auth = useAuthStore();
const canDecide = computed(() => auth.can("operation.approval.decide"));
const canWrite = computed(
  () =>
    auth.can("driver.driver.write") ||
    auth.can("device.command.write") ||
    canDecide.value,
);
const myId = computed(() => auth.user?.id ?? null);
const rows = ref<ApprovalRequest[]>([]);
const loading = ref(false);
const error = ref("");
const message = ref("");
const statusFilter = ref<ApprovalStatus | "">("");
const kindFilter = ref<ApprovalKind | "">("");

function formatTime(value: string) {
  return new Date(value).toLocaleString();
}
function statusLabel(value: ApprovalStatus) {
  return {
    pending: "待审批",
    approved: "已通过",
    rejected: "已拒绝",
    executed: "已执行",
    cancelled: "已取消",
    expired: "已过期",
  }[value];
}
function statusTone(value: ApprovalStatus) {
  if (value === "approved" || value === "executed") return "online";
  if (value === "pending") return "warning";
  return "neutral";
}
function kindLabel(kind: ApprovalKind) {
  return {
    write: "点位写入",
    command: "设备命令",
    deploy: "采集器部署",
  }[kind];
}

function summary(item: ApprovalRequest) {
  const payload = item.payload || {};
  if (item.kind === "write") {
    return `#${payload.instance_id} / 标签 ${payload.tag_id ?? payload.point_code} = ${String(payload.value)}`;
  }
  if (item.kind === "deploy") {
    return `采集器 #${payload.instance_id} / ${payload.action}`;
  }
  return `设备 #${payload.device_id} / ${payload.service}`;
}
function resultText(item: ApprovalRequest) {
  const result = item.result || {};
  if (result.write_id) return `写入 ${result.write_id}`;
  if (result.command_id) return `命令 ${result.command_id}`;
  return "";
}

async function load() {
  loading.value = true;
  error.value = "";
  try {
    rows.value = await approvalsApi.list({
      status: statusFilter.value || undefined,
      kind: kindFilter.value || undefined,
      limit: 200,
    });
  } catch (err) {
    error.value = errorMessage(err);
  } finally {
    loading.value = false;
  }
}

async function decide(item: ApprovalRequest, approve: boolean) {
  try {
    if (approve) await approvalsApi.approve(item.id);
    else await approvalsApi.reject(item.id, "审批拒绝");
    message.value = approve ? "已通过" : "已拒绝";
    await load();
  } catch (err) {
    error.value = errorMessage(err);
  }
}

async function execute(item: ApprovalRequest) {
  try {
    await approvalsApi.execute(item.id);
    message.value = "已执行";
    await load();
  } catch (err) {
    error.value = errorMessage(err);
  }
}

async function cancel(item: ApprovalRequest) {
  try {
    await approvalsApi.cancel(item.id);
    message.value = "已取消";
    await load();
  } catch (err) {
    error.value = errorMessage(err);
  }
}

onMounted(load);
</script>

<style scoped>
.filters {
  display: flex;
  gap: 8px;
  margin: 16px 0;
  align-items: center;
}
.flat-surface {
  padding: 16px;
  border: 1px solid var(--line);
  border-radius: var(--radius-lg);
  background: var(--card);
}
.table-scroll {
  overflow-x: auto;
}
.data-table {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--text-sm);
}
.data-table th,
.data-table td {
  padding: 10px 12px;
  border-bottom: 1px solid var(--line);
  text-align: left;
}
.data-table th {
  color: var(--muted);
  font-weight: 500;
}
.summary {
  max-width: 260px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.muted {
  color: var(--muted);
}
.banner {
  margin: 0 0 12px;
  padding: 10px 12px;
  border-radius: var(--radius);
  background: var(--surface-muted);
  color: var(--color-danger);
  font-size: var(--text-sm);
}
.banner.is-success {
  color: var(--color-success);
}
</style>
