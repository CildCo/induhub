<template>
  <div class="command" data-testid="command-widget">
    <button
      type="button"
      class="command-button"
      :class="stateClass"
      :style="{ '--hold-ms': `${holdMs}ms` }"
      :data-state="state"
      data-testid="command-button"
      :disabled="!enabled"
      :aria-label="ariaLabel"
      @pointerdown.prevent="startHold"
      @pointerup="cancelHold"
      @pointerleave="cancelHold"
      @pointercancel="cancelHold"
      @keydown.space.prevent="startHold"
      @keyup.space.prevent="cancelHold"
      @keydown.enter.prevent="startHold"
      @keyup.enter.prevent="cancelHold"
      @contextmenu.prevent
    >
      <span class="command-label">{{ labelText }}</span>
      <span class="command-hint">{{ hintText }}</span>
      <span class="hold-fill" aria-hidden="true" />
    </button>
    <p
      v-if="errorText"
      class="command-error"
      role="alert"
      data-testid="command-error"
    >
      {{ errorText }}
    </p>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { devicesApi } from "../../../api/d2";
import { errorMessage } from "../../../api/errors";
import {
  asString,
  numericId,
  type WidgetMode,
} from "../../../composables/useWidgetData";
import { useAuthStore } from "../../../stores/auth";
import { asNumber } from "./util";

type CommandState = "idle" | "holding" | "sending" | "sent" | "failed";

/**
 * Hold-to-confirm command button. Holding for `hold_ms` sends the command;
 * releasing earlier cancels it. A fresh idempotency key is generated for every
 * attempt so a retry is never deduplicated against an earlier one.
 */
const props = withDefaults(
  defineProps<{
    config: Record<string, unknown>;
    mode?: WidgetMode;
  }>(),
  { mode: "auth" },
);

const auth = useAuthStore();

const state = ref<CommandState>("idle");
const errorText = ref("");
let holdTimer: ReturnType<typeof setTimeout> | null = null;
let sentTimer: ReturnType<typeof setTimeout> | null = null;

const deviceId = computed(() => numericId(props.config.device_id));
const service = computed(() => asString(props.config.service));
const label = computed(() => asString(props.config.label) || "执行");

const holdMs = computed(() => {
  const value = asNumber(props.config.hold_ms, 800);
  if (!Number.isFinite(value)) return 800;
  return Math.min(10_000, Math.max(100, Math.round(value)));
});

const params = computed<Record<string, unknown>>(() => {
  const value = props.config.params;
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
});

const canWrite = computed(
  () => props.mode !== "public" && auth.can("device.command.write"),
);

const enabled = computed(
  () =>
    canWrite.value &&
    deviceId.value !== null &&
    service.value !== "" &&
    state.value !== "sending",
);

const labelText = computed(() => {
  switch (state.value) {
    case "holding":
      return "继续按住";
    case "sending":
      return "下发中…";
    case "sent":
      return "已下发";
    case "failed":
      return "重试";
    default:
      return label.value;
  }
});

const holdSeconds = computed(() => (holdMs.value / 1000).toFixed(1));

const hintText = computed(() => {
  if (!canWrite.value) {
    return props.mode === "public" ? "只读分享不可下发" : "无下发权限";
  }
  if (deviceId.value === null || service.value === "") {
    return "未配置设备或服务";
  }
  switch (state.value) {
    case "holding":
      return "松开取消";
    case "sending":
      return "等待平台响应";
    case "sent":
      return "命令已进入队列";
    case "failed":
      return "按住重新下发";
    default:
      return `按住 ${holdSeconds.value} 秒执行`;
  }
});

const ariaLabel = computed(
  () => `${label.value}（按住 ${holdSeconds.value} 秒确认）`,
);

const stateClass = computed(() => ({
  "is-holding": state.value === "holding",
  "is-sending": state.value === "sending",
  "is-sent": state.value === "sent",
  "is-failed": state.value === "failed",
}));

function clearHoldTimer(): void {
  if (holdTimer !== null) {
    clearTimeout(holdTimer);
    holdTimer = null;
  }
}

function clearSentTimer(): void {
  if (sentTimer !== null) {
    clearTimeout(sentTimer);
    sentTimer = null;
  }
}

