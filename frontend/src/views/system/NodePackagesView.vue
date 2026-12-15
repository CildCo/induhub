<template>
  <div data-testid="node-packages-page">
    <PageHeader
      title="节点包"
      description="上传离线 Node-RED 节点包，审核并签名后绑定到自定义驱动实例；实例 Pod 启动时会校验签名并加载。包内需包含 node_modules 及其依赖，不能包含符号链接。"
    />

    <p v-if="actionMessage" class="action-banner is-success" role="status">
      {{ actionMessage }}
    </p>
    <p v-if="actionError" class="action-banner" role="alert">{{ actionError }}</p>

    <ListSurface>
      <template #toolbar>
        <span class="toolbar-count">共 {{ packages.length }} 个节点包</span>
        <AppButton type="button" size="sm" :disabled="loading" @click="load">
          刷新
        </AppButton>
        <AppButton
          v-if="canWrite"
          type="button"
          size="sm"
          variant="primary"
          data-testid="node-package-upload"
          :disabled="uploading"
          @click="pickFile"
        >
          {{ uploading ? "上传中…" : "上传节点包" }}
        </AppButton>
        <input
          ref="fileInput"
          type="file"
          accept=".tar.gz,.tgz,application/gzip"
          hidden
          @change="onFile"
        />
      </template>

      <div v-if="loading" class="table-state" role="status">正在加载节点包…</div>
      <p v-else-if="error" class="table-error" role="alert">
        <span>{{ error }}</span>
        <AppButton type="button" size="sm" @click="load">重试</AppButton>
      </p>
      <EmptyState
        v-else-if="packages.length === 0"
        title="暂无节点包"
        description="上传包含 node_modules 的 tar.gz 节点包，审核通过后即可绑定到自定义驱动。"
      />

      <div v-else class="table-scroll">
        <table class="data-table">
          <caption class="sr-only">节点包列表</caption>
          <thead>
            <tr>
              <th scope="col">名称</th>
              <th scope="col">版本</th>
              <th scope="col">节点包</th>
              <th scope="col">大小</th>
              <th scope="col">状态</th>
              <th scope="col">上传时间</th>
              <th scope="col">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in packages" :key="item.id">
              <td>
                <strong>{{ item.name }}</strong>
                <p v-if="item.filename" class="mono muted">{{ item.filename }}</p>
              </td>
              <td class="mono">{{ item.version }}</td>
              <td class="muted">
                {{ item.manifest.node_packages }} 个节点模块
              </td>
              <td class="muted">{{ formatBytes(item.size) }}</td>
              <td>
                <StatusText :label="statusLabel(item.status)" :tone="statusTone(item.status)" />
              </td>
              <td class="muted">{{ formatTime(item.uploaded_at) }}</td>
              <td class="actions-cell">
                <div class="row-actions">
                  <AppButton
                    v-if="canWrite && item.status !== 'approved'"
                    type="button"
                    size="sm"
                    variant="primary"
                    @click="approve(item)"
                  >
                    审核通过
                  </AppButton>
                  <AppButton
                    v-if="canWrite && item.status === 'pending'"
                    type="button"
                    size="sm"
                    @click="reject(item)"
                  >
                    拒绝
                  </AppButton>
                  <AppButton
                    v-if="canWrite && item.status === 'approved'"
                    type="button"
                    size="sm"
                    @click="disable(item)"
                  >
                    停用
                  </AppButton>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </ListSurface>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from "vue";
import { ElMessage } from "element-plus";
import PageHeader from "../../components/common/PageHeader.vue";
import ListSurface from "../../components/common/ListSurface.vue";
import EmptyState from "../../components/common/EmptyState.vue";
import StatusText from "../../components/common/StatusText.vue";
import { AppButton } from "../../components/ui";
import { confirmDestructive } from "../../components/common/confirmAction";
import { useAuthStore } from "../../stores/auth";
import { errorMessage } from "../../api/errors";
import {
  nodePackagesApi,
  type NodePackage,
} from "../../api/nodePackages";

