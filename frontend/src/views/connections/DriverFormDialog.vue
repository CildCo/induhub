<template>
  <AppDrawer
    v-model="visible"
    title="注册驱动"
    size="md"
    data-testid="driver-form-dialog"
  >
    <div class="file-block">
      <button
        type="button"
        class="file-button"
        data-testid="driver-manifest-import"
        @click="pickManifest"
      >
        选择驱动清单文件（.json）
      </button>
      <span class="file-hint">
        清单与校验和由驱动包发布方提供；选择文件后会自动读取清单内容。
      </span>
      <input
        ref="manifestFileEl"
        type="file"
        accept="application/json,.json"
        class="file-input"
        data-testid="driver-manifest-file"
        @change="onManifestFile"
      />
    </div>

    <section v-if="summary" class="summary-card" data-testid="driver-summary">
      <div class="summary-head">
        <strong>{{ summary.name }}</strong>
        <span class="mono summary-code">
          {{ summary.code }}@{{ summary.version }}
        </span>
      </div>
      <dl class="summary-grid">
        <div>
          <dt>协议</dt>
          <dd>{{ summary.protocol }}</dd>
        </div>
        <div>
          <dt>能力</dt>
          <dd>{{ summary.capabilities }}</dd>
        </div>
        <div>
          <dt>资源</dt>
          <dd class="mono">{{ summary.resources }}</dd>
        </div>
      </dl>
    </section>
    <p v-else class="empty-hint">
      尚未选择清单文件。也可以从「协议接入」里选择内置协议。
    </p>

    <el-form label-width="96px" class="checksum-form" @submit.prevent>
      <el-form-item label="校验和" :error="checksumError">
        <el-input
          v-model="checksum"
          placeholder="粘贴驱动包发布方提供的校验和"
          :disabled="saving"
          data-testid="driver-checksum"
          @input="checksumError = ''"
        />
      </el-form-item>
      <template v-if="advanced">
        <el-form-item label="驱动清单">
          <JsonEditor
            v-model="manifestText"
            label="manifest（对象）"
            :rows="14"
            :invalid="Boolean(manifestError)"
            :disabled="saving"
            placeholder="驱动清单 JSON"
            data-testid="driver-manifest"
          />
          <p v-if="manifestError" class="field-error" role="alert">
            {{ manifestError }}
          </p>
        </el-form-item>
        <el-form-item label="驱动包地址" :error="packageError">
          <el-input
            v-model="packageUri"
            placeholder="驱动包地址（可选）"
            :disabled="saving"
            data-testid="driver-package-uri"
            @input="packageError = ''"
          />
        </el-form-item>
      </template>
    </el-form>

    <div class="advanced-row">
      <AppButton
        type="button"
        data-testid="driver-advanced"
        @click="advanced = !advanced"
        variant="ghost" size="sm"
      >
        {{ advanced ? "收起高级" : "高级：直接编辑清单或驱动包地址" }}
      </AppButton>
      <AppButton
        v-if="advanced"
        type="button"
        data-testid="driver-manifest-export"
        @click="exportManifest"
        size="sm"
      >
        导出清单
      </AppButton>
    </div>

    <p v-if="manifestError && !advanced" class="form-error" role="alert">
      {{ manifestError }}
    </p>
    <p v-if="formError" class="form-error" role="alert">{{ formError }}</p>

    <template #footer>
      <AppButton :disabled="saving" @click="visible = false">取消</AppButton>
      <AppButton
        variant="primary"
        :loading="saving"
        data-testid="driver-save"
        @click="save"
      >
        保存
      </AppButton>
    </template>
  </AppDrawer>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import JsonEditor from "../../components/common/JsonEditor.vue";
import { AppButton, AppDrawer } from "../../components/ui";
import { driversApi, type Driver } from "../../api/d3";
import {
  apiErrorDetails,
  apiErrorStatus,
  errorMessage,
} from "../../api/errors";
import type { DriverFormPreset } from "./driverGallery";

const props = withDefaults(
  defineProps<{
    modelValue: boolean;
    /** A gallery selection pre-fills the manifest; the operator must supply the checksum. */
    preset?: DriverFormPreset | null;
  }>(),
  { preset: null },
);

const emit = defineEmits<{
  (event: "update:modelValue", value: boolean): void;
  (event: "created", driver: Driver): void;
}>();

