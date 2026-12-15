<template>
  <div class="commissioning-view">
    <div v-if="showEndpoints" class="endpoint-block">
      <p class="card-note">
        按设备支持的协议复制端点，填入设备侧配置后等待首次上行数据。
      </p>
      <div class="endpoint-list">
        <div
          v-for="endpoint in endpoints"
          :key="endpoint.key"
          class="endpoint-row"
          :data-testid="`commissioning-endpoint-${endpoint.key}`"
        >
          <div class="endpoint-main">
            <p class="endpoint-label">{{ endpoint.label }}</p>
            <code class="endpoint-value mono">{{ endpoint.value }}</code>
          </div>
          <AppButton
            type="button"
            :data-testid="`commissioning-copy-${endpoint.key}`"
            @click="copyEndpoint(endpoint.key, endpoint.value)"
            size="md"
          >
            {{ copiedKey === endpoint.key ? "已复制" : "复制" }}
          </AppButton>
        </div>
      </div>
      <p v-if="copyError" class="inline-note" role="alert">
        {{ copyError }}
      </p>
    </div>

    <div v-if="showChecks" class="check-block">
      <ul class="check-list">
        <li
          v-for="check in checks"
          :key="check.key"
          class="check-row"
          :data-testid="`commissioning-check-${check.key}`"
        >
          <span class="check-label">{{ check.label }}</span>
          <StatusText
            :label="check.pass ? '通过' : '未通过'"
            :tone="check.pass ? 'online' : 'offline'"
          />
        </li>
      </ul>
      <p v-if="allPassed" class="check-note pass">
        五项检查均已通过，设备已完成接入闭环。
      </p>
      <p v-else class="check-note">
        未通过表示平台尚未观测到对应数据，并不代表设备故障；完成凭据签发、首次遥测、命令回环或影子更新后会自动变为通过。
      </p>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from "vue";
import { AppButton } from "../../components/ui";
import StatusText from "../../components/common/StatusText.vue";
import type { CommissioningSummary } from "../../api/d2";

/**
 * Endpoint and first-traffic checks for the commissioning tab and the
 * post-onboarding connectivity drawer. `section` keeps the tab's two-card
 * layout while the drawer renders both blocks together.
 */
const props = withDefaults(
  defineProps<{
    summary: CommissioningSummary | null;
    section?: "endpoints" | "checks" | "all";
  }>(),
  {
    section: "all",
  },
);

const CHECK_LABELS = [
  { key: "active", label: "启用" },
  { key: "credential", label: "凭据" },
  { key: "telemetry", label: "遥测" },
  { key: "command", label: "命令" },
  { key: "shadow", label: "影子" },
] as const;

const showEndpoints = computed(
  () => props.section === "endpoints" || props.section === "all",
);
const showChecks = computed(
  () => props.section === "checks" || props.section === "all",
);

const copiedKey = ref("");
const copyError = ref("");
let copyTimer: ReturnType<typeof setTimeout> | null = null;

const endpoints = computed(() => {
  const summary = props.summary;
  if (!summary) return [];
  return [
    {
      key: "http_ingest",
      label: "HTTP 写入地址",
      value: summary.endpoints.http_ingest,
    },
    {
      key: "mqtt_topic",
      label: "MQTT 主题（含租户前缀）",
      value: summary.endpoints.mqtt_topic,
    },
    {
      key: "mqtt_unqualified_topic",
      label: "MQTT 主题（无租户前缀）",
      value: summary.endpoints.mqtt_unqualified_topic,
    },
  ];
});

const checks = computed(() => {
  const summary = props.summary;
  if (!summary) return [];
  return CHECK_LABELS.map((check) => ({
    key: check.key,
    label: check.label,
    pass: summary.checks[check.key],
  }));
});

const allPassed = computed(
  () => checks.value.length > 0 && checks.value.every((check) => check.pass),
);

function fallbackCopy(value: string): boolean {
  const textarea = document.createElement("textarea");
  textarea.value = value;
  textarea.setAttribute("readonly", "");
  textarea.style.position = "fixed";
  textarea.style.top = "-9999px";
  textarea.style.opacity = "0";
  document.body.appendChild(textarea);
  textarea.select();
  textarea.setSelectionRange(0, textarea.value.length);
  let ok = false;
  try {
    ok = document.execCommand("copy");
  } catch {
    ok = false;
  }
  document.body.removeChild(textarea);
  return ok;
}

async function copyEndpoint(key: string, value: string): Promise<void> {
  copyError.value = "";
  let ok = false;
  if (navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(value);
      ok = true;
    } catch {
      ok = false;
    }
  }
  if (!ok) ok = fallbackCopy(value);
  if (!ok) {
    copyError.value = "复制失败，请手动选择端点后复制。";
    return;
  }
  copiedKey.value = key;
  if (copyTimer !== null) clearTimeout(copyTimer);
  copyTimer = setTimeout(() => {
    copiedKey.value = "";
    copyTimer = null;
  }, 2000);
}

onBeforeUnmount(() => {
  if (copyTimer !== null) clearTimeout(copyTimer);
});
</script>

<style scoped>
.commissioning-view {
  display: grid;
  gap: var(--space-4);
}

.card-note {
  margin: 0 0 12px;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.5;
}

.endpoint-list {
  display: grid;
  gap: 8px;
}

.endpoint-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 9px 0;
  border-bottom: 1px solid var(--line-soft);
}

.endpoint-row:last-child {
  border-bottom: 0;
}

.endpoint-main {
  min-width: 0;
}

.endpoint-label {
  margin: 0 0 3px;
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
}

.endpoint-value {
  display: block;
  color: var(--ink);
  font-size: 12px;
  overflow-wrap: anywhere;
}

.check-list {
  display: grid;
  gap: 0;
  padding: 0;
  margin: 0;
  list-style: none;
}

.check-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 9px 0;
  border-bottom: 1px solid var(--line);
}

.check-row:last-child {
  border-bottom: 0;
}

.check-label {
  color: var(--ink);
  font-size: 12px;
  font-weight: 600;
}

.check-note {
  margin: 12px 0 0;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.6;
}

.check-note.pass {
  color: var(--green, #15803d);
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
</style>
