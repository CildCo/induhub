<template>
  <div class="package-editor" data-testid="package-create-dialog">
    <PageHeader
      title="新建设备包"
      description="把产品、点位、看板与规则打包安装到当前租户；已存在的编码会自动跳过，不会覆盖现有数据。"
    >
      <template #actions>
        <AppButton to="/admin/packages" variant="ghost">
          返回列表
        </AppButton>
      </template>
    </PageHeader>

    <div class="editor-body">
      <FormSection title="基本信息" description="编码创建后不可修改，用于安装时的幂等判断。">
        <div class="field-grid">
          <FormField label="编码" required :error="codeError" field-id="package-code-input">
            <el-input
              id="package-code-input"
              v-model="code"
              maxlength="64"
              placeholder="例如 TEMP-SENSOR"
              :disabled="creating"
              data-testid="package-code-input"
              @input="codeError = ''"
            />
          </FormField>
          <FormField label="名称" required :error="nameError" field-id="package-name-input">
            <el-input
              id="package-name-input"
              v-model="name"
              maxlength="128"
              placeholder="设备包名称"
              :disabled="creating"
              data-testid="package-name-input"
              @input="nameError = ''"
            />
          </FormField>
        </div>
        <FormField
          label="描述"
          :error="descriptionError"
          hint="可选，说明这个设备包的用途，最多 512 个字符。"
          field-id="package-description-input"
        >
          <el-input
            id="package-description-input"
            v-model="description"
            type="textarea"
            :rows="2"
            maxlength="512"
            show-word-limit
            placeholder="可选，说明这个设备包的用途"
            :disabled="creating"
            data-testid="package-description-input"
            @input="descriptionError = ''"
          />
        </FormField>
      </FormSection>

      <FormSection
        title="清单"
        description="用表单填写常用内容，需要更细的字段时切换到 JSON。"
      >
        <div v-if="guided" class="package-wizard" data-testid="package-guided-form">
          <section class="wizard-block">
            <h4>产品</h4>
            <div class="wizard-grid">
              <el-input
                v-model="wizard.productCode"
                placeholder="产品编码，例如 TEMP-SENSOR"
                data-testid="package-product-code"
              />
              <el-input
                v-model="wizard.productName"
                placeholder="产品名称"
                data-testid="package-product-name"
              />
            </div>
          </section>

          <section class="wizard-block">
            <div class="wizard-head">
              <h4>设备</h4>
              <button type="button" class="wizard-add" @click="addWizardDevice">
                添加设备
              </button>
            </div>
            <div
              v-for="(device, index) in wizard.devices"
              :key="`device-${index}`"
              class="wizard-row"
            >
              <el-input v-model="device.code" placeholder="设备编码" />
              <el-input v-model="device.name" placeholder="设备名称" />
              <button
                type="button"
                class="wizard-remove"
                :disabled="wizard.devices.length === 1"
                aria-label="删除设备"
                @click="removeWizardDevice(index)"
              >
                ×
              </button>
            </div>
          </section>

          <section class="wizard-block">
            <div class="wizard-head">
              <h4>点位</h4>
              <button type="button" class="wizard-add" @click="addWizardPoint">
                添加点位
              </button>
            </div>
            <div
              v-for="(point, index) in wizard.points"
              :key="`point-${index}`"
              class="wizard-row is-point"
            >
              <el-input v-model="point.code" placeholder="点位编码" />
              <el-input v-model="point.name" placeholder="点位名称" />
              <el-select v-model="point.data_type">
                <el-option label="数值" value="number" />
                <el-option label="整数" value="integer" />
                <el-option label="布尔" value="boolean" />
                <el-option label="文本" value="string" />
              </el-select>
              <el-input v-model="point.unit" placeholder="单位" />
              <button
                type="button"
                class="wizard-remove"
                :disabled="wizard.points.length === 1"
                aria-label="删除点位"
                @click="removeWizardPoint(index)"
              >
                ×
              </button>
            </div>
          </section>

          <section class="wizard-block">
            <label class="wizard-switch">
              <el-switch v-model="wizard.includeDashboard" />
              <span>创建演示看板</span>
            </label>
            <div v-if="wizard.includeDashboard" class="wizard-grid">
              <el-input v-model="wizard.dashboardCode" placeholder="看板编码" />
              <el-input v-model="wizard.dashboardName" placeholder="看板名称" />
            </div>
            <label class="wizard-switch">
              <el-switch v-model="wizard.includeRules" />
              <span>创建高温告警规则</span>
            </label>
            <div v-if="wizard.includeRules" class="wizard-grid">
              <el-input v-model="wizard.ruleName" placeholder="规则名称" />
              <el-select v-model="wizard.ruleSeverity">
                <el-option label="严重" value="critical" />
                <el-option label="警告" value="warning" />
                <el-option label="提示" value="info" />
              </el-select>
            </div>
          </section>

          <p class="wizard-preview">{{ wizardPreview }}</p>
        </div>
        <JsonEditor
          v-else
          v-model="manifestText"
          label="manifest（JSON 对象）"
          :rows="22"
          :invalid="Boolean(manifestError)"
          :disabled="creating"
          placeholder="设备包清单 JSON"
          data-testid="package-manifest"
        />
        <div class="manifest-actions">
          <AppButton
            v-if="guided"
            type="button"
            :disabled="creating"
            data-testid="package-advanced"
            @click="switchToAdvanced"
          >
            高级：改用 JSON 编辑
          </AppButton>
          <AppButton
            v-else
            type="button"
            :disabled="creating"
            data-testid="package-guided"
            @click="returnToGuided"
          >
            返回表单
          </AppButton>
          <AppButton
            type="button"
            :disabled="creating"
            data-testid="package-reset-template"
            @click="resetManifestTemplate"
          >
            恢复示例模板
          </AppButton>
          <span class="field-hint">
            必填产品；设备、点位、看板、规则可选。
          </span>
        </div>
        <p
          v-if="manifestError"
          class="field-error"
          role="alert"
          data-testid="package-create-error"
        >
          {{ manifestError }}
        </p>
      </FormSection>

      <p
        v-if="formError"
        class="form-error"
        role="alert"
        data-testid="package-create-form-error"
      >
        {{ formError }}
      </p>
    </div>

    <footer class="editor-footer">
      <span class="footer-hint">{{ dirty ? "尚未创建" : "" }}</span>
      <AppButton :disabled="creating" @click="requestCancel">
        取消
      </AppButton>
      <AppButton
        variant="primary"
        :loading="creating"
        data-testid="package-create-submit"
        @click="submit"
      >
        创建
      </AppButton>
    </footer>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref } from "vue";