const CODE_RE = /^[a-z][a-z0-9-]{1,63}$/;
const VERSION_RE = /^\d+\.\d+\.\d+$/;

const MANIFEST_TEMPLATE = {
  code: "my-driver",
  name: "My Driver",
  version: "1.0.0",
  protocol: "http",
  config_schema: { type: "object", properties: {} },
  capabilities: ["poll"],
  resources: { cpu: "100m", memory: "128Mi" },
};

const FIELD_LABELS: Record<string, string> = {
  manifest: "驱动清单",
  code: "清单 code",
  name: "清单 name",
  version: "清单 version",
  protocol: "清单 protocol",
  config_schema: "清单 config_schema",
  capabilities: "清单 capabilities",
  resources: "清单 resources",
  checksum: "校验和",
  package_uri: "驱动包地址",
};

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit("update:modelValue", value),
});

const manifestText = ref(JSON.stringify(MANIFEST_TEMPLATE, null, 2));
const manifestFileEl = ref<HTMLInputElement | null>(null);
const packageUri = ref("");
const checksum = ref("");
const saving = ref(false);
const advanced = ref(false);
const manifestError = ref("");
const packageError = ref("");
const checksumError = ref("");
const formError = ref("");

interface ManifestSummary {
  code: string;
  name: string;
  version: string;
  protocol: string;
  capabilities: string;
  resources: string;
}

const summary = computed<ManifestSummary | null>(() => {
  const parsed = parseManifest(manifestText.value);
  if (!parsed.value) return null;
  const manifest = parsed.value;
  const capabilities = Array.isArray(manifest.capabilities)
    ? manifest.capabilities.map(String).join("、")
    : "—";
  const resources =
    typeof manifest.resources === "object" && manifest.resources !== null
      ? Object.entries(manifest.resources as Record<string, unknown>)
          .map(([key, value]) => `${key} ${String(value)}`)
          .join(" · ")
      : "—";
  return {
    code: String(manifest.code ?? "—"),
    name: String(manifest.name ?? "未命名驱动"),
    version: String(manifest.version ?? "—"),
    protocol: String(manifest.protocol ?? "—"),
    capabilities: capabilities || "—",
    resources: resources || "—",
  };
});

function pickManifest(): void {
  manifestFileEl.value?.click();
}

async function onManifestFile(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  if (!file) return;
  manifestText.value = await file.text();
  manifestError.value = "";
  formError.value = "";
  if (file.name) {
    const parsed = parseManifest(manifestText.value);
    if (parsed.value && !checksum.value) {
      // Do not guess a checksum: the publisher's value covers the package,
      // not the manifest file. Keep the field visible so it can be pasted.
      checksum.value = "";
    }
  }
  input.value = "";
}

