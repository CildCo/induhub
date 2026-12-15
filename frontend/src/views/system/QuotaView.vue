<template>
  <div class="quota-page">
    <PageHeader
      title="配额与用量"
      description="查看当前租户的设备、用户、看板与每日采集用量，以及平台管理员设置的配额上限；上限留空表示不限。"
    />

    <ListSurface>
      <div v-if="loading" class="table-state" role="status">正在加载配额与用量…</div>
      <p v-else-if="loadError" class="table-error" role="alert">
        <span>{{ loadError }}</span>
        <AppButton type="button" @click="load" size="sm">重试</AppButton>
      </p>

      <template v-else-if="overview">
        <div class="quota-list" role="list" aria-label="配额与用量项目">
          <div
            v-for="row in rows"
            :key="row.key"
            class="quota-row"
            :class="{ 'is-danger': row.atLimit }"
            :data-testid="`quota-row-${row.key}`"
            role="listitem"
          >
            <div class="quota-head">
              <span class="quota-label">{{ row.label }}</span>
              <span class="quota-values">
                <strong class="quota-used">{{ formatCount(row.used) }}</strong>
                <span class="quota-separator" aria-hidden="true">/</span>
                <span class="quota-limit">
                  {{ row.limit === null ? "不限" : formatCount(row.limit) }}
                </span>
              </span>
            </div>
            <div
              class="quota-track"
              :class="{ 'is-unlimited': row.limit === null, 'is-danger': row.atLimit }"
              :role="row.limit === null ? undefined : 'progressbar'"
              :aria-hidden="row.limit === null ? true : undefined"
              :aria-label="row.limit === null ? undefined : `${row.label}用量`"
              :aria-valuemin="row.limit === null ? undefined : 0"
              :aria-valuemax="row.limit === null ? undefined : row.limit"
              :aria-valuenow="
                row.limit === null ? undefined : Math.min(row.used, row.limit)
              "
              :aria-valuetext="
                row.limit === null
                  ? undefined
                  : `已用 ${row.used}，上限 ${row.limit}`
              "
            >
              <span class="quota-fill" :style="{ width: `${row.percent}%` }" />
            </div>
            <p class="quota-meta">
              <template v-if="row.limit === null">未设置上限，用量不受限制</template>
              <template v-else-if="row.used > row.limit">
                已超出上限 {{ formatCount(row.used - row.limit) }}
              </template>
              <template v-else-if="row.atLimit">已达到上限</template>
              <template v-else>剩余 {{ formatCount(row.limit - row.used) }}</template>
            </p>
          </div>
        </div>

        <p class="quota-note">
          配额由平台管理员在「租户」页面设置，租户管理员只能查看。达到或超出上限时，相应的创建设备、用户、看板或遥测上报请求会被服务端拒绝。
        </p>
      </template>

      <EmptyState
        v-else
        title="暂无配额数据"
        description="当前账号还没有可展示的配额与用量。"
      />
    </ListSurface>
  </div>
</template>

<script setup lang="ts">
import { AppButton } from "../../components/ui";
import { computed, onMounted, onUnmounted, ref } from "vue";
import PageHeader from "../../components/common/PageHeader.vue";
import ListSurface from "../../components/common/ListSurface.vue";
import EmptyState from "../../components/common/EmptyState.vue";
import { quotaApi, type QuotaOverview } from "../../api/quota";
import {
  apiErrorStatus,
  errorMessage,
  isAbortError,
} from "../../api/errors";

type QuotaKey = "devices" | "users" | "dashboards" | "readings_today";

interface QuotaMetric {
  key: QuotaKey;
  label: string;
  limitKey: keyof QuotaOverview["limits"];
}

const METRICS: QuotaMetric[] = [
  { key: "devices", label: "设备", limitKey: "max_devices" },
  { key: "users", label: "用户", limitKey: "max_users" },
  { key: "dashboards", label: "看板", limitKey: "max_dashboards" },
  {
    key: "readings_today",
    label: "今日采集",
    limitKey: "max_readings_per_day",
  },
];