function newIdempotencyKey(): string {
  if (
    typeof crypto !== "undefined" &&
    typeof crypto.randomUUID === "function"
  ) {
    return crypto.randomUUID();
  }
  return `cmd-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

function startHold(event?: Event): void {
  if (!enabled.value) return;
  // Holding a key repeats keydown; only the first press starts the timer.
  if (event instanceof KeyboardEvent && event.repeat) return;
  // Ignore secondary mouse buttons; keyboard events carry no button.
  if (event instanceof PointerEvent && event.button !== 0) return;
  if (state.value === "sent" || state.value === "failed") {
    errorText.value = "";
  }
  clearHoldTimer();
  clearSentTimer();
  state.value = "holding";
  holdTimer = setTimeout(() => {
    holdTimer = null;
    void send();
  }, holdMs.value);
}

function cancelHold(): void {
  if (state.value !== "holding") return;
  clearHoldTimer();
  state.value = "idle";
}

async function send(): Promise<void> {
  const id = deviceId.value;
  if (!canWrite.value || id === null || !service.value) {
    state.value = "idle";
    return;
  }
  state.value = "sending";
  errorText.value = "";
  try {
    await devicesApi.createCommand(
      id,
      { service: service.value, params: params.value },
      newIdempotencyKey(),
    );
    state.value = "sent";
    clearSentTimer();
    sentTimer = setTimeout(() => {
      sentTimer = null;
      if (state.value === "sent") state.value = "idle";
    }, 3000);
  } catch (reason) {
    state.value = "failed";
    errorText.value = `下发失败：${errorMessage(reason)}`;
  }
}

watch(
  () => [deviceId.value, service.value] as const,
  () => {
    clearHoldTimer();
    clearSentTimer();
    state.value = "idle";
    errorText.value = "";
  },
);

onBeforeUnmount(() => {
  clearHoldTimer();
  clearSentTimer();
});
</script>

<style scoped>
.command {
  display: flex;
  min-width: 0;
  min-height: 0;
  flex: 1;
  flex-direction: column;
  justify-content: center;
  gap: 6px;
}

.command-button {
  position: relative;
  display: flex;
  width: 100%;
  min-height: 56px;
  flex: 1;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 3px;
  padding: 10px 14px;
  overflow: hidden;
  border: 1px solid color-mix(in srgb, var(--green) 45%, var(--line));
  border-radius: 12px;
  background: color-mix(in srgb, var(--green) 8%, var(--card));
  color: var(--green);
  touch-action: none;
  user-select: none;
  transition:
    border-color 150ms ease,
    background 150ms ease,
    color 150ms ease;
}

.command-button:hover:not(:disabled) {
  background: color-mix(in srgb, var(--green) 14%, var(--card));
}

.command-button:disabled {
  opacity: 0.55;
}

.command-button.is-holding {
  border-color: var(--green);
  background: color-mix(in srgb, var(--green) 18%, var(--card));
}

.command-button.is-sending {
  border-color: color-mix(in srgb, var(--blue) 55%, var(--line));
  background: color-mix(in srgb, var(--blue) 12%, var(--card));
  color: var(--blue);
}

.command-button.is-sent {
  border-color: var(--green);
  color: var(--green);
}

.command-button.is-failed {
  border-color: color-mix(in srgb, var(--red) 55%, var(--line));
  background: color-mix(in srgb, var(--red) 8%, var(--card));
  color: var(--red);
}

.command-label {
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 0.02em;
}

.command-hint {
  color: var(--muted);
  font-size: 12px;
  line-height: 1.3;
}

.is-holding .command-hint,
.is-sending .command-hint {
  color: currentColor;
  opacity: 0.85;
}

.hold-fill {
  position: absolute;
  bottom: 0;
  left: 0;
  width: 100%;
  height: 4px;
  background: var(--green);
  transform: scaleX(0);
  transform-origin: left center;
}

.is-holding .hold-fill {
  transform: scaleX(1);
  transition: transform var(--hold-ms, 800ms) linear;
}

.command-error {
  margin: 0;
  color: var(--red);
  font-size: 12px;
  line-height: 1.4;
  overflow-wrap: anywhere;
}

@media (prefers-reduced-motion: reduce) {
  .command-button {
    transition: none;
  }

  .is-holding .hold-fill {
    transition: none;
  }
}
</style>