import { onBeforeRouteLeave, useRouter } from "vue-router";
import PageHeader from "../../components/common/PageHeader.vue";
import JsonEditor from "../../components/common/JsonEditor.vue";
import { confirmDestructive } from "../../components/common/confirmAction";
import { AppButton, FormField, FormSection } from "../../components/ui";
import { devicePackagesApi } from "../../api/packages";
import { apiErrorDetails, apiErrorStatus, errorMessage, isAbortError } from "../../api/errors";

const router = useRouter();

const CODE_RE = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/;
const MANIFEST_KEYS = new Set([
  "product",
  "devices",
  "points",
  "dashboard",
  "rules",
]);

const MANIFEST_TEMPLATE = {
  product: {
    code: "TEMP-SENSOR",
    name: "温度传感器产品",
  },
  devices: [
    {
      code: "TEMP-001",
      name: "温度传感器 01",
    },
  ],
  points: [
    {
      code: "temperature",
      name: "温度",
      data_type: "number",
      unit: "°C",
    },
  ],
  dashboard: {
    code: "temp-dashboard",
    name: "温度传感器看板",
    layout: { columns: 12 },
    widgets: [
      {
        id: "w1",
        type: "timeseries",
        title: "温度趋势",
        x: 0,
        y: 0,
        w: 6,
        h: 4,
        config: {},
      },
    ],
    variables: [],
  },
  rules: [
    {
      name: "温度过高",
      severity: "critical",
      enabled: true,
      trigger: { type: "telemetry", point_code: "temperature" },
      condition: {
        logic: "all",
        conditions: [{ field: "value", op: "gt", value: 80 }],
      },
      actions: [{ type: "alarm", message: "温度过高 {value}" }],
    },
  ],
};

