<template>
  <div class="log-viewer" data-testid="edge-log-viewer">
    <p v-if="error" class="state-error" role="alert">
      {{ error }}
      <button type="button" class="retry" @click="emit('retry')">重试</button>
    </p>
    <p v-else-if="loading" class="state-note" role="status">正在加载日志…</p>
    <p v-else-if="logs.length === 0" class="state-note">{{ emptyText }}</p>

    <ol v-else class="log-lines" aria-label="节点日志">
      <li v-for="entry in ordered" :key="entry.id" class="log-line">
        <span class="log-time">{{ formatTime(entry.time) }}</span>
        <span class="log-instance">{{ instanceLabel(entry.instance_id) }}</span>
        <span class="log-text">{{ entry.line }}</span>
      </li>
    </ol>
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import type { EdgeLog } from "../../../api/edge";

const props = withDefaults(
  defineProps<{
    logs: EdgeLog[];
    loading?: boolean;
    error?: string;
    instanceNames?: Record<number, string>;
    emptyText?: string;
  }>(),
  {
    loading: false,
    error: "",
    instanceNames: () => ({}),
    emptyText: "该节点暂无日志。边缘代理上报日志后会显示在这里。",
  },
);

const emit = defineEmits<{ (event: "retry"): void }>();

/** The API returns newest first; a console reads oldest to newest. */
const ordered = computed(() => [...props.logs].reverse());

function instanceLabel(instanceId: number): string {
  return props.instanceNames[instanceId] ?? `#${instanceId}`;
}

function formatTime(raw: string): string {
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/.test(raw);
  const date = new Date(hasZone ? raw : `${raw}Z`);
  if (Number.isNaN(date.getTime())) return raw;
  return date.toLocaleTimeString("zh-CN", { hour12: false });
}
</script>

<style scoped>
.log-viewer {
  min-width: 0;
}

.state-note {
  padding: 16px 17px;
  margin: 0;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.55;
}

.state-error {
  padding: 14px 17px;
  margin: 0;
  color: var(--red);
  font-size: 12px;
}

.retry {
  margin-left: 8px;
  padding: 3px 9px;
  border: 1px solid var(--line);
  border-radius: 7px;
  background: var(--card);
  color: var(--ink);
  font-size: 12px;
}

.log-lines {
  display: grid;
  max-height: 520px;
  padding: 10px 0;
  margin: 0;
  overflow: auto;
  background: #0f172a;
  color: #e2e8f0;
  font-family: var(--font-mono);
  font-size: 12px;
  line-height: 1.6;
  list-style: none;
}

.log-line {
  display: grid;
  grid-template-columns: 90px 130px minmax(0, 1fr);
  gap: 10px;
  padding: 1px 14px;
}

.log-line:hover {
  background: rgba(148, 163, 184, 0.1);
}

.log-time {
  color: #94a3b8;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.log-instance {
  overflow: hidden;
  color: #7dd3fc;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.log-text {
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}

@media (max-width: 760px) {
  .log-line {
    grid-template-columns: 74px minmax(0, 1fr);
  }

  .log-instance {
    display: none;
  }
}
</style>
