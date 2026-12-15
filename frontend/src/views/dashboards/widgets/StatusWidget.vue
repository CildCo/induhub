<template>
  <div class="status">
    <span class="status-pill" :class="online ? 'is-online' : 'is-offline'">
      <span class="status-dot" aria-hidden="true" />
      {{ online ? "在线" : "离线" }}
    </span>

    <span class="status-device">{{ deviceLabel }}</span>

    <span class="status-seen">
      <template v-if="lastSeen">最后上报 {{ relative }}</template>
      <template v-else>暂无上报记录</template>
    </span>
    <span v-if="lastSeen" class="status-abs">{{ absolute }}</span>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { numericId, parseTime } from "../../../composables/useWidgetData";
import { clockTime, relativeTime } from "./util";

const props = defineProps<{
  config: Record<string, unknown>;
  lastSeen: string | null;
}>();

const now = ref(Date.now());
let timer: ReturnType<typeof setInterval> | null = null;

const online = computed(() => {
  const ms = parseTime(props.lastSeen);
  return ms !== null && now.value - ms <= 90_000;
});

const deviceLabel = computed(() => {
  const id = numericId(props.config.device_id);
  return id === null ? "未绑定设备" : `设备 #${id}`;
});

const relative = computed(() => relativeTime(props.lastSeen, now.value));
const absolute = computed(() => clockTime(props.lastSeen));

onMounted(() => {
  timer = setInterval(() => {
    now.value = Date.now();
  }, 10_000);
});

onBeforeUnmount(() => {
  if (timer !== null) clearInterval(timer);
  timer = null;
});
</script>

<style scoped>
.status {
  display: flex;
  min-width: 0;
  min-height: 0;
  flex: 1;
  flex-direction: column;
  align-items: flex-start;
  justify-content: center;
  gap: 6px;
}

.status-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 12px;
  border: 1px solid var(--line);
  border-radius: 999px;
  font-size: 13px;
  font-weight: 700;
  letter-spacing: 0.03em;
}

.status-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: currentColor;
}

.status-pill.is-online {
  border-color: color-mix(in srgb, var(--green) 36%, var(--line));
  background: color-mix(in srgb, var(--green) 10%, var(--card));
  color: var(--green);
}

.status-pill.is-offline {
  border-color: color-mix(in srgb, var(--muted) 34%, var(--line));
  background: color-mix(in srgb, var(--muted) 7%, var(--card));
  color: var(--muted);
}

.status-device {
  overflow: hidden;
  max-width: 100%;
  color: var(--ink);
  font-family: var(--font-mono);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.status-seen {
  color: var(--muted);
  font-size: 12px;
}

.status-abs {
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: 12px;
}
</style>
