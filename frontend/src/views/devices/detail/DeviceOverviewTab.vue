<template>
  <div data-testid="device-overview">
    <div class="tab-sections">
      <BentoCard variant="section" title="设备信息">
        <dl class="identity-list">
          <div class="identity-row">
            <dt>编码</dt>
            <dd class="mono">{{ device.code }}</dd>
          </div>
          <div class="identity-row">
            <dt>名称</dt>
            <dd>{{ device.name }}</dd>
          </div>
          <div class="identity-row">
            <dt>生命周期</dt>
            <dd>
              <StatusPill
                :label="lifecycleLabel(device.lifecycle_status)"
                :tone="lifecycleTone(device.lifecycle_status)"
              />
            </dd>
          </div>
          <div class="identity-row">
            <dt>连接状态</dt>
            <dd>
              <StatusText
                :label="connectivityLabel(device.connectivity_status)"
                :tone="connectivityTone(device.connectivity_status) as any"
              />
            </dd>
          </div>
          <div class="identity-row">
            <dt>产品</dt>
            <dd>
              <RouterLink
                class="entity-link"
                :to="`/products/${device.product_id}`"
              >
                {{ product ? product.name : `产品 #${device.product_id}` }}
              </RouterLink>
              <span v-if="productError" class="reference-error">
                {{ productError }}
                <button
                  type="button"
                  class="inline-retry"
                  data-testid="retry-product"
                  @click="$emit('retry-product')"
                >
                  重试
                </button>
              </span>
            </dd>
          </div>
          <div class="identity-row">
            <dt>模型版本</dt>
            <dd class="mono" data-testid="device-model-version">
              {{
                device.model_version_id === null
                  ? "跟随产品当前版本"
                  : `版本记录 #${device.model_version_id}`
              }}
            </dd>
          </div>
          <div class="identity-row">
            <dt>站点</dt>
            <dd>
              {{
                device.site_id === null
                  ? "—"
                  : site
                    ? site.name
                    : `站点 #${device.site_id}`
              }}
              <span
                v-if="device.site_id !== null && siteError"
                class="reference-error"
              >
                {{ siteError }}
                <button
                  type="button"
                  class="inline-retry"
                  data-testid="retry-site"
                  @click="$emit('retry-site')"
                >
                  重试
                </button>
              </span>
            </dd>
          </div>
          <div class="identity-row">
            <dt>资产 ID</dt>
            <dd class="mono">
              {{ device.asset_id === null ? "—" : device.asset_id }}
            </dd>
          </div>
        </dl>
      </BentoCard>

      <BentoCard variant="section"
        title="最新读数"
        :loading="latestLoading"
        :error="latestError"        :empty="!latestLoading && !latestError && latest.length === 0"
        empty-text="暂无读数"
        flush
        @retry="$emit('retry-latest')"
      >
        <div class="table-scroll">
          <table class="data-table reading-table" data-testid="latest-snapshot">
            <caption class="sr-only">最新读数</caption>
            <thead>
              <tr>
                <th scope="col">测点</th>
                <th scope="col">值</th>
                <th scope="col">质量</th>
                <th scope="col">时间</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="reading in sortedLatest" :key="reading.point_code">
                <td>
                  <span class="reading-name">
                    {{ reading.point_name || reading.point_code }}
                  </span>
                  <span class="reading-code mono">{{ reading.point_code }}</span>
                </td>
                <td class="reading-value">
                  {{ formatReadingValue(reading.value) }}
                  <span v-if="reading.unit" class="reading-unit">
                    {{ reading.unit }}
                  </span>
                </td>
                <td>
                  <StatusText
                    :label="qualityLabel(reading.quality)"
                    :tone="qualityTone(reading.quality) as any"
                  />
                  <StatusText
                    v-if="reading.stale"
                    label="陈旧"
                    tone="warning"
                  />
                </td>
                <td class="muted">{{ formatReadingTime(reading.device_ts) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </BentoCard>

      <BentoCard variant="section"
        v-if="auth.can('device.device.write')"
        title="生命周期操作"
      >
        <p v-if="lifecycleError" class="action-error" role="alert">
          {{ lifecycleError }}
        </p>

        <p
          v-if="device.lifecycle_status === 'retired'"
          class="terminal-note"
          data-testid="lifecycle-terminal"
        >
          设备已退役，生命周期操作已结束。
        </p>

        <template v-else>
          <p class="action-hint">
            激活后设备进入在用状态；停用会让设备离线并停止写入遥测；退役不可恢复。
          </p>
          <div class="action-row">
            <AppButton
              v-if="canActivate"
              type="button"
              data-testid="lifecycle-activate"
              :disabled="lifecyclePending"
              @click="confirmAction('activate')"
              variant="primary" size="md"
            >
              激活
            </AppButton>
            <AppButton
              v-if="canDisable"
              type="button"
              data-testid="lifecycle-disable"
              :disabled="lifecyclePending"
              @click="confirmAction('disable')"
              size="md"
            >
              停用
            </AppButton>
            <AppButton
              v-if="canRetire"
              type="button"
              data-testid="lifecycle-retire"
              :disabled="lifecyclePending"
              @click="confirmAction('retire')"
              variant="danger" size="md"
            >
              退役
            </AppButton>
            <span v-if="lifecyclePending" class="pending-note">正在提交…</span>
          </div>
        </template>
      </BentoCard>
    </div>
  </div>
</template>

<script setup lang="ts">
import { AppButton } from "../../../components/ui";
import { computed } from "vue";
import BentoCard from "../../../components/bento/BentoCard.vue";
import StatusPill from "../../../components/bento/StatusPill.vue";
import StatusText from "../../../components/common/StatusText.vue";
import { confirmDestructive } from "../../../components/common/confirmAction";
import { useAuthStore } from "../../../stores/auth";
import type {
  Device,
  LatestReading,
  LifecycleAction,
  Product,
  Site,
} from "../../../api/d2";
import {
  connectivityLabel,
  connectivityTone,
  lifecycleLabel,
  lifecycleTone,
} from "../useDevices";
import {
  formatReadingTime,
  formatReadingValue,
  LIFECYCLE_ACTION_LABELS,
  qualityLabel,
  qualityTone,
} from "../useDeviceDetail";

const props = withDefaults(
  defineProps<{
    device: Device;
    product: Product | null;
    site: Site | null;
    productError?: string;
    siteError?: string;
    latest: LatestReading[];
    latestLoading?: boolean;
    latestError?: string;
    lifecyclePending?: boolean;
    lifecycleError?: string;
  }>(),
  {
    productError: "",
    siteError: "",
    latestLoading: false,
    latestError: "",
    lifecyclePending: false,
    lifecycleError: "",
  },
);

const emit = defineEmits<{
  (event: "lifecycle", action: LifecycleAction): void;
  (event: "retry-latest"): void;
  (event: "retry-product"): void;
  (event: "retry-site"): void;
}>();

const auth = useAuthStore();

const sortedLatest = computed(() =>
  [...props.latest].sort((left, right) =>
    left.point_code.localeCompare(right.point_code),
  ),
);

const canActivate = computed(
  () =>
    props.device.lifecycle_status === "pre_registered" ||
    props.device.lifecycle_status === "disabled",
);
const canDisable = computed(() => props.device.lifecycle_status === "active");
const canRetire = computed(
  () =>
    props.device.lifecycle_status === "pre_registered" ||
    props.device.lifecycle_status === "active" ||
    props.device.lifecycle_status === "disabled",
);

const CONFIRM_COPY: Record<
  LifecycleAction,
  { title: string; message: string; type: "info" | "warning" }
> = {
  activate: {
    title: "激活设备",
    message: "确定激活设备「{name}」？设备将进入在用状态。",
    type: "info",
  },
  disable: {
    title: "停用设备",
    message: "确定停用设备「{name}」？停用后设备离线，无法写入遥测。",
    type: "warning",
  },
  retire: {
    title: "退役设备",
    message: "确定退役设备「{name}」？退役后不可恢复。",
    type: "warning",
  },
};

async function confirmAction(action: LifecycleAction): Promise<void> {
  if (props.lifecyclePending) return;
  const copy = CONFIRM_COPY[action];
  const confirmed = await confirmDestructive(
    copy.message.replace("{name}", props.device.name),
    copy.title,
    {
      type: copy.type,
      confirmButtonText: LIFECYCLE_ACTION_LABELS[action],
      cancelButtonText: "取消",
    },
  );
  if (!confirmed) return;
  emit("lifecycle", action);
}
</script>

<style scoped>
.tab-sections {
  display: grid;
  gap: var(--space-4);
}

.identity-list {
  display: grid;
  gap: 0;
  margin: 0;
}

.identity-row {
  display: grid;
  grid-template-columns: 96px minmax(0, 1fr);
  gap: 12px;
  align-items: center;
  padding: 8px 0;
  border-bottom: 1px solid var(--line);
}

.identity-row:last-child {
  border-bottom: 0;
}

.identity-row dt {
  color: var(--muted);
  font-size: 12px;
}

.identity-row dd {
  margin: 0;
  color: var(--ink);
  font-size: 12px;
  overflow-wrap: anywhere;
}

.entity-link {
  color: var(--blue);
  font-weight: 600;
}

.entity-link:hover {
  text-decoration: underline;
}

.reference-error {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-top: 5px;
  color: var(--red);
  font-size: 12px;
  line-height: 1.4;
}

.inline-retry {
  padding: 2px 8px;
  border: 1px solid color-mix(in srgb, var(--red) 30%, var(--line));
  border-radius: 6px;
  background: var(--card);
  color: var(--red);
  font-size: 12px;
  font-weight: 600;
}

.inline-retry:hover {
  background: color-mix(in srgb, var(--red) 6%, var(--card));
}

.mono {
  font-family: var(--font-mono);
}

.muted {
  color: var(--muted);
}

.table-scroll {
  overflow-x: auto;
}

.reading-table {
  min-width: 520px;
}

.reading-name {
  display: block;
  color: var(--ink);
  font-weight: 600;
}

.reading-code {
  display: block;
  color: var(--muted);
  font-size: 12px;
}

.reading-value {
  color: var(--ink);
  font-family: var(--font-mono);
  font-size: 14px;
  font-weight: 600;
}

.reading-unit {
  margin-left: 3px;
  color: var(--muted);
  font-size: 12px;
  font-weight: 400;
}

.action-hint,
.terminal-note {
  margin: 0 0 12px;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.6;
}

.terminal-note {
  margin: 0;
  color: var(--ink);
  font-weight: 600;
}

.action-error {
  margin: 0 0 12px;
  padding: 8px 11px;
  border: 1px solid color-mix(in srgb, var(--red) 25%, var(--line));
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--red) 5%, var(--card));
  color: var(--red);
  font-size: 12px;
  line-height: 1.5;
}

.action-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.pending-note {
  color: var(--muted);
  font-size: 12px;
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
