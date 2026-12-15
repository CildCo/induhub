<template>
  <section class="surface thing-model-editor" data-testid="thing-model-editor">
    <header class="editor-head">
      <div>
        <h2>物模型</h2>
        <span class="draft-hint">
          描述设备能上报什么、能接收什么操作。保存为草稿后可在「版本」中发布。
        </span>
      </div>
      <div v-if="auth.can('product.product.write')" class="editor-actions">
        <button
          type="button"
          class="plain-button primary"
          data-testid="template-open"
          @click="templateOpen = true"
        >
          套用模板
        </button>
        <button
          type="button"
          class="plain-button primary"
          data-testid="point-import-open"
          @click="pointImportOpen = true"
        >
          从采集点生成
        </button>
        <el-dropdown trigger="click" @command="onModelCommand">
          <button type="button" class="plain-button" data-testid="model-more">
            更多
          </button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item command="export" data-testid="model-export">
                导出 JSON
              </el-dropdown-item>
              <el-dropdown-item command="import" data-testid="model-import">
                导入 JSON
              </el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
        <input
          ref="fileInput"
          type="file"
          accept=".json,application/json"
          class="file-input"
          @change="importModel"
        />
      </div>
    </header>

    <p
      v-if="summary"
      class="model-error"
      data-testid="model-error"
      role="alert"
    >
      {{ summary }}
    </p>

    <section class="model-section" data-testid="model-properties">
      <header class="section-head">
        <div>
          <h3>属性</h3>
          <p class="section-hint">
            设备上报的数据字段，例如温度、电流。名称填中文，标识会自动生成。
          </p>
        </div>
        <button
          v-if="auth.can('product.product.write')"
          type="button"
          class="add-button"
          @click="addProperty"
        >
          添加属性
        </button>
      </header>
      <p v-if="collectionIssue('properties')" class="section-error" role="alert">
        {{ collectionIssue("properties") }}
      </p>
      <ModelPropertiesTable
        :properties="model.properties"
        :issues="issues"
        :readonly="!auth.can('product.product.write')"
        @remove="removeProperty"
        @update="updateProperty"
      />
      <div v-if="model.properties.length === 0" class="empty-start">
        <p class="empty-hint">
          还没有属性。最快的做法是选一个设备类型模板，或者从已有采集点生成。
        </p>
        <div v-if="auth.can('product.product.write')" class="empty-actions">
          <button
            type="button"
            class="empty-button primary"
            data-testid="empty-template"
            @click="templateOpen = true"
          >
            套用设备模板
          </button>
          <button
            type="button"
            class="empty-button"
            data-testid="empty-point-import"
            @click="pointImportOpen = true"
          >
            从采集点生成
          </button>
        </div>
      </div>
    </section>

    <section class="model-section" data-testid="model-events">
      <header class="section-head">
        <div>
          <h3>事件</h3>
          <p class="section-hint">
            设备主动上报的异常或状态变化，例如超温、断线。阈值判断请用「告警规则」。
          </p>
        </div>
        <button
          v-if="auth.can('product.product.write')"
          type="button"
          class="add-button"
          @click="addEvent"
        >
          添加事件
        </button>
      </header>
      <p v-if="collectionIssue('events')" class="section-error" role="alert">
        {{ collectionIssue("events") }}
      </p>
      <ModelNamedTable
        :items="model.events"
        kind="events"
        :issues="issues"
        :readonly="!auth.can('product.product.write')"
        @remove="removeEvent"
        @update="updateEvent"
      />
      <p v-if="model.events.length === 0" class="empty-hint">
        还没有事件。设备没有主动上报异常时可以留空。
      </p>
    </section>

    <section class="model-section" data-testid="model-services">
      <header class="section-head">
        <div>
          <h3>服务</h3>
          <p class="section-hint">
            平台向设备下发的操作，例如启停、复位。参数可选，不是每台设备都需要。
          </p>
        </div>
        <button
          v-if="auth.can('product.product.write')"
          type="button"
          class="add-button"
          @click="addService"
        >
          添加服务
        </button>
      </header>
      <p v-if="collectionIssue('services')" class="section-error" role="alert">
        {{ collectionIssue("services") }}
      </p>
      <ModelNamedTable
        :items="model.services"
        kind="services"
        :issues="issues"
        :readonly="!auth.can('product.product.write')"
        @remove="removeService"
        @update="updateService"
      />
      <p v-if="model.services.length === 0" class="empty-hint">
        还没有服务。平台不需要远程操作设备时可以留空。
      </p>
    </section>

    <footer
      v-if="auth.can('product.product.write')"
      class="editor-footer"
    >
      <el-button
        type="primary"
        data-testid="create-draft"
        :loading="saving"
        :disabled="saving"
        @click="createDraft"
      >
        创建草稿版本
      </el-button>
    </footer>

    <TemplatePickerDialog
      v-model:open="templateOpen"
      @apply="onApplyTemplate"
    />
    <PointImportDialog
      v-model:open="pointImportOpen"
      :product-id="product.id"
      :existing-keys="existingKeys"
      @import="onImportPoints"
    />
  </section>
</template>

<script setup lang="ts">
import { computed, ref } from "vue";
import { ElMessage } from "element-plus";
import type { ModelVersion, Product } from "../../api/d2";
import ModelNamedTable from "./ModelNamedTable.vue";
import ModelPropertiesTable from "./ModelPropertiesTable.vue";
import PointImportDialog from "./PointImportDialog.vue";
import TemplatePickerDialog from "./TemplatePickerDialog.vue";
import type { ThingModelTemplate } from "./thingModelTemplates";
import { useThingModel } from "./useThingModel";
import { useAuthStore } from "../../stores/auth";
import type { PropertyRow } from "./modelTypes";

