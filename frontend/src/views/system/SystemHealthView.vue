<template>
  <div data-testid="system-health">
    <PageHeader
      title="平台健康"
      description="后台任务心跳、通知队列、采集实例与告警积压；数据来自现有 API 与数据库，不依赖外部监控栈。"
    />
    <p v-if="error" class="banner" role="alert">{{ error }}</p>
    <section class="health-grid">
      <div class="health-card"><span>活跃告警</span><strong>{{ data.active_alarms }}</strong></div>
      <div class="health-card"><span>SLA 超时</span><strong>{{ data.sla_overdue }}</strong></div>
      <div class="health-card"><span>Outbox 待发</span><strong>{{ data.outbox_pending }}</strong></div>
      <div class="health-card"><span>失败投递</span><strong>{{ data.deliveries.failed ?? 0 }}</strong></div>
    </section>
    <section class="flat-surface">
      <header class="surface-head">
        <h2 class="surface-title">后台任务</h2>
        <AppButton size="sm" :loading="loading" @click="load">刷新</AppButton>
      </header>
      <div class="table-scroll">
        <table class="data-table">
          <thead><tr><th>实例</th><th>最后心跳</th><th>状态</th><th>最近 sweep</th></tr></thead>
          <tbody>
            <tr v-for="worker in data.workers" :key="worker.worker_id">
              <td class="mono">{{ worker.worker_id }}</td>
              <td class="muted">{{ formatTime(worker.last_seen_at) }}（{{ worker.age_seconds }}s）</td>
              <td><StatusText :label="worker.stale ? '无心跳' : '正常'" :tone="worker.stale ? 'error' : 'online'" /></td>
              <td class="muted">
                <span v-for="(value, name) in worker.sweeps" :key="name" class="sweep-chip">
                  {{ name }}:{{ value.ok ? "ok" : "err" }}
                </span>
              </td>
            </tr>
            <tr v-if="data.workers.length === 0"><td colspan="4" class="muted">尚无 worker 心跳</td></tr>
          </tbody>
        </table>
      </div>
    </section>
    <section class="flat-surface">
      <h2 class="surface-title">采集实例</h2>
      <div class="instance-row">
        <span v-for="(count, status) in data.instances" :key="status" class="instance-chip">
          {{ status }}: {{ count }}
        </span>
      </div>
    </section>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from "vue";
import PageHeader from "../../components/common/PageHeader.vue";
import StatusText from "../../components/common/StatusText.vue";
import { AppButton } from "../../components/ui";
import { errorMessage } from "../../api/errors";
import { systemApi, type PlatformHealth } from "../../api/system";

const data = ref<PlatformHealth>({
  time: "",
  workers: [],
  deliveries: {},
  instances: {},
  outbox_pending: 0,
  active_alarms: 0,
  sla_overdue: 0,
});
const loading = ref(false);
const error = ref("");

function formatTime(value: string) {
  return new Date(value).toLocaleString();
}

async function load() {
  loading.value = true;
  error.value = "";
  try {
    data.value = await systemApi.platformHealth();
  } catch (err) {
    error.value = errorMessage(err);
  } finally {
    loading.value = false;
  }
}

onMounted(load);
</script>

<style scoped>
.health-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin: 16px 0;
}
.health-card {
  display: flex;
  justify-content: space-between;
  padding: 12px 14px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--card);
  font-size: var(--text-sm);
}
.health-card strong { font-size: var(--text-lg); }
.flat-surface {
  margin-bottom: 14px;
  padding: 16px;
  border: 1px solid var(--line);
  border-radius: var(--radius-lg);
  background: var(--card);
}
.surface-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }
.surface-title { margin: 0 0 10px; font-size: var(--text-lg); }
.table-scroll { overflow-x: auto; }
.data-table { width: 100%; border-collapse: collapse; font-size: var(--text-sm); }
.data-table th, .data-table td { padding: 10px 12px; border-bottom: 1px solid var(--line); text-align: left; }
.data-table th { color: var(--muted); font-weight: 500; }
.muted { color: var(--muted); }
.sweep-chip, .instance-chip {
  display: inline-block;
  margin: 2px 6px 2px 0;
  padding: 2px 8px;
  border-radius: var(--radius-sm);
  background: var(--surface-muted);
  font-size: var(--text-xs);
}
.banner { margin: 0 0 12px; padding: 10px 12px; border-radius: var(--radius); background: var(--surface-muted); color: var(--color-danger); font-size: var(--text-sm); }
</style>