const auth = useAuthStore();
const canWrite = auth.can("driver.driver.write");
const packages = ref<NodePackage[]>([]);
const loading = ref(true);
const uploading = ref(false);
const error = ref("");
const actionMessage = ref("");
const actionError = ref("");
const fileInput = ref<HTMLInputElement | null>(null);

function statusLabel(status: string) {
  return (
    {
      pending: "待审核",
      approved: "已通过",
      rejected: "已拒绝",
      disabled: "已停用",
    }[status] ?? status
  );
}

function statusTone(status: string) {
  if (status === "approved") return "online";
  if (status === "pending") return "warning";
  if (status === "rejected") return "error";
  return "neutral";
}

function formatBytes(value: number) {
  if (value < 1024) return `${value} B`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KiB`;
  return `${(value / 1024 / 1024).toFixed(1)} MiB`;
}

function formatTime(value: string | null) {
  if (!value) return "—";
  return new Date(value).toLocaleString();
}

async function load() {
  loading.value = true;
  error.value = "";
  try {
    packages.value = await nodePackagesApi.list();
  } catch (err) {
    error.value = errorMessage(err);
  } finally {
    loading.value = false;
  }
}

function pickFile() {
  fileInput.value?.click();
}

async function onFile(event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  if (!file) return;
  uploading.value = true;
  actionMessage.value = "";
  actionError.value = "";
  try {
    const item = await nodePackagesApi.upload(file);
    actionMessage.value = `${item.name}@${item.version} 已上传，等待审核`;
    await load();
  } catch (err) {
    actionError.value = `上传失败：${errorMessage(err)}`;
  } finally {
    uploading.value = false;
    input.value = "";
  }
}

async function approve(item: NodePackage) {
  actionMessage.value = "";
  actionError.value = "";
  try {
    await nodePackagesApi.approve(item.id);
    ElMessage.success("节点包已通过并签名");
    await load();
  } catch (err) {
    actionError.value = `审核失败：${errorMessage(err)}`;
  }
}

async function reject(item: NodePackage) {
  const confirmed = await confirmDestructive(
    `拒绝节点包 ${item.name}@${item.version}？`,
    "拒绝节点包",
  );
  if (!confirmed) return;
  try {
    await nodePackagesApi.reject(item.id);
    ElMessage.success("节点包已拒绝");
    await load();
  } catch (err) {
    actionError.value = `操作失败：${errorMessage(err)}`;
  }
}

async function disable(item: NodePackage) {
  const confirmed = await confirmDestructive(
    `停用节点包 ${item.name}@${item.version}？已绑定实例将不再加载它。`,
    "停用节点包",
  );
  if (!confirmed) return;
  try {
    await nodePackagesApi.disable(item.id);
    ElMessage.success("节点包已停用");
    await load();
  } catch (err) {
    actionError.value = `操作失败：${errorMessage(err)}`;
  }
}

onMounted(load);
</script>

<style scoped>
.action-banner {
  margin: 0 0 14px;
  padding: 10px 12px;
  border-radius: var(--radius);
  background: var(--surface-muted);
  color: var(--color-danger);
  font-size: var(--text-sm);
}

.action-banner.is-success {
  color: var(--color-success);
}

.toolbar-count {
  color: var(--muted);
  font-size: var(--text-sm);
  margin-right: auto;
}

.table-state,
.table-error {
  padding: 24px;
  color: var(--muted);
  font-size: var(--text-sm);
}

.table-error {
  display: flex;
  align-items: center;
  gap: 12px;
  color: var(--color-danger);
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
  vertical-align: top;
}

.data-table th {
  color: var(--muted);
  font-weight: 500;
  white-space: nowrap;
}

.mono {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
}

.muted {
  color: var(--muted);
}
</style>