function templateText(): string {
  return JSON.stringify(MANIFEST_TEMPLATE, null, 2);
}

const code = ref("");
const name = ref("");
const description = ref("");
const manifestText = ref(templateText());
const creating = ref(false);
const codeError = ref("");
const nameError = ref("");
const descriptionError = ref("");
const manifestError = ref("");
const formError = ref("");
const guided = ref(true);

interface WizardDevice {
  code: string;
  name: string;
}

interface WizardPoint {
  code: string;
  name: string;
  data_type: string;
  unit: string;
}

function defaultWizard() {
  return {
    productCode: "TEMP-SENSOR",
    productName: "温度传感器产品",
    devices: [{ code: "TEMP-001", name: "温度传感器 01" }] as WizardDevice[],
    points: [
      { code: "temperature", name: "温度", data_type: "number", unit: "°C" },
    ] as WizardPoint[],
    includeDashboard: true,
    dashboardCode: "temp-dashboard",
    dashboardName: "温度传感器看板",
    includeRules: true,
    ruleName: "温度过高",
    ruleSeverity: "critical",
  };
}

const wizard = reactive(defaultWizard());

const dirty = computed(
  () =>
    code.value.trim() !== "" ||
    name.value.trim() !== "" ||
    description.value.trim() !== "" ||
    JSON.stringify(wizard) !== JSON.stringify(defaultWizard()),
);

const wizardPreview = computed(() => {
  const devices = wizard.devices.filter((item) => item.code.trim()).length;
  const points = wizard.points.filter((item) => item.code.trim()).length;
  const parts = ["1 个产品", `${devices} 台设备`, `${points} 个点位`];
  if (wizard.includeDashboard) parts.push("1 个看板");
  if (wizard.includeRules) parts.push("1 条告警规则");
  return `保存后将创建：${parts.join("、")}。`;
});

function addWizardDevice(): void {
  wizard.devices.push({ code: "", name: "" });
}

function removeWizardDevice(index: number): void {
  if (wizard.devices.length > 1) wizard.devices.splice(index, 1);
}

function addWizardPoint(): void {
  wizard.points.push({ code: "", name: "", data_type: "number", unit: "" });
}

function removeWizardPoint(index: number): void {
  if (wizard.points.length > 1) wizard.points.splice(index, 1);
}

function buildGuidedManifest(): Record<string, unknown> {
  const pointList = wizard.points
    .filter((item) => item.code.trim())
    .map((item) => ({
      code: item.code.trim(),
      name: item.name.trim() || item.code.trim(),
      data_type: item.data_type,
      ...(item.unit.trim() ? { unit: item.unit.trim() } : {}),
    }));
  const manifest: Record<string, unknown> = {
    product: {
      code: wizard.productCode.trim(),
      name: wizard.productName.trim() || wizard.productCode.trim(),
    },
    devices: wizard.devices
      .filter((item) => item.code.trim())
      .map((item) => ({
        code: item.code.trim(),
        name: item.name.trim() || item.code.trim(),
      })),
    points: pointList,
  };
  if (wizard.includeDashboard) {
    manifest.dashboard = {
      code: wizard.dashboardCode.trim() || "demo-dashboard",
      name: wizard.dashboardName.trim() || "演示看板",
      layout: { columns: 12 },
      widgets: [
        {
          id: "w1",
          type: "timeseries",
          title: "趋势",
          x: 0,
          y: 0,
          w: 6,
          h: 4,
          config: {},
        },
      ],
      variables: [],
    };
  }
  if (wizard.includeRules) {
    const firstPoint = pointList[0]?.code;
    manifest.rules = [
      {
        name: wizard.ruleName.trim() || "高温告警",
        severity: wizard.ruleSeverity,
        enabled: true,
        trigger: {
          type: "telemetry",
          ...(firstPoint ? { point_code: firstPoint } : {}),
        },
        condition: {
          logic: "all",
          conditions: [{ field: "value", op: "gt", value: 80 }],
        },
        actions: [{ type: "alarm", message: "温度过高 {value}" }],
      },
    ];
  }
  return manifest;
}