function exportManifest(): void {
  const blob = new Blob([manifestText.value], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = "driver-manifest.json";
  anchor.click();
  URL.revokeObjectURL(url);
}

function reset(): void {
  manifestText.value = JSON.stringify(
    props.preset?.manifest ?? MANIFEST_TEMPLATE,
    null,
    2,
  );
  packageUri.value = "";
  checksum.value = props.preset?.checksum ?? "";
  advanced.value = false;
  manifestError.value = "";
  packageError.value = "";
  checksumError.value = "";
  formError.value = "";
}

watch(
  () => props.modelValue,
  (open) => {
    if (open) reset();
  },
);

watch(manifestText, () => {
  if (manifestError.value) manifestError.value = "";
  if (formError.value) formError.value = "";
});

function parseManifest(text: string): {
  value: Record<string, unknown> | null;
  error: string;
} {
  if (!text.trim()) {
    return { value: null, error: "驱动清单不能为空" };
  }
  let parsed: unknown;
  try {
    parsed = JSON.parse(text);
  } catch {
    return { value: null, error: "驱动清单无法解析，请修正可解析的 JSON 后再提交" };
  }
  if (
    typeof parsed !== "object" ||
    parsed === null ||
    Array.isArray(parsed)
  ) {
    return { value: null, error: "驱动清单必须是 JSON 对象" };
  }
  return { value: parsed as Record<string, unknown>, error: "" };
}

function validateManifest(manifest: Record<string, unknown>): string {
  const code = manifest.code;
  if (typeof code !== "string" || !CODE_RE.test(code)) {
    return "清单 code 必须匹配 ^[a-z][a-z0-9-]{1,63}$";
  }
  const name = manifest.name;
  if (typeof name !== "string" || !name.trim()) {
    return "清单 name 不能为空";
  }
  const version = manifest.version;
  if (typeof version !== "string" || !VERSION_RE.test(version.trim())) {
    return "清单 version 必须匹配 ^\\d+\\.\\d+\\.\\d+$";
  }
  const protocol = manifest.protocol;
  if (typeof protocol !== "string" || !protocol.trim()) {
    return "清单 protocol 不能为空";
  }
  const schema = manifest.config_schema;
  if (
    typeof schema !== "object" ||
    schema === null ||
    Array.isArray(schema) ||
    (schema as Record<string, unknown>).type !== "object"
  ) {
    return "清单 config_schema 必须是 type=object 的对象";
  }
  if (!Array.isArray(manifest.capabilities)) {
    return "清单 capabilities 必须是数组";
  }
  const resources = manifest.resources;
  if (
    typeof resources !== "object" ||
    resources === null ||
    Array.isArray(resources)
  ) {
    return "清单 resources 必须是对象";
  }
  return "";
}

function fieldLabel(field: string): string {
  return FIELD_LABELS[field] ?? `字段 ${field}`;
}

async function save(): Promise<void> {
  manifestError.value = "";
  packageError.value = "";
  checksumError.value = "";
  formError.value = "";

  const parsed = parseManifest(manifestText.value);
  if (!parsed.value) {
    manifestError.value = parsed.error;
    return;
  }
  const shapeError = validateManifest(parsed.value);
  if (shapeError) {
    manifestError.value = shapeError;
    return;
  }
  if (!checksum.value.trim()) {
    checksumError.value = "请输入驱动包发布方提供的校验和";
    return;
  }

  saving.value = true;
  try {
    const driver = await driversApi.create({
      manifest: parsed.value,
      package_uri: packageUri.value.trim() || null,
      checksum: checksum.value.trim(),
    });
    emit("created", driver);
    visible.value = false;
  } catch (reason) {
    const status = apiErrorStatus(reason);
    const details = apiErrorDetails(reason);
    if (status === 422 && details?.field) {
      const field = String(details.field);
      const message = `${fieldLabel(field)}：${errorMessage(reason)}`;
      if (field === "checksum") {
        checksumError.value = message;
      } else if (field === "package_uri") {
        packageError.value = message;
      } else {
        manifestError.value = message;
      }
    } else if (status === 409) {
      formError.value = errorMessage(reason);
    } else {
      formError.value = `保存失败：${errorMessage(reason)}`;
    }
  } finally {
    saving.value = false;
  }
}
</script>

<style scoped>
.file-block {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--line-soft);
}

.file-button {
  padding: 7px 14px;
  border: 1px solid color-mix(in srgb, var(--blue) 35%, var(--line));
  border-radius: var(--radius-sm);
  background: var(--blue-soft);
  color: var(--blue);
  font: inherit;
  font-size: 12px;
  font-weight: 600;
}

.file-button:hover {
  border-color: var(--blue);
}

.file-hint {
  flex: 1;
  min-width: 200px;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.5;
}

.file-input {
  display: none;
}

.summary-card {
  margin-top: 12px;
  padding: 12px 14px;
  border: 1px solid var(--line-soft);
  border-radius: var(--radius);
  background: var(--surface-muted);
}

.summary-head {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 8px;
}

.summary-head strong {
  color: var(--ink);
  font-size: 14px;
}

.summary-code {
  color: var(--muted);
  font-size: 12px;
}

.summary-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px 14px;
  margin: 10px 0 0;
}

.summary-grid dt {
  color: var(--muted);
  font-size: 12px;
}

.summary-grid dd {
  margin: 2px 0 0;
  overflow: hidden;
  color: var(--ink);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.checksum-form {
  margin-top: 12px;
}

.advanced-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-top: 6px;
}

.empty-hint {
  margin: 12px 0 0;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.6;
}

.field-error {
  width: 100%;
  margin: 4px 0 0;
  color: var(--red);
  font-size: 12px;
  line-height: 1.5;
}

.form-error {
  margin: 8px 0 0;
  color: var(--red);
  font-size: 12px;
}

.mono {
  font-family: var(--font-mono);
}

@media (max-width: 620px) {
  .summary-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