const props = defineProps<{ product: Product }>();
const auth = useAuthStore();

const emit = defineEmits<{
  (event: "saved", version: ModelVersion): void;
}>();

const {
  model,
  issues,
  saving,
  summary,
  addProperty,
  removeProperty,
  updateProperty,
  addEvent,
  removeEvent,
  updateEvent,
  addService,
  removeService,
  updateService,
  applyTemplate,
  importProperties,
  replaceModel,
  toPayload,
  saveDraft,
} = useThingModel(props.product);

const templateOpen = ref(false);
const pointImportOpen = ref(false);
const fileInput = ref<HTMLInputElement | null>(null);

const existingKeys = computed(() =>
  model.properties.map((row) => row.key).filter(Boolean),
);

function collectionIssue(
  collection: "properties" | "events" | "services",
): string {
  return (
    issues.value.find(
      (issue) => issue.collection === collection && issue.index === -1,
    )?.message ?? ""
  );
}

function describeAdded(result: {
  properties: number;
  events: number;
  services: number;
}): string {
  const parts: string[] = [];
  if (result.properties > 0) parts.push(`${result.properties} 个属性`);
  if (result.events > 0) parts.push(`${result.events} 个事件`);
  if (result.services > 0) parts.push(`${result.services} 个服务`);
  return parts.length > 0 ? `已添加 ${parts.join("、")}` : "模板中的字段都已存在";
}

function onApplyTemplate(template: ThingModelTemplate): void {
  ElMessage.success(describeAdded(applyTemplate(template)));
}

function onImportPoints(rows: PropertyRow[]): void {
  const added = importProperties(rows);
  ElMessage.success(
    added > 0 ? `已从采集点生成 ${added} 个属性` : "这些采集点已经都在物模型里了",
  );
}

function exportModel(): void {
  const text = JSON.stringify(toPayload(), null, 2);
  const blob = new Blob([text], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `${props.product.code}-物模型.json`;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 0);
}

function onModelCommand(command: string): void {
  if (command === "export") exportModel();
  else fileInput.value?.click();
}

async function importModel(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  if (!file) return;
  try {
    const text = await file.text();
    const parsed: unknown = JSON.parse(text);
    if (!replaceModel(parsed)) {
      ElMessage.error("这个文件不是有效的物模型 JSON");
      return;
    }
    ElMessage.success("物模型已载入，检查无误后创建草稿版本");
  } catch {
    ElMessage.error("JSON 解析失败，请检查文件格式");
  }
}

async function createDraft(): Promise<void> {
  const version = await saveDraft();
  if (version) emit("saved", version);
}
</script>

<style scoped>
.thing-model-editor {
  padding: 14px;
}

.editor-head {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 12px;
}

.editor-head h2 {
  margin: 0;
  color: var(--ink);
  font-size: var(--text-base);
  font-weight: 650;
}

.draft-hint {
  display: block;
  margin-top: 3px;
  color: var(--muted);
  font-size: var(--text-xs);
  line-height: 1.5;
}

.editor-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.editor-actions :deep(.el-dropdown) {
  display: inline-flex;
  align-items: center;
}

.editor-actions :deep(.el-dropdown button.plain-button) {
  line-height: 18px;
}

.plain-button {
  padding: 5px 10px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--card);
  color: var(--ink);
  font-size: 12px;
  white-space: nowrap;
}

.plain-button:hover {
  border-color: color-mix(in srgb, var(--blue) 30%, var(--line));
  color: var(--blue);
}

.plain-button.primary {
  border-color: color-mix(in srgb, var(--blue) 35%, var(--line));
  color: var(--blue);
  font-weight: 600;
}

.plain-button.primary:hover {
  background: color-mix(in srgb, var(--blue) 7%, var(--card));
}

.file-input {
  display: none;
}

.model-error {
  margin: 0 0 12px;
  padding: 8px 11px;
  border: 1px solid color-mix(in srgb, var(--red) 26%, var(--line));
  border-radius: 8px;
  background: color-mix(in srgb, var(--red) 6%, var(--card));
  color: var(--red);
  font-size: 12px;
  line-height: 1.5;
}

.model-section {
  display: grid;
  gap: 10px;
  padding: 14px 0;
  border-top: 1px solid var(--line);
}

.model-section:first-of-type {
  padding-top: 0;
  border-top: 0;
}

.section-head {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
}

.section-head h3 {
  margin: 0;
  color: var(--ink);
  font-size: 13px;
  font-weight: 600;
}

.section-hint {
  margin: 2px 0 0;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.5;
}

.add-button {
  padding: 5px 12px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--card);
  color: var(--ink);
  font-size: 12px;
  font-weight: 600;
}

.add-button:hover {
  border-color: color-mix(in srgb, var(--blue) 30%, var(--line));
  color: var(--blue);
}

.section-error {
  margin: 0;
  color: var(--red);
  font-size: 12px;
  line-height: 1.5;
}

.empty-hint {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.6;
}

.empty-start {
  display: grid;
  gap: 8px;
}

.empty-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.empty-button {
  padding: 6px 12px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--card);
  color: var(--ink);
  font-size: 12px;
}

.empty-button.primary {
  border-color: color-mix(in srgb, var(--blue) 35%, var(--line));
  color: var(--blue);
  font-weight: 600;
}

.empty-button:hover {
  border-color: color-mix(in srgb, var(--blue) 30%, var(--line));
  color: var(--blue);
}

.editor-footer {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: 10px;
  padding-top: 14px;
  border-top: 1px solid var(--line);
}

.editor-footer .section-error {
  margin-right: auto;
}
</style>