function switchToAdvanced(): void {
  manifestText.value = JSON.stringify(buildGuidedManifest(), null, 2);
  guided.value = false;
  manifestError.value = "";
}

function returnToGuided(): void {
  guided.value = true;
  manifestError.value = "";
}

function resetManifestTemplate(): void {
  guided.value = true;
  Object.assign(wizard, defaultWizard());
  manifestText.value = templateText();
  manifestError.value = "";
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isNonEmptyString(value: unknown): value is string {
  return typeof value === "string" && value.trim().length > 0;
}

function parseManifest(text: string): {
  value: Record<string, unknown> | null;
  error: string;
} {
  if (!text.trim()) {
    return { value: null, error: "设备包清单不能为空" };
  }
  let parsed: unknown;
  try {
    parsed = JSON.parse(text);
  } catch {
    return { value: null, error: "设备包清单无法解析，请修正 JSON 语法后重试" };
  }
  if (!isRecord(parsed)) {
    return { value: null, error: "设备包清单必须是 JSON 对象" };
  }
  return { value: parsed, error: "" };
}

function validateManifest(manifest: Record<string, unknown>): string {
  const unknown = Object.keys(manifest).find((key) => !MANIFEST_KEYS.has(key));
  if (unknown) return `清单包含未知字段「${unknown}」`;

  const product = manifest.product;
  if (!isRecord(product)) return "清单必须包含 product 对象";
  if (!isNonEmptyString(product.code)) return "product.code 不能为空";
  if (!isNonEmptyString(product.name)) return "product.name 不能为空";

  if (manifest.devices !== undefined) {
    if (!Array.isArray(manifest.devices)) return "devices 必须是数组";
    for (let index = 0; index < manifest.devices.length; index += 1) {
      const device = manifest.devices[index];
      if (!isRecord(device)) return `devices[${index}] 必须是对象`;
      if (!isNonEmptyString(device.code)) {
        return `devices[${index}].code 不能为空`;
      }
      if (!isNonEmptyString(device.name)) {
        return `devices[${index}].name 不能为空`;
      }
    }
  }

  if (manifest.points !== undefined) {
    if (!Array.isArray(manifest.points)) return "points 必须是数组";
    for (let index = 0; index < manifest.points.length; index += 1) {
      const point = manifest.points[index];
      if (!isRecord(point)) return `points[${index}] 必须是对象`;
      if (!isNonEmptyString(point.code)) {
        return `points[${index}].code 不能为空`;
      }
      if (!isNonEmptyString(point.name)) {
        return `points[${index}].name 不能为空`;
      }
    }
  }

  if (
    manifest.dashboard !== undefined &&
    manifest.dashboard !== null &&
    !isRecord(manifest.dashboard)
  ) {
    return "dashboard 必须是对象";
  }

  if (manifest.rules !== undefined) {
    if (!Array.isArray(manifest.rules)) return "rules 必须是数组";
    for (let index = 0; index < manifest.rules.length; index += 1) {
      const rule = manifest.rules[index];
      if (!isRecord(rule)) return `rules[${index}] 必须是对象`;
      if (!isNonEmptyString(rule.name)) {
        return `rules[${index}].name 不能为空`;
      }
    }
  }

  return "";
}

function clearErrors(): void {
  codeError.value = "";
  nameError.value = "";
  descriptionError.value = "";
  manifestError.value = "";
  formError.value = "";
}

async function submit(): Promise<void> {
  if (creating.value) return;
  clearErrors();

  const codeValue = code.value.trim();
  const nameValue = name.value.trim();
  const descriptionValue = description.value.trim();

  if (!codeValue) {
    codeError.value = "请输入设备包编码";
    return;
  }
  if (!CODE_RE.test(codeValue)) {
    codeError.value =
      "编码需为 1-64 位字母、数字、下划线、点或短横线，并以字母或数字开头";
    return;
  }
  if (!nameValue) {
    nameError.value = "请输入设备包名称";
    return;
  }
  if (nameValue.length > 128) {
    nameError.value = "名称不能超过 128 个字符";
    return;
  }
  if (descriptionValue.length > 512) {
    descriptionError.value = "描述不能超过 512 个字符";
    return;
  }

  if (guided.value) {
    manifestText.value = JSON.stringify(buildGuidedManifest(), null, 2);
  }
  const parsed = parseManifest(manifestText.value);
  if (!parsed.value) {
    manifestError.value = parsed.error;
    return;
  }
  const manifestProblem = validateManifest(parsed.value);
  if (manifestProblem) {
    manifestError.value = manifestProblem;
    return;
  }

  creating.value = true;
  try {
    const created = await devicePackagesApi.create({
      code: codeValue,
      name: nameValue,
      description: descriptionValue,
      manifest: parsed.value,
    });
    if (disposed) return;
    leaving = true;
    await router.replace({
      path: "/admin/packages",
      query: { created: created.code },
    });
  } catch (reason) {
    if (isAbortError(reason)) return;
    const status = apiErrorStatus(reason);
    const details = apiErrorDetails(reason);
    if (status === 422 && typeof details?.field === "string") {
      const field = details.field;
      if (field === "code") {
        codeError.value = errorMessage(reason);
      } else if (field === "name") {
        nameError.value = errorMessage(reason);
      } else if (field === "description") {
        descriptionError.value = errorMessage(reason);
      } else {
        manifestError.value = `${field}：${errorMessage(reason)}`;
      }
    } else if (status === 409) {
      codeError.value = errorMessage(reason);
    } else {
      formError.value = `创建失败：${errorMessage(reason)}`;
    }
  } finally {
    if (!disposed) creating.value = false;
  }
}

let disposed = false;
let leaving = false;

onBeforeUnmount(() => {
  disposed = true;
});

onBeforeRouteLeave(async () => {
  if (leaving || !dirty.value) return true;
  const confirmed = await confirmDestructive(
    "设备包还没有创建，离开后填写内容会丢失。",
    "离开新建页面",
    { confirmButtonText: "离开", cancelButtonText: "继续编辑" },
  );
  if (confirmed) leaving = true;
  return confirmed;
});

async function requestCancel(): Promise<void> {
  leaving = true;
  await router.push("/admin/packages");
}
</script>

<style scoped>
.package-editor {
  display: flex;
  min-height: 100%;
  flex-direction: column;
  gap: var(--space-4);
}

.editor-body {
  display: flex;
  max-width: 860px;
  flex-direction: column;
  gap: var(--space-2);
}

.field-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--space-3);
}

