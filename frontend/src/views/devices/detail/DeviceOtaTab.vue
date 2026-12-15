<template>
  <div data-testid="device-ota">
    <div class="tab-sections">
      <BentoCard variant="section"
        title="OTA 任务"
        flush
      >
        <template #actions>
          <span
            v-if="!loading"
            class="count-chip"
            :aria-label="`OTA 任务数量 ${total}`"
          >
            共 {{ total }} 个<template v-if="total > jobs.length"
              >（显示 {{ jobs.length }}）</template
            >
          </span>
          <AppButton
            type="button"
            data-testid="ota-retry"
            :disabled="loading"
            @click="$emit('retry')"
            size="md"
          >
            刷新
          </AppButton>
        </template>

        <div
          v-if="loading"
          class="ota-skeleton"
          role="status"
          data-testid="ota-loading"
        >
          <span
            v-for="line in 4"
            :key="line"
            class="skeleton-bar"
            :style="{ width: ['90%', '76%', '84%', '64%'][line - 1] }"
          />
          <span class="sr-only">正在加载 OTA 任务</span>
        </div>

        <div
          v-if="!loading && error"
          class="inline-error"
          role="alert"
          data-testid="ota-error"
        >
          <span>{{ error }}</span>
          <AppButton type="button" @click="$emit('retry')" size="md">
            重试
          </AppButton>
        </div>

        <p
          v-if="!loading && !error && jobs.length === 0"
          class="state-block"
          role="status"
          aria-live="polite"
          data-testid="ota-empty"
        >
          暂无 OTA 任务
        </p>

        <div v-if="!loading && jobs.length > 0" class="table-scroll">
          <table class="data-table ota-table" data-testid="ota-table">
            <caption class="sr-only">
              该设备的 OTA 任务
            </caption>
            <thead>
              <tr>
                <th scope="col">任务</th>
                <th scope="col">升级包</th>
                <th scope="col">任务状态</th>
                <th scope="col">设备状态</th>
                <th scope="col">进度</th>
                <th scope="col">错误</th>
                <th scope="col">更新时间</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="job in jobs"
                :key="job.job_id"
                data-testid="ota-target-row"
              >
                <td class="name-cell" data-testid="ota-target-job">
                  {{ job.job_name }}
                  <span class="job-id">#{{ job.job_id }}</span>
                </td>
                <td class="package-cell" data-testid="ota-target-package">
                  <template v-if="job.package">
                    {{ job.package.name }}
                    <span class="mono muted">{{ job.package.version }}</span>
                  </template>
                  <span v-else class="tombstone">升级包缺失</span>
                </td>
                <td>
                  <StatusText
                    :label="jobStatusLabel(job.job_status)"
                    :tone="jobStatusTone(job.job_status) as any"
                  />
                </td>
                <td>
                  <span data-testid="ota-target-status">
                    <StatusText
                      :label="targetStatusLabel(job.status)"
                      :tone="targetStatusTone(job.status) as any"
                    />
                  </span>
                </td>
                <td class="progress-cell">
                  <div
                    class="progress-track"
                    role="progressbar"
                    :aria-valuenow="job.progress"
                    aria-valuemin="0"
                    aria-valuemax="100"
                    :aria-label="`设备进度 ${job.progress}%`"
                    data-testid="ota-target-progress"
                  >
                    <div
                      class="progress-fill"
                      :style="{ width: `${job.progress}%` }"
                    />
                  </div>
                  <span class="progress-text">{{ job.progress }}%</span>
                </td>
                <td
                  class="error-cell"
                  data-testid="ota-target-error"
                >
                  {{ job.error || "—" }}
                </td>
                <td class="muted">
                  {{ formatOtaTime(job.updated_at) }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </BentoCard>
    </div>
  </div>
</template>

<script setup lang="ts">
import { AppButton } from "../../../components/ui";
import BentoCard from "../../../components/bento/BentoCard.vue";
import StatusText from "../../../components/common/StatusText.vue";
import {
  formatOtaTime,
  jobStatusLabel,
  jobStatusTone,
  targetStatusLabel,
  targetStatusTone,
} from "../../system/ota/presentation";
import type { DeviceOtaJobView } from "../useDeviceDetail";

withDefaults(
  defineProps<{
    jobs: DeviceOtaJobView[];
    total?: number;
    loading?: boolean;
    error?: string;
  }>(),
  { total: 0, loading: false, error: "" },
);

defineEmits<{ (event: "retry"): void }>();
</script>

<style scoped>
.tab-sections {
  display: grid;
  gap: var(--space-4);
}

.ota-skeleton {
  display: grid;
  gap: 10px;
  padding: 16px 17px;
}

.skeleton-bar {
  display: block;
  height: 14px;
  border-radius: 7px;
  background: var(--surface-muted);
}

.state-block {
  margin: 0;
  padding: 26px 0;
  color: var(--muted);
  font-size: 12px;
  text-align: center;
}

.inline-error {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin: 14px 17px;
  padding: 10px 12px;
  border: 1px solid color-mix(in srgb, var(--red) 25%, var(--line));
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--red) 5%, var(--card));
  color: var(--red);
  font-size: 12px;
  line-height: 1.5;
}

.count-chip {
  padding: 2px 8px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--surface-muted);
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: var(--text-xs);
}

.job-id {
  margin-left: 5px;
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 12px;
}

.tombstone {
  color: var(--red);
  font-size: 12px;
}

.table-scroll {
  overflow-x: auto;
}

.ota-table {
  min-width: 900px;
}

.ota-table td {
  height: auto;
  padding: 9px 14px;
  vertical-align: top;
}

.name-cell {
  color: var(--ink);
  font-weight: 600;
  white-space: nowrap;
}

.package-cell {
  max-width: 220px;
  overflow-wrap: anywhere;
}

.progress-cell {
  min-width: 120px;
}

.progress-track {
  height: 7px;
  overflow: hidden;
  border-radius: 999px;
  background: var(--surface-muted);
}

.progress-fill {
  height: 100%;
  border-radius: inherit;
  background: var(--blue);
  transition: width 0.15s ease;
}

.progress-text {
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 12px;
}

.error-cell {
  max-width: 240px;
  color: var(--red);
  overflow-wrap: anywhere;
}

.mono {
  font-family: var(--font-mono);
}

.muted {
  color: var(--muted);
  white-space: nowrap;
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