interface QuotaRowView extends QuotaMetric {
  used: number;
  limit: number | null;
  percent: number;
  atLimit: boolean;
}

const overview = ref<QuotaOverview | null>(null);
const loading = ref(true);
const loadError = ref("");

let controller: AbortController | null = null;

const rows = computed<QuotaRowView[]>(() => {
  if (!overview.value) return [];
  return METRICS.map((metric) => {
    const used = overview.value!.usage[metric.key];
    const limit = overview.value!.limits[metric.limitKey];
    const atLimit = limit !== null && used >= limit;
    let percent = 0;
    if (limit !== null) {
      percent = limit > 0 ? Math.min(100, (used / limit) * 100) : 100;
    }
    return { ...metric, used, limit, percent, atLimit };
  });
});

function formatCount(value: number): string {
  return value.toLocaleString("zh-CN");
}

async function load(): Promise<void> {
  controller?.abort();
  const current = new AbortController();
  controller = current;
  loading.value = true;
  loadError.value = "";
  try {
    const data = await quotaApi.getOverview(current.signal);
    if (current.signal.aborted || controller !== current) return;
    overview.value = data;
  } catch (reason) {
    if (isAbortError(reason) || current.signal.aborted) return;
    overview.value = null;
    if (apiErrorStatus(reason) === 403) {
      loadError.value = "无权查看配额与用量（403）";
    } else {
      loadError.value = `配额加载失败：${errorMessage(reason)}`;
    }
  } finally {
    if (controller === current) {
      loading.value = false;
    }
  }
}

onMounted(load);

onUnmounted(() => controller?.abort());
</script>

<style scoped>
.quota-page {
  display: flex;
  flex-direction: column;
  gap: var(--page-gap);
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

.quota-list {
  display: grid;
}

.quota-row {
  display: grid;
  gap: 7px;
  padding: 14px 16px;
  border-bottom: 1px solid var(--line-soft);
}

.quota-row:last-child {
  border-bottom: 0;
}

.quota-row.is-danger {
  background: color-mix(in srgb, var(--red) 4%, var(--card));
}

.quota-head {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}

.quota-label {
  color: var(--ink);
  font-size: var(--text-base);
  font-weight: 600;
}

.quota-values {
  display: inline-flex;
  align-items: baseline;
  gap: 5px;
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
}

.quota-used {
  color: var(--ink);
  font-size: var(--text-lg);
  font-weight: 650;
}

.quota-separator {
  color: var(--muted);
  font-size: var(--text-sm);
}

.quota-limit {
  color: var(--muted);
  font-size: var(--text-sm);
}

.is-danger .quota-used,
.is-danger .quota-limit {
  color: var(--red);
}

.quota-track {
  position: relative;
  height: 7px;
  overflow: hidden;
  border-radius: 999px;
  background: color-mix(in srgb, var(--blue) 10%, var(--surface-muted));
}

.quota-fill {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: var(--blue);
  transition: width 220ms ease;
}

.quota-track.is-danger {
  background: color-mix(in srgb, var(--red) 12%, var(--surface-muted));
}

.quota-track.is-danger .quota-fill {
  background: var(--red);
}

.quota-track.is-unlimited {
  background: var(--surface-muted);
}

.quota-meta {
  margin: 0;
  color: var(--muted);
  font-size: var(--text-xs);
  line-height: 1.45;
}

.is-danger .quota-meta {
  color: var(--red);
}

.quota-note {
  margin: 0;
  padding: 14px 16px;
  border-top: 1px solid var(--line-soft);
  color: var(--muted);
  font-size: var(--text-xs);
  line-height: 1.55;
}

@media (prefers-reduced-motion: reduce) {
  .quota-fill {
    transition: none;
  }
}
</style>
