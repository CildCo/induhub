<template>
  <el-dialog
    v-model="visible"
    :title="`运行流程 · ${instanceName || ''}`"
    width="960px"
    destroy-on-close
    data-testid="collector-flow-dialog"
  >
    <p class="dialog-intro">
      这是平台按当前标签与协议生成的运行节点。节点只读；修改标签后重新部署即可更新流程。
    </p>

    <p v-if="loading" class="state" role="status">正在生成流程…</p>
    <p v-else-if="error" class="state is-error" role="alert">{{ error }}</p>
    <div v-else class="flow-body">
      <div class="graph-pane">
        <FlowGraph
          :nodes="flow?.nodes ?? []"
          :revision="flow?.revision"
          :selected-id="selected?.id ?? null"
          @select="selected = $event"
        />
      </div>
      <aside class="inspector" data-testid="flow-inspector">
        <template v-if="selected">
          <h3>{{ selected.name || selected.type }}</h3>
          <p class="inspector-type mono">{{ selected.type }}</p>
          <dl>
            <div
              v-for="item in details"
              :key="item.key"
              class="detail-item"
            >
              <dt>{{ item.key }}</dt>
              <dd class="mono">{{ item.value }}</dd>
            </div>
          </dl>
          <p v-if="details.length === 0" class="inspector-empty">
            该节点没有额外配置。
          </p>
        </template>
        <p v-else class="inspector-empty">点击左侧节点查看配置。</p>
      </aside>
    </div>

    <template #footer>
      <button
        type="button"
        class="foot-button"
        data-testid="collector-flow-export"
        :disabled="!flow"
        @click="exportFlow"
      >
        导出 flow.json
      </button>
      <el-button @click="visible = false">关闭</el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import FlowGraph from "../../components/collectors/FlowGraph.vue";
import {
  collectorsApi,
  type FlowNode,
  type InstanceFlow,
} from "../../api/collectors";
import { errorMessage, isAbortError } from "../../api/errors";

const props = defineProps<{
  modelValue: boolean;
  instanceId: number | null;
  instanceName?: string;
}>();

const emit = defineEmits<{
  (event: "update:modelValue", value: boolean): void;
}>();

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit("update:modelValue", value),
});

const flow = ref<InstanceFlow | null>(null);
const selected = ref<FlowNode | null>(null);
const loading = ref(false);
const error = ref("");

let controller: AbortController | null = null;

const HIDDEN_KEYS = new Set(["id", "type", "wires", "x", "y", "z"]);

const details = computed(() => {
  if (!selected.value) return [];
  return Object.entries(selected.value)
    .filter(([key]) => !HIDDEN_KEYS.has(key))
    .map(([key, value]) => ({
      key,
      value:
        typeof value === "string" || typeof value === "number" ||
        typeof value === "boolean"
          ? String(value)
          : JSON.stringify(value),
    }));
});

async function load(): Promise<void> {
  if (props.instanceId === null) return;
  controller?.abort();
  const request = new AbortController();
  controller = request;
  loading.value = true;
  error.value = "";
  selected.value = null;
  try {
    const result = await collectorsApi.flow(props.instanceId, request.signal);
    if (request.signal.aborted) return;
    flow.value = result;
  } catch (reason) {
    if (isAbortError(reason) || request.signal.aborted) return;
    error.value = `流程加载失败：${errorMessage(reason)}`;
    flow.value = null;
  } finally {
    if (controller === request) loading.value = false;
  }
}

function exportFlow(): void {
  if (!flow.value) return;
  const blob = new Blob([JSON.stringify(flow.value, null, 2)], {
    type: "application/json",
  });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `flow-${props.instanceId ?? "instance"}.json`;
  anchor.click();
  URL.revokeObjectURL(url);
}

watch(
  () => props.modelValue,
  (open) => {
    if (open) {
      flow.value = null;
      void load();
    }
  },
);
</script>

<style scoped>
.dialog-intro {
  margin: 0 0 12px;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.6;
}

.state {
  margin: 0;
  padding: 18px 0;
  color: var(--muted);
  font-size: 12px;
}

.state.is-error {
  color: var(--red);
}

.flow-body {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 260px;
  gap: 14px;
  align-items: start;
}

.graph-pane {
  min-width: 0;
}

.inspector {
  min-height: 160px;
  padding: 12px;
  border: 1px solid var(--line-soft);
  border-radius: var(--radius);
  background: var(--surface-muted);
}

.inspector h3 {
  margin: 0;
  color: var(--ink);
  font-size: 13px;
  font-weight: 650;
}

.inspector-type {
  margin: 3px 0 10px;
  color: var(--faint);
  font-size: 12px;
}

.inspector dl {
  display: flex;
  margin: 0;
  flex-direction: column;
  gap: 7px;
}

.detail-item dt {
  color: var(--muted);
  font-size: 12px;
}

.detail-item dd {
  margin: 1px 0 0;
  overflow-wrap: anywhere;
  color: var(--ink);
  font-size: 12px;
}

.inspector-empty {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.6;
}

.foot-button {
  margin-right: 8px;
  padding: 6px 12px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--card);
  color: var(--ink);
  font: inherit;
  font-size: 12px;
}

.foot-button:hover:not(:disabled) {
  border-color: var(--blue);
  color: var(--blue);
}

.mono {
  font-family: var(--font-mono);
}

@media (max-width: 860px) {
  .flow-body {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
