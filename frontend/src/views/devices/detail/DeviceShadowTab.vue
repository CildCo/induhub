<template>
  <div data-testid="device-shadow">
    <div class="tab-sections">
      <BentoCard variant="section" title="影子状态">
        <div v-if="loading && !shadow" class="shadow-skeleton" role="status">
          <span
            v-for="line in 5"
            :key="line"
            class="skeleton-bar"
            :style="{ width: ['94%', '82%', '88%', '70%', '76%'][line - 1] }"
          />
          <span class="sr-only">正在加载影子数据</span>
        </div>

        <div v-else-if="error && !shadow" class="inline-error" role="alert">
          <span>{{ error }}</span>
          <AppButton type="button" @click="$emit('retry')" size="md">
            重试
          </AppButton>
        </div>

        <p v-else-if="!shadow" class="state-block" data-testid="shadow-empty">
          暂无影子数据
        </p>

        <template v-else>
          <div v-if="error" class="inline-error" role="alert">
            <span>{{ error }}</span>
            <AppButton type="button" @click="$emit('retry')" size="md">
              重试
            </AppButton>
          </div>

          <p class="legend" data-testid="shadow-legend">
            上报值由设备写入且只读；期望值由平台写入；差值表示尚未被设备上报的期望键。
          </p>

          <p class="meta-line" data-testid="shadow-meta">
            <span class="mono" data-testid="shadow-version">
              版本 {{ shadow.version }}
            </span>
            <span>更新于 {{ formatReadingTime(shadow.updated_at) }}</span>
          </p>

          <div class="panels">
            <section class="panel" data-testid="shadow-reported">
              <header class="panel-head">
                <h3>上报值</h3>
                <span class="badge">设备写入 · 只读</span>
              </header>
              <pre class="json-block" data-testid="shadow-reported-json">{{
                prettyJson(shadow.reported)
              }}</pre>
            </section>

            <section class="panel" data-testid="shadow-desired">
              <header class="panel-head">
                <h3>期望值</h3>
                <span class="badge">平台写入</span>
              </header>
              <pre class="json-block" data-testid="shadow-desired-json">{{
                prettyJson(shadow.desired)
              }}</pre>
            </section>

            <section class="panel" data-testid="shadow-delta">
              <header class="panel-head">
                <h3>差值</h3>
                <span class="badge">设备尚未上报</span>
              </header>
              <p
                v-if="deltaEmpty"
                class="delta-equal"
                data-testid="shadow-delta-equal"
              >
                期望值与上报值一致
              </p>
              <pre v-else class="json-block" data-testid="shadow-delta-json">{{
                prettyJson(shadow.delta)
              }}</pre>
            </section>
          </div>
        </template>
      </BentoCard>

      <BentoCard variant="section"
        v-if="shadow && auth.can('device.device.write')"
        title="期望值编辑"
      >
        <div class="editor-wrap" data-testid="shadow-editor">
          <p
            v-if="readOnlyReason"
            class="disabled-note"
            role="status"
            data-testid="shadow-disabled-reason"
          >
            {{ readOnlyReason }}
          </p>

          <div v-if="useForm" class="param-form" data-testid="shadow-form">
            <div
              v-for="field in properties"
              :key="field.key"
              class="param-field"
            >
              <label class="control-label" :for="`shadow-${field.key}`">
                {{ field.name }}
                <span v-if="field.unit" class="param-unit">（{{ field.unit }}）</span>
              </label>
              <el-select
                v-if="field.type === 'boolean'"
                :id="`shadow-${field.key}`"
                v-model="formValues[field.key]"
                clearable
                placeholder="未设置"
                :disabled="readOnly"
                :data-testid="`shadow-field-${field.key}`"
              >
                <el-option label="是" value="true" />
                <el-option label="否" value="false" />
              </el-select>
              <el-select
                v-else-if="field.type === 'enum' && field.values?.length"
                :id="`shadow-${field.key}`"
                v-model="formValues[field.key]"
                clearable
                placeholder="未设置"
                :disabled="readOnly"
                :data-testid="`shadow-field-${field.key}`"
              >
                <el-option
                  v-for="value in field.values"
                  :key="value"
                  :label="value"
                  :value="value"
                />
              </el-select>
              <el-input
                v-else
                :id="`shadow-${field.key}`"
                v-model="formValues[field.key]"
                placeholder="未设置"
                :disabled="readOnly"
                :data-testid="`shadow-field-${field.key}`"
              />
            </div>
          </div>
          <JsonEditor
            v-else
            v-model="draft"
            label="期望值（JSON 对象）"
            :rows="10"
            placeholder='{"mode":"auto"}'
            :disabled="readOnly"
            @parse-error="syntaxError = $event"
          />
          <AppButton
            v-if="properties.length > 0"
            type="button"
            data-testid="shadow-advanced"
            @click="advanced = !advanced"
            variant="ghost" size="sm"
            class="form-toggle"
          >
            {{ useForm ? "高级：直接编辑 JSON" : "用表单填写期望值" }}
          </AppButton>

          <p
            v-if="displayedError"
            class="form-error"
            role="alert"
            data-testid="shadow-editor-error"
          >
            {{ displayedError }}
          </p>

          <div class="action-row">
            <AppButton
              type="button"
              data-testid="save-desired"
              :disabled="saving || loading || readOnly"
              @click="submitDesired"
              variant="primary" size="md"
            >
              保存期望值
            </AppButton>
            <AppButton
              type="button"
              data-testid="clear-desired"
              :disabled="saving || loading || !canClear || readOnly"
              @click="clearDesired"
              size="md"
            >
              清空期望值
            </AppButton>
            <span v-if="saving" class="pending-note">正在保存…</span>
          </div>

          <p class="merge-note">
            保存按 RFC 7396 合并：只写入出现的键，省略的键保持不变，键值为
            null 时删除该键；发送空对象 {} 不会改变现有期望值。清空操作会把当前
            期望键置为 null 以删除它们，不会改写设备上报值。
          </p>
        </div>
      </BentoCard>
    </div>
  </div>
