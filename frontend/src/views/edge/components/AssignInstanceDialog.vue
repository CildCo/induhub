<template>
  <el-dialog
    :model-value="modelValue"
    title="分配驱动实例"
    width="560px"
    :close-on-click-modal="false"
    data-testid="assign-instance-dialog"
    @update:model-value="onDialogUpdate"
    @closed="reset"
  >
    <div class="assign-body">
      <p class="dialog-hint">
        选择要分配到节点
        <code class="mono">{{ nodeCode }}</code>
        的驱动实例。已分配到其他节点的实例不会出现在列表中。
      </p>

      <p v-if="formError" class="form-error" role="alert">{{ formError }}</p>

      <p v-if="loading" class="state-note" role="status">
        正在加载驱动实例…
      </p>
      <p v-else-if="error" class="form-error" role="alert">{{ error }}</p>

      <template v-else>
        <p v-if="candidates.length === 0" class="state-note">
          没有可分配的驱动实例。请先在“连接”页创建实例，或先解绑其他节点上的实例。
        </p>
        <ul v-else class="instance-options" aria-label="可分配的驱动实例">
          <li v-for="instance in candidates" :key="instance.id">
            <el-radio
              v-model="selectedId"
              :value="instance.id"
              class="instance-option"
              :data-testid="`assign-instance-option-${instance.id}`"
            >
              <span class="instance-name">{{ instance.name }}</span>
              <span class="muted mono">#{{ instance.id }}</span>
              <StatusPill
                :label="statusLabel(instance.status)"
                :tone="statusTone(instance.status)"
              />
            </el-radio>
          </li>
        </ul>

        <template v-if="assignedHere.length > 0">
          <h3 class="group-title">已分配到本节点</h3>
          <ul class="instance-options is-assigned">
            <li
              v-for="instance in assignedHere"
              :key="instance.id"
              class="instance-option"
            >
              <span class="instance-name">{{ instance.name }}</span>
              <span class="muted mono">#{{ instance.id }}</span>
              <span class="assigned-badge">已分配</span>
            </li>
          </ul>
        </template>
      </template>
    </div>

    <template #footer>
      <el-button :disabled="saving" @click="close">取消</el-button>
      <el-button
        type="primary"
        :loading="saving"
        :disabled="selectedId === null || saving"
        data-testid="assign-instance-save"
        @click="save"
      >
        分配
      </el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import StatusPill from "../../../components/bento/StatusPill.vue";
import { edgeApi, type EdgeNode } from "../../../api/edge";
import { errorMessage } from "../../../api/errors";
import type { DriverInstance } from "../../../api/d3";

type StatusTone = "online" | "offline" | "warning" | "error" | "neutral";

const props = defineProps<{
  modelValue: boolean;
  nodeId: number;
  nodeCode: string;
  instances: DriverInstance[];
  loading?: boolean;
  error?: string;
}>();

const emit = defineEmits<{
  (event: "update:modelValue", value: boolean): void;
  (event: "assigned", node: EdgeNode): void;
}>();

const selectedId = ref<number | null>(null);
const saving = ref(false);
const formError = ref("");

const candidates = computed(() =>
  props.instances.filter((instance) => instance.edge_node_id === null),
);

const assignedHere = computed(() =>
  props.instances.filter((instance) => instance.edge_node_id === props.nodeId),
);

watch(
  () => props.modelValue,
  (open) => {
    if (open) {
      selectedId.value = null;
      formError.value = "";
    }
  },
);

function reset(): void {
  selectedId.value = null;
  formError.value = "";
  saving.value = false;
}

function onDialogUpdate(value: boolean): void {
  if (!value) close();
}

function close(): void {
  emit("update:modelValue", false);
}

function statusLabel(status: string): string {
  switch (status) {
    case "running":
    case "connected":
      return "运行中";
    case "error":
    case "failed":
      return "异常";
    case "stopped":
    case "inactive":
      return "已停止";
    default:
      return status || "未知";
  }
}

function statusTone(status: string): StatusTone {
  switch (status) {
    case "running":
    case "connected":
      return "online";
    case "error":
    case "failed":
      return "error";
    case "stopped":
    case "inactive":
      return "offline";
    default:
      return "warning";
  }
}

async function save(): Promise<void> {
  if (selectedId.value === null || saving.value) return;
  formError.value = "";
  saving.value = true;
  try {
    const updated = await edgeApi.assignInstance(props.nodeId, selectedId.value);
    emit("assigned", updated);
    emit("update:modelValue", false);
  } catch (reason) {
    formError.value = `分配失败：${errorMessage(reason)}`;
  } finally {
    saving.value = false;
  }
}
</script>

<style scoped>
.assign-body {
  display: grid;
  gap: 12px;
}

.dialog-hint {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.55;
}

.dialog-hint code {
  padding: 1px 5px;
  border: 1px solid var(--line);
  border-radius: 5px;
}

.form-error {
  margin: 0;
  color: var(--red);
  font-size: 12px;
  line-height: 1.5;
}

.state-note {
  margin: 0;
  padding: 12px;
  border: 1px dashed var(--line);
  border-radius: 10px;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.5;
}

.instance-options {
  display: grid;
  gap: 6px;
  max-height: 300px;
  padding: 0;
  margin: 0;
  overflow-y: auto;
  list-style: none;
}

.instance-option {
  display: flex;
  width: 100%;
  height: auto;
  margin: 0;
  align-items: center;
  gap: 9px;
  padding: 8px 10px;
  border: 1px solid var(--line);
  border-radius: 9px;
  background: var(--card);
  font-size: 12px;
  cursor: pointer;
}

.instance-option :deep(.el-radio__label) {
  display: flex;
  flex: 1;
  min-width: 0;
  align-items: center;
  gap: 9px;
  padding-left: 0;
}

.instance-option :deep(.el-radio__input) {
  margin-right: 0;
}

.instance-options.is-assigned .instance-option {
  cursor: default;
  background: var(--surface-muted);
}

.instance-option.is-checked {
  border-color: color-mix(in srgb, var(--blue) 35%, var(--line));
  background: color-mix(in srgb, var(--blue) 6%, #ffffff);
}

.instance-name {
  min-width: 0;
  overflow: hidden;
  color: var(--ink);
  font-weight: 550;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.instance-option .status-pill {
  margin-left: auto;
}

.assigned-badge {
  margin-left: auto;
  padding: 2px 8px;
  border: 1px solid var(--line);
  border-radius: 999px;
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
}

.group-title {
  margin: 4px 0 0;
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.06em;
  text-transform: uppercase;
}

.muted {
  color: var(--muted);
}

.mono {
  font-family: var(--font-mono);
}
</style>
