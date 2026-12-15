<template>
  <div data-testid="device-commissioning">
    <div class="tab-sections">
      <BentoCard variant="section"
        title="接入端点"
        :loading="loading && !summary"
        :error="summary ? '' : error"
        :empty="!loading && !error && !summary"
        empty-text="暂无接入端点"
        @retry="$emit('retry')"
      >
        <template #actions>
          <AppButton
            type="button"
            data-testid="commissioning-refresh"
            :disabled="loading"
            @click="$emit('refresh')"
            size="md"
          >
            {{ loading ? "刷新中…" : "刷新" }}
          </AppButton>
        </template>

        <template v-if="summary">
          <p v-if="error" class="inline-note" role="alert">{{ error }}</p>
          <DeviceCommissioningView :summary="summary" section="endpoints" />
        </template>
      </BentoCard>

      <BentoCard variant="section"
        title="接入检查"
        :loading="loading && !summary"
        :error="summary ? '' : error"
        :empty="!loading && !error && !summary"
        empty-text="暂无接入检查"
        @retry="$emit('retry')"
      >
        <template v-if="summary">
          <DeviceCommissioningView :summary="summary" section="checks" />
        </template>
      </BentoCard>

      <BentoCard variant="section"
        title="运维摘要"
        :loading="loading && !summary"
        :error="summary ? '' : error"
        :empty="!loading && !error && !summary"
        empty-text="暂无运维摘要"
        @retry="$emit('retry')"
      >
        <template v-if="summary">
          <dl class="summary-list">
            <div class="summary-row" data-testid="commissioning-credential-count">
              <dt>有效凭据</dt>
              <dd>{{ summary.credential_count }}</dd>
            </div>
            <div
              class="summary-row"
              data-testid="commissioning-latest-received"
            >
              <dt>最近遥测接收</dt>
              <dd class="mono">
                {{ formatReadingTime(summary.latest_received_at) }}
              </dd>
            </div>
            <div class="summary-row" data-testid="commissioning-last-command">
              <dt>最近命令状态</dt>
              <dd>
                <StatusText
                  v-if="summary.last_command_status"
                  :label="commandStatusLabel(summary.last_command_status)"
                  :tone="commandStatusTone(summary.last_command_status) as any"
                />
                <span v-else class="muted">尚未下发命令</span>
              </dd>
            </div>
          </dl>

          <div class="tab-links">
            <AppButton
              :to="credentialsLink"
              data-testid="commissioning-link-credentials"
              size="md"
            >
              管理凭证
            </AppButton>
            <AppButton
              :to="telemetryLink"
              data-testid="commissioning-link-telemetry"
              size="md"
            >
              查看遥测
            </AppButton>
          </div>
        </template>
      </BentoCard>
    </div>
  </div>
</template>

<script setup lang="ts">
import { AppButton } from "../../../components/ui";
import { computed } from "vue";
import { useRoute } from "vue-router";
import BentoCard from "../../../components/bento/BentoCard.vue";
import StatusText from "../../../components/common/StatusText.vue";
import type { CommissioningSummary } from "../../../api/d2";
import DeviceCommissioningView from "../DeviceCommissioningView.vue";
import {
  commandStatusLabel,
  commandStatusTone,
  formatReadingTime,
} from "../useDeviceDetail";

withDefaults(
  defineProps<{
    summary: CommissioningSummary | null;
    loading?: boolean;
    error?: string;
  }>(),
  {
    loading: false,
    error: "",
  },
);

defineEmits<{
  (event: "retry"): void;
  (event: "refresh"): void;
}>();

const route = useRoute();

const credentialsLink = computed(() => ({
  path: route.path,
  query: { ...route.query, tab: "credentials" },
}));

const telemetryLink = computed(() => ({
  path: route.path,
  query: { ...route.query, tab: "telemetry" },
}));
</script>

<style scoped>
.tab-sections {
  display: grid;
  gap: var(--space-4);
}

.summary-list {
  display: grid;
  gap: 0;
  margin: 0;
}

.summary-row {
  display: grid;
  grid-template-columns: 110px minmax(0, 1fr);
  gap: 12px;
  align-items: center;
  padding: 9px 0;
  border-bottom: 1px solid var(--line);
}

.summary-row:last-child {
  border-bottom: 0;
}

.summary-row dt {
  color: var(--muted);
  font-size: 12px;
}

.summary-row dd {
  margin: 0;
  color: var(--ink);
  font-size: 12px;
  overflow-wrap: anywhere;
}

.tab-links {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 14px;
}

.inline-note {
  margin: 0 0 10px;
  padding: 8px 11px;
  border: 1px solid color-mix(in srgb, var(--red) 25%, var(--line));
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--red) 5%, var(--card));
  color: var(--red);
  font-size: 12px;
  line-height: 1.5;
}

.mono {
  font-family: var(--font-mono);
}

.muted {
  color: var(--muted);
}
</style>
