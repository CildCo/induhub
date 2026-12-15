<template>
  <div class="task-table-wrap">
    <p v-if="error" class="state-error" role="alert">
      {{ error }}
      <button type="button" class="retry" @click="emit('retry')">重试</button>
    </p>
    <p v-else-if="loading" class="state-note" role="status">正在加载任务…</p>
    <p v-else-if="tasks.length === 0" class="state-note">
      该节点暂无任务。分配实例或执行启动、停止、重启、升级后会生成任务记录。
    </p>

    <div v-else class="table-scroll">
      <table class="data-table task-table">
        <caption class="sr-only">边缘任务列表</caption>
        <thead>
          <tr>
            <th scope="col">编号</th>
            <th scope="col">实例</th>
            <th scope="col">动作</th>
            <th scope="col">状态</th>
            <th scope="col">进度</th>
            <th scope="col">错误</th>
            <th scope="col">创建时间</th>
            <th scope="col">开始时间</th>
            <th scope="col">完成时间</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="task in tasks"
            :key="task.id"
            data-testid="edge-task-row"
          >
            <td class="mono muted">#{{ task.id }}</td>
            <td>{{ instanceLabel(task.instance_id) }}</td>
            <td>{{ actionLabel(task.action) }}</td>
            <td>
              <StatusPill
                :label="statusLabel(task.status)"
                :tone="statusTone(task.status)"
              />
            </td>
            <td class="progress-cell">
              <span v-if="task.progress > 0" class="progress-value">
                {{ task.progress }}%
              </span>
              <span v-else class="muted">—</span>
              <span class="progress-track" aria-hidden="true">
                <span
                  class="progress-fill"
                  :class="{ 'is-failed': task.status === 'failed' }"
                  :style="{ width: `${clampProgress(task.progress)}%` }"
                />
              </span>
            </td>
            <td class="error-cell" :title="task.error ?? ''">
              {{ task.error || "—" }}
            </td>
            <td class="muted">{{ formatTime(task.created_at) }}</td>
            <td class="muted">{{ formatTime(task.started_at) }}</td>
            <td class="muted">{{ formatTime(task.finished_at) }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>

<script setup lang="ts">
import StatusPill from "../../../components/bento/StatusPill.vue";
import type { EdgeTask } from "../../../api/edge";

type StatusTone = "online" | "offline" | "warning" | "error" | "neutral";

const props = withDefaults(
  defineProps<{
    tasks: EdgeTask[];
    loading?: boolean;
    error?: string;
    instanceNames?: Record<number, string>;
  }>(),
  { loading: false, error: "", instanceNames: () => ({}) },
);

const emit = defineEmits<{ (event: "retry"): void }>();

function instanceLabel(instanceId: number): string {
  return props.instanceNames[instanceId] ?? `#${instanceId}`;
}

function actionLabel(action: string): string {
  switch (action) {
    case "install":
      return "安装";
    case "start":
      return "启动";
    case "stop":
      return "停止";
    case "restart":
      return "重启";
    case "upgrade":
      return "升级";
    case "remove":
      return "移除";
    default:
      return action || "未知";
  }
}

function statusLabel(status: string): string {
  switch (status) {
    case "pending":
      return "待处理";
    case "running":
      return "执行中";
    case "succeeded":
      return "成功";
    case "failed":
      return "失败";
    default:
      return status || "未知";
  }
}

function statusTone(status: string): StatusTone {
  switch (status) {
    case "succeeded":
      return "online";
    case "failed":
      return "error";
    case "pending":
    case "running":
      return "warning";
    default:
      return "neutral";
  }
}

function clampProgress(value: number): number {
  if (!Number.isFinite(value)) return 0;
  return Math.min(100, Math.max(0, value));
}

function formatTime(raw: string | null): string {
  if (!raw) return "—";
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/.test(raw);
  const date = new Date(hasZone ? raw : `${raw}Z`);
  if (Number.isNaN(date.getTime())) return raw;
  return date.toLocaleString("zh-CN", { hour12: false });
}
</script>

<style scoped>
.task-table-wrap {
  min-width: 0;
}

.table-scroll {
  overflow-x: auto;
}

.task-table {
  min-width: 960px;
}

.state-note {
  padding: 16px 17px;
  margin: 0;
  color: var(--muted);
  font-size: var(--text-sm);
  line-height: 1.55;
}

.state-error {
  padding: 14px 17px;
  margin: 0;
  color: var(--red);
  font-size: var(--text-sm);
}

.retry {
  margin-left: 8px;
  padding: 3px 9px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--card);
  color: var(--ink);
  font-size: var(--text-xs);
}

.progress-cell {
  min-width: 130px;
  white-space: nowrap;
}

.progress-value {
  margin-right: 7px;
  font-family: var(--font-mono);
  font-size: 12px;
}

.progress-track {
  display: inline-block;
  width: 64px;
  height: 5px;
  overflow: hidden;
  vertical-align: middle;
  border-radius: 999px;
  background: var(--line-soft);
}

.progress-fill {
  display: block;
  height: 100%;
  border-radius: 999px;
  background: var(--blue);
}

.progress-fill.is-failed {
  background: var(--red);
}

.error-cell {
  max-width: 240px;
  color: var(--red);
  overflow-wrap: anywhere;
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