</template>

<script setup lang="ts">
import { AppButton } from "../../../components/ui";
import { computed, ref, watch } from "vue";
import BentoCard from "../../../components/bento/BentoCard.vue";
import JsonEditor from "../../../components/common/JsonEditor.vue";
import { confirmDestructive } from "../../../components/common/confirmAction";
import { useAuthStore } from "../../../stores/auth";
import type { Shadow } from "../../../api/d2";
import {
  formatReadingTime,
  prettyJson,
  type ModelPropertyField,
} from "../useDeviceDetail";

const props = withDefaults(
  defineProps<{
    lifecycleStatus?: string;
    shadow: Shadow | null;
    properties?: ModelPropertyField[];
    loading?: boolean;
    error?: string;
    saving?: boolean;
  }>(),
  {
    lifecycleStatus: "active",
    properties: () => [],
    loading: false,
    error: "",
    saving: false,
  },
);

const emit = defineEmits<{
  (event: "retry"): void;
  (event: "save", desired: Record<string, unknown>): void;
}>();

const draft = ref("");
const advanced = ref(false);
const formValues = ref<Record<string, string>>({});
const syntaxError = ref("");
const formError = ref("");
const auth = useAuthStore();

const displayedError = computed(() => formError.value || syntaxError.value);

const FORM_TYPES = new Set(["number", "integer", "boolean", "string", "enum"]);

const useForm = computed(
  () =>
    !advanced.value &&
    props.properties.length > 0 &&
    props.properties.every((field) => FORM_TYPES.has(field.type)),
);

function syncFormValues(): void {
  const desired = props.shadow?.desired ?? {};
  const next: Record<string, string> = {};
  for (const field of props.properties) {
    const value = desired[field.key];
    next[field.key] = value === undefined || value === null ? "" : String(value);
  }
  formValues.value = next;
}

watch(
  () => [props.shadow, props.properties] as const,
  syncFormValues,
  { immediate: true, deep: true },
);

function buildDesired(): Record<string, unknown> | null {
  const existing = props.shadow?.desired ?? {};
  const patch: Record<string, unknown> = { ...existing };
  for (const field of props.properties) {
    const raw = (formValues.value[field.key] ?? "").trim();
    if (raw === "") {
      // An explicitly cleared field is removed; a never-set field stays absent.
      if (Object.prototype.hasOwnProperty.call(existing, field.key)) {
        patch[field.key] = null;
      } else {
        delete patch[field.key];
      }
      continue;
    }
    if (field.type === "number" || field.type === "integer") {
      const numeric = Number(raw);
      if (!Number.isFinite(numeric)) {
        formError.value = `${field.name}需要数字`;
        return null;
      }
      if (field.type === "integer" && !Number.isInteger(numeric)) {
        formError.value = `${field.name}需要整数`;
        return null;
      }
      patch[field.key] = numeric;
    } else if (field.type === "boolean") {
      if (raw !== "true" && raw !== "false") {
        formError.value = `${field.name}请选择是或否`;
        return null;
      }
      patch[field.key] = raw === "true";
    } else {
      patch[field.key] = raw;
    }
  }
  formError.value = "";
  return patch;
}

/** PATCH is rejected for disabled and retired devices. */
const readOnlyReason = computed(() => {
  switch (props.lifecycleStatus) {
    case "active":
    case "pre_registered":
      return "";
    case "disabled":
      return "已停用设备不可修改期望值";
    case "retired":
      return "已退役设备不可修改期望值";
    default:
      return "当前设备状态不可修改期望值";
  }
});

const readOnly = computed(() => Boolean(readOnlyReason.value));

const deltaEmpty = computed(
  () => Object.keys(props.shadow?.delta ?? {}).length === 0,
);

const canClear = computed(
  () => Object.keys(props.shadow?.desired ?? {}).length > 0,
);

