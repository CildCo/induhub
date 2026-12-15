<template>
  <section class="surface product-versions" data-testid="product-versions">
    <header class="section-head">
      <h2>模型版本</h2>
      <span
        v-if="!loading && !error && versions.length > 0"
        class="count-chip"
      >
        {{ versions.length }} 个版本
      </span>
    </header>

    <p v-if="actionError" class="table-error" role="alert">
      {{ actionError }}
    </p>

    <p v-if="loading" class="state-block" role="status">
      正在加载模型版本…
    </p>

    <div v-else-if="error" class="inline-error" role="alert">
      <span>{{ error }}</span>
      <button type="button" class="table-retry" @click="$emit('retry')">
        重试
      </button>
    </div>

    <p
      v-else-if="versions.length === 0"
      class="state-block"
      role="status"
    >
      尚未创建物模型版本
    </p>

    <div v-else class="table-scroll">
      <table class="data-table version-table">
        <caption class="sr-only">物模型版本列表</caption>
        <thead>
          <tr>
            <th scope="col">版本</th>
            <th scope="col">状态</th>
            <th scope="col">创建时间</th>
            <th scope="col">当前</th>
            <th scope="col" class="action-head">操作</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="version in versions"
            :key="version.id"
            data-testid="version-row"
            :class="{ 'is-current': isCurrent(version) }"
          >
            <td class="mono version-number">v{{ version.version }}</td>
            <td>
              <StatusText
                :label="statusLabel(version.status)"
                :tone="statusTone(version.status) as any"
              />
            </td>
            <td class="muted created-time">{{ formatTime(version.created_at) }}</td>
            <td>
              <span v-if="isCurrent(version)" class="current-mark">当前</span>
              <span v-else class="muted">—</span>
            </td>
            <td class="action-cell">
              <template v-if="auth.can('product.product.write')">
                <AppButton
                  v-if="version.status === 'draft'"
                  type="button"
                  :disabled="pending"
                  @click="confirmPublish(version)"
                  size="sm"
                >
                  发布
                </AppButton>
                <AppButton
                  v-else-if="
                    version.status === 'published' ||
                    version.status === 'archived'
                  "
                  type="button"
                  :disabled="pending"
                  @click="confirmRollback(version)"
                  size="sm"
                >
                  回滚
                </AppButton>
                <span v-else class="muted">—</span>
              </template>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>

<script setup lang="ts">
import { AppButton } from "../../components/ui";
import StatusText from "../../components/common/StatusText.vue";
import { confirmDestructive } from "../../components/common/confirmAction";
import { useAuthStore } from "../../stores/auth";
import type { ModelVersion, Product } from "../../api/d2";

type Tone = "online" | "offline" | "warning" | "error" | "neutral";

const props = withDefaults(
  defineProps<{
    product: Product;
    versions: ModelVersion[];
    loading: boolean;
    error: string;
    pending?: boolean;
    actionError?: string;
  }>(),
  { pending: false, actionError: "" },
);

const emit = defineEmits<{
  (event: "publish", version: ModelVersion): void;
  (event: "rollback", version: ModelVersion): void;
  (event: "retry"): void;
}>();

const auth = useAuthStore();

function isCurrent(version: ModelVersion): boolean {
  return props.product.current_model_version_id === version.id;
}

async function confirmPublish(version: ModelVersion): Promise<void> {
  if (props.pending) return;
  const confirmed = await confirmDestructive(
    `确定发布 v${version.version}？发布后它将成为当前版本，原当前版本会转为已归档。`,
    "发布物模型版本",
    {
      confirmButtonText: "发布",
      cancelButtonText: "取消",
    },
  );
  if (!confirmed) return;
  emit("publish", version);
}

async function confirmRollback(version: ModelVersion): Promise<void> {
  if (props.pending) return;
  const confirmed = await confirmDestructive(
    `确定回滚到 v${version.version}？回滚后它将成为当前版本，当前版本会转为已归档。`,
    "回滚物模型版本",
    {
      confirmButtonText: "回滚",
      cancelButtonText: "取消",
    },
  );
  if (!confirmed) return;
  emit("rollback", version);
}

function statusLabel(status: ModelVersion["status"]): string {
  switch (status) {
    case "draft":
      return "草稿";
    case "published":
      return "已发布";
    case "archived":
      return "已归档";
    default:
      return status;
  }
}

function statusTone(status: ModelVersion["status"]): Tone {
  switch (status) {
    case "draft":
      return "warning";
    case "published":
      return "online";
    default:
      return "neutral";
  }
}

function formatTime(raw: string): string {
  if (!raw) return "—";
  // The API returns naive UTC timestamps; append the zone when it is absent so
  // the browser does not read them as local time.
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/.test(raw);
  const date = new Date(hasZone ? raw : `${raw}Z`);
  if (Number.isNaN(date.getTime())) return raw;
  return date.toLocaleString("zh-CN", { hour12: false });
}
</script>

<style scoped>
.product-versions {
  overflow: hidden;
}

.section-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 12px 14px;
}

.section-head h2 {
  margin: 0;
  color: var(--ink);
  font-size: var(--text-base);
  font-weight: 650;
}

.count-chip {
  color: var(--muted);
  font-size: var(--text-xs);
  white-space: nowrap;
}

.state-block {
  margin: 0;
  padding: 20px 17px;
  color: var(--muted);
  font-size: var(--text-sm);
  text-align: center;
}

.table-error {
  margin: 0;
  padding: 9px 17px;
  border-bottom: 1px solid color-mix(in srgb, var(--red) 20%, var(--line));
  background: color-mix(in srgb, var(--red) 6%, var(--card));
  color: var(--red);
  font-size: var(--text-sm);
  line-height: 1.5;
}

.inline-error {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 12px 17px;
  color: var(--red);
  font-size: var(--text-sm);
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

.version-table {
  min-width: 480px;
}

.version-table tbody tr.is-current td {
  background: color-mix(in srgb, var(--blue) 4%, var(--card));
}

.version-number {
  color: var(--ink);
  font-weight: 600;
}

.created-time {
  font-size: var(--text-xs);
}

.current-mark {
  color: var(--blue);
  font-size: var(--text-xs);
  font-weight: 600;
}

.action-head {
  text-align: right;
}

.action-cell {
  text-align: right;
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
