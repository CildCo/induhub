<template>
  <section
    class="handoff"
    data-testid="device-credential-handoff"
    aria-labelledby="device-handoff-title"
  >
    <header class="handoff-head">
      <div>
        <p class="handoff-kicker">一次性接入信息</p>
        <h3 id="device-handoff-title" class="handoff-title">
          设备 {{ deviceCode }} 已创建
        </h3>
      </div>
      <el-button
        type="primary"
        data-testid="device-handoff-copy"
        @click="copyAll"
      >
        {{ copied ? "已复制" : "复制全部" }}
      </el-button>
    </header>

    <p class="handoff-note">
      密钥仅显示一次，请现在保存；关闭后无法再次查看，也不会写入日志或本地存储。
    </p>
    <p v-if="credentialError" class="handoff-error" role="alert">
      {{ credentialError }}
    </p>

    <dl class="handoff-list">
      <div class="handoff-row">
        <dt>设备编码</dt>
        <dd><code class="mono">{{ deviceCode }}</code></dd>
      </div>
      <div class="handoff-row">
        <dt>HTTP 写入地址</dt>
        <dd><code class="mono">{{ httpIngest || "—" }}</code></dd>
      </div>
      <div class="handoff-row">
        <dt>MQTT 主题</dt>
        <dd><code class="mono">{{ mqttTopic || "—" }}</code></dd>
      </div>
      <div class="handoff-row secret-row">
        <dt>设备密钥</dt>
        <dd>
          <code v-if="secret" class="mono secret" data-testid="device-handoff-secret">{{ secret }}</code>
          <span v-else class="muted">未创建凭据，可在设备详情页的凭证面板补发。</span>
        </dd>
      </div>
    </dl>

    <p v-if="copyError" class="handoff-error" role="alert">{{ copyError }}</p>

    <footer class="handoff-footer">
      <el-button
        type="primary"
        data-testid="device-handoff-ack"
        @click="$emit('ack')"
      >
        我已保存
      </el-button>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { onBeforeUnmount, ref } from "vue";

/**
 * One-time handoff after onboarding. The secret arrives as a prop, is copied
 * through the clipboard when the user asks, and is never persisted or logged.
 * The parent owns and clears it when the card is acknowledged.
 */
const props = withDefaults(
  defineProps<{
    deviceCode: string;
    httpIngest?: string;
    mqttTopic?: string;
    secret?: string;
    credentialError?: string;
  }>(),
  {
    httpIngest: "",
    mqttTopic: "",
    secret: "",
    credentialError: "",
  },
);

defineEmits<{
  (event: "ack"): void;
}>();

const copied = ref(false);
const copyError = ref("");
let resetTimer: ReturnType<typeof setTimeout> | null = null;

onBeforeUnmount(() => {
  if (resetTimer !== null) clearTimeout(resetTimer);
});

function handoffText(): string {
  const lines = [
    `设备编码: ${props.deviceCode}`,
    `HTTP 写入地址: ${props.httpIngest || "—"}`,
    `MQTT 主题: ${props.mqttTopic || "—"}`,
  ];
  if (props.secret) lines.push(`设备密钥: ${props.secret}`);
  return lines.join("\n");
}

/** Selection-based fallback for browsers without the async clipboard API. */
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

async function copyAll(): Promise<void> {
  copyError.value = "";
  const value = handoffText();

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
    copied.value = false;
    copyError.value = "复制失败，请手动选择密钥后复制。";
    return;
  }

  copied.value = true;
  if (resetTimer !== null) clearTimeout(resetTimer);
  resetTimer = setTimeout(() => {
    copied.value = false;
    resetTimer = null;
  }, 2000);
}
</script>

<style scoped>
.handoff {
  display: grid;
  gap: var(--space-3);
  padding: var(--space-4);
  border: 1px solid color-mix(in srgb, var(--blue) 28%, var(--line));
  border-radius: var(--radius);
  background: color-mix(in srgb, var(--blue) 4%, var(--card));
}

.handoff-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
}

.handoff-kicker {
  margin: 0 0 2px;
  color: var(--blue);
  font-size: 12px;
  font-weight: 600;
}

.handoff-title {
  margin: 0;
  color: var(--ink);
  font-size: 14px;
}

.handoff-note {
  margin: 0;
  color: var(--amber);
  font-size: 12px;
  line-height: 1.5;
}

.handoff-error {
  margin: 0;
  color: var(--red);
  font-size: 12px;
  line-height: 1.5;
}

.handoff-list {
  display: grid;
  gap: 0;
  margin: 0;
}

.handoff-row {
  display: grid;
  grid-template-columns: 120px minmax(0, 1fr);
  gap: 12px;
  align-items: center;
  padding: 8px 0;
  border-bottom: 1px solid var(--line-soft);
}

.handoff-row:last-child {
  border-bottom: 0;
}

.handoff-row dt {
  color: var(--muted);
  font-size: 12px;
}

.handoff-row dd {
  margin: 0;
  min-width: 0;
  overflow-wrap: anywhere;
}

.handoff-row code {
  font-size: 12px;
}

.secret {
  padding: 2px 6px;
  border: 1px solid var(--line);
  border-radius: 6px;
  background: color-mix(in srgb, var(--muted) 6%, var(--card));
}

.handoff-footer {
  display: flex;
  justify-content: flex-end;
}

.mono {
  font-family: var(--font-mono);
}

.muted {
  color: var(--muted);
  font-size: 12px;
}
</style>