// Seed the editor from the authoritative shadow; a PATCH response resets the
// draft to exactly what the backend stored after the merge.
watch(
  () => props.shadow,
  (value) => {
    draft.value = value ? JSON.stringify(value.desired ?? {}, null, 2) : "";
    syntaxError.value = "";
    formError.value = "";
  },
  { immediate: true },
);

// A new edit invalidates the previous submit-time validation message, while
// JsonEditor keeps owning the syntax message.
watch(draft, () => {
  formError.value = "";
});

function parseDraft(): Record<string, unknown> | null {
  const text = draft.value;
  if (!text.trim()) {
    formError.value = "JSON 不能为空";
    return null;
  }
  let parsed: unknown;
  try {
    parsed = JSON.parse(text);
  } catch (reason) {
    formError.value = `JSON 语法错误：${
      reason instanceof Error ? reason.message : "无法解析"
    }`;
    return null;
  }
  if (parsed === null || typeof parsed !== "object" || Array.isArray(parsed)) {
    formError.value = "期望值必须是 JSON 对象";
    return null;
  }
  formError.value = "";
  return parsed as Record<string, unknown>;
}

async function submitDesired(): Promise<void> {
  if (props.saving || props.loading || readOnly.value) return;
  const desired = useForm.value ? buildDesired() : parseDraft();
  // Invalid input blocks the request (and the confirmation) entirely.
  if (!desired) return;
  const confirmed = await confirmDestructive(
    "将以 RFC 7396 合并写入期望值：未出现的键保持不变，键值为 null 会删除该键。",
    "保存期望值",
    {
      confirmButtonText: "保存",
      cancelButtonText: "取消",
    },
  );
  if (!confirmed) return;
  emit("save", desired);
}

async function clearDesired(): Promise<void> {
  if (props.saving || props.loading || readOnly.value || !props.shadow) return;
  const keys = Object.keys(props.shadow.desired ?? {});
  if (keys.length === 0) return;
  const confirmed = await confirmDestructive(
    "将把当前期望值的所有键置为 null 并按 RFC 7396 删除；设备上报值不受影响。此操作不可撤销。",
    "清空期望值",
    {
      confirmButtonText: "清空",
      cancelButtonText: "取消",
    },
  );
  if (!confirmed) return;
  const patch: Record<string, unknown> = {};
  for (const key of keys) patch[key] = null;
  emit("save", patch);
}
</script>

<style scoped>
.tab-sections {
  display: grid;
  gap: var(--space-4);
}

.shadow-skeleton {
  display: grid;
  gap: 10px;
  padding: 4px 0;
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
  margin-bottom: 12px;
  padding: 10px 12px;
  border: 1px solid color-mix(in srgb, var(--red) 25%, var(--line));
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--red) 5%, var(--card));
  color: var(--red);
  font-size: 12px;
  line-height: 1.5;
}

.legend {
  margin: 0 0 10px;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.6;
}

.meta-line {
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
  margin: 0 0 12px;
  color: var(--muted);
  font-size: 12px;
}

.meta-line .mono {
  color: var(--ink);
  font-weight: 600;
}

.panels {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}

.panel {
  display: flex;
  min-width: 0;
  flex-direction: column;
}

.panel-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}

.panel-head h3 {
  margin: 0;
  color: var(--ink);
  font-size: 12px;
  font-weight: 600;
}

.badge {
  padding: 1px 7px;
  border-radius: var(--radius-sm);
  background: var(--surface-muted);
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
}

.json-block {
  margin: 0;
  max-height: 240px;
  padding: 9px 11px;
  overflow: auto;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--card);
  color: var(--ink);
  font-family: var(--font-mono);
  font-size: 12px;
  line-height: 1.55;
  white-space: pre;
}

.delta-equal {
  margin: 0;
  padding: 12px 10px;
  border: 1px dashed color-mix(in srgb, var(--green) 30%, var(--line));
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--green) 5%, var(--card));
  color: var(--green);
  font-size: 12px;
  text-align: center;
}

.editor-wrap {
  display: grid;
  gap: 10px;
}

.param-form {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.param-field {
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.param-unit {
  color: var(--muted);
  font-size: 12px;
}

.form-error {
  margin: 0;
  padding: 8px 11px;
  border: 1px solid color-mix(in srgb, var(--red) 25%, var(--line));
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--red) 5%, var(--card));
  color: var(--red);
  font-size: 12px;
  line-height: 1.5;
}

.disabled-note {
  margin: 0;
  padding: 9px 12px;
  border: 1px solid color-mix(in srgb, var(--amber) 32%, var(--line));
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--amber) 7%, var(--card));
  color: var(--amber);
  font-size: 12px;
  font-weight: 600;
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

.merge-note {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.65;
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

@media (max-width: 960px) {
  .panels {
    grid-template-columns: minmax(0, 1fr);
  }
}

.form-toggle {
  justify-self: start;
}
</style>