.package-wizard {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.wizard-block {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.wizard-block h4 {
  margin: 0;
  color: var(--ink);
  font-size: var(--text-sm);
  font-weight: 600;
}

.wizard-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.wizard-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.wizard-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) auto;
  gap: 10px;
  align-items: center;
}

.wizard-row.is-point {
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) 120px 100px auto;
}

.wizard-switch {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--ink);
  font-size: var(--text-sm);
}

.wizard-preview {
  margin: 0;
  padding: 10px 12px;
  border: 1px dashed var(--line);
  border-radius: var(--radius-sm);
  color: var(--muted);
  font-size: var(--text-xs);
}

.manifest-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-top: 10px;
}

.field-hint {
  color: var(--muted);
  font-size: var(--text-xs);
}

.field-error {
  margin: 6px 0 0;
  color: var(--red);
  font-size: var(--text-xs);
}

.form-error {
  margin: 0;
  padding: 10px 12px;
  border: 1px solid color-mix(in srgb, var(--red) 30%, var(--line));
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--red) 5%, var(--card));
  color: var(--red);
  font-size: var(--text-xs);
}

.editor-footer {
  position: sticky;
  bottom: 0;
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 10px;
  margin-top: auto;
  padding: 14px 0 4px;
  border-top: 1px solid var(--line);
  background: var(--bg);
}

.footer-hint {
  margin-right: auto;
  color: var(--muted);
  font-size: var(--text-xs);
}

@media (max-width: 760px) {
  .field-grid,
  .wizard-grid,
  .wizard-row,
  .wizard-row.is-point {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
