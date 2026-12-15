<template>
  <div class="editor-page" data-testid="dashboard-editor">
    <header class="editor-topbar">
      <div class="topbar-left">
        <button
          type="button"
          class="top-button"
          data-testid="editor-back"
          @click="goBack"
        >
          返回
        </button>
        <div class="name-block">
          <span class="dash-code mono">{{ code || "dashboard" }}</span>
          <el-input
            :model-value="name"
            class="name-input"
            maxlength="128"
            placeholder="看板名称"
            :disabled="!canWrite"
            data-testid="editor-name"
            @update:model-value="onNameInput"
          />
        </div>
      </div>
      <div class="topbar-actions">
        <span v-if="dirty" class="dirty-note" data-testid="editor-dirty">
          有未保存的修改
        </span>
        <span v-else-if="notice" class="saved-note" data-testid="editor-saved">
          {{ notice }}
        </span>
        <button
          type="button"
          class="top-button"
          data-testid="editor-preview"
          @click="goPreview"
        >
          预览
        </button>
        <button
          v-if="canWrite"
          type="button"
          class="top-button"
          data-testid="editor-undo"
          title="撤销"
          aria-label="撤销"
          :disabled="!canUndo"
          @click="undo"
        >
          撤销
        </button>
        <button
          v-if="canWrite"
          type="button"
          class="top-button"
          data-testid="editor-redo"
          title="重做"
          aria-label="重做"
          :disabled="!canRedo"
          @click="redo"
        >
          重做
        </button>
        <button
          v-if="canWrite"
          type="button"
          class="top-button"
          data-testid="editor-settings"
          @click="settingsOpen = true"
        >
          看板设置
        </button>
        <button
          v-if="canWrite"
          type="button"
          class="top-button primary"
          data-testid="dashboard-save"
          :disabled="saving || loading || Boolean(loadError)"
          @click="save"
        >
          {{ saving ? "保存中…" : "保存" }}
        </button>
      </div>
    </header>

    <p
      v-if="loadError"
      class="banner error"
      role="alert"
      data-testid="editor-load-error"
    >
      <span>{{ loadError }}</span>
      <button type="button" class="banner-action" @click="load()">重试</button>
    </p>

    <p
      v-if="error"
      class="banner error"
      role="alert"
      data-testid="editor-error"
    >
      {{ error }}
    </p>

    <div
      v-if="conflict"
      class="banner conflict"
      role="alert"
      data-testid="editor-conflict"
    >
      <span>保存冲突：{{ conflictMessage }}</span>
      <button
        type="button"
        class="banner-action"
        data-testid="editor-reload"
        @click="reloadFromServer"
      >
        重新加载
      </button>
    </div>

    <p v-if="loading" class="editor-loading" role="status">正在加载看板…</p>

    <div v-else-if="!loadError" class="editor-body" :class="{ 'is-readonly': !canWrite }">
      <aside v-if="canWrite" class="editor-palette">
        <WidgetPalette :used-types="usedWidgetTypes" @add="addWidget" />
      </aside>

      <section class="editor-canvas-pane">
        <div class="canvas-toolbar">
          <span>{{ widgets.length }} 个组件</span>
          <span v-if="canWrite" class="canvas-hint">
            {{
              settings.mode === "scada"
                ? "自由组态：组件可重叠摆放，拖拽标题移动，右下角缩放"
                : "拖拽标题移动，右下角缩放；重叠位置会自动回退"
            }}
          </span>
        </div>
        <p
          v-if="canWrite"
          class="shortcut-hint"
          data-testid="editor-shortcut-hint"
        >
          Ctrl+Z 撤销 · Ctrl+C/V 复制粘贴 · Ctrl+D 复制组件
        </p>
        <DashboardTemplates
          v-if="canWrite && widgets.length === 0"
          @apply="applyTemplate"
        />
        <DashboardCanvas
          :widgets="widgets"
          :selected-id="selectedId"
          :readonly="!canWrite"
          :mode="settings.mode"
          :theme="settings.theme"
          @select="selectWidget"
          @update="updateWidgetRect"
          @reject="onDropRejected"
        />
      </section>

      <aside v-if="canWrite" class="editor-properties">
        <WidgetProperties
          :widget="selectedWidget"
          :variables="allVariables"
          @update="changeWidget"
          @remove="removeWidget"
        />
        <VariablesEditor :variables="variables" @update="updateVariables" />
        <section class="entities-editor" aria-label="看板实体别名">
          <header class="entities-head">
            <span>实体别名</span>
            <el-button size="small" @click="addEntity">添加</el-button>
          </header>
          <p class="entities-hint">
            实体解析为设备后，会作为“变量：key”出现在组件设备选择器中。
          </p>
          <div
            v-for="(entity, index) in entities"
            :key="index"
            class="entity-row"
          >
            <el-input
              :model-value="entity.key"
              size="small"
              placeholder="key"
              @update:model-value="updateEntity(index, 'key', $event)"
            />
            <el-input
              :model-value="entity.name ?? ''"
              size="small"
              placeholder="显示名"
              @update:model-value="updateEntity(index, 'name', $event)"
            />
            <el-select
              :model-value="entity.selector.type"
              size="small"
              @update:model-value="updateEntity(index, 'type', $event)"
            >
              <el-option label="设备" value="device" />
              <el-option label="站点" value="site" />
              <el-option label="产品" value="product" />
              <el-option label="分组" value="group" />
              <el-option label="标签" value="tag" />
            </el-select>
            <template v-if="entity.selector.type === 'tag'">
              <el-input
                :model-value="entity.selector.key ?? ''"
                size="small"
                placeholder="标签键"
                @update:model-value="updateEntity(index, 'tagKey', $event)"
              />
              <el-input
                :model-value="entity.selector.value ?? ''"
                size="small"
                placeholder="标签值（可选）"
                @update:model-value="updateEntity(index, 'tagValue', $event)"
              />
            </template>
            <el-select
              v-else
              :model-value="entity.selector.id"
              size="small"
              filterable
              placeholder="选择目标"
              @update:model-value="updateEntity(index, 'id', $event)"
            >
              <el-option
                v-for="option in entityTargetOptions(entity)"
                :key="option.id"
                :label="option.label"
                :value="option.id"
              />
            </el-select>
            <el-button size="small" @click="removeEntity(index)">删除</el-button>
          </div>
        </section>
      </aside>
    </div>

    <el-dialog
      v-model="settingsOpen"
      title="看板设置"
      width="560px"
      :close-on-click-modal="false"
      data-testid="editor-settings-dialog"
    >
      <div class="settings-form">
        <label class="field">
          <span class="field-label">默认时间范围</span>
          <el-select
            :model-value="settings.timeRange"
            data-testid="settings-range"
            @update:model-value="onRangeChange"
          >
            <el-option
              v-for="range in DASHBOARD_RANGES"
              :key="range"
              :label="RANGE_LABELS[range]"
              :value="range"
            />
          </el-select>
          <span class="field-hint">
            所有未单独设置时间范围的组件都会使用该范围。
          </span>
        </label>

        <label class="field">
          <span class="field-label">主题</span>
          <el-select
            :model-value="settings.theme"
            data-testid="settings-theme"
            @update:model-value="onThemeChange"
          >
            <el-option label="浅色" value="light" />
            <el-option label="控制室" value="control" />
          </el-select>
          <span class="field-hint">
            控制室主题使用深色背景，适合大屏与值班室。
          </span>
        </label>

        <label class="field">
          <span class="field-label">布局模式</span>
          <el-select
            :model-value="settings.mode"
            data-testid="settings-mode"
            @update:model-value="onModeChange"
          >
            <el-option label="网格" value="grid" />
            <el-option label="自由组态" value="scada" />
          </el-select>
          <span class="field-hint">
            自由组态允许组件重叠摆放，但仍保存在同一看板文档中。
          </span>
        </label>

        <div class="field switch-field">
          <div class="switch-copy">
            <span class="field-label">响应式断点</span>
            <span class="field-hint">
              按宽度自动切换 12 / 6 / 3 列；关闭后始终使用 12 列。
            </span>
          </div>
          <el-switch
            :model-value="settings.responsive"
            data-testid="settings-responsive"
            @update:model-value="onResponsiveChange"
          />
        </div>
      </div>

      <template #footer>
        <el-button data-testid="settings-close" @click="settingsOpen = false">
          完成
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import {
  computed,
  onBeforeUnmount,
  onMounted,
  ref,
  watch,
} from "vue";
import { onBeforeRouteLeave, useRoute, useRouter } from "vue-router";
import { dashboardsApi } from "../../api/dashboards";
import { apiErrorStatus, errorMessage, isAbortError } from "../../api/errors";
import { useAuthStore } from "../../stores/auth";
import DashboardCanvas from "./components/DashboardCanvas.vue";
import VariablesEditor from "./components/VariablesEditor.vue";
import WidgetPalette from "./components/WidgetPalette.vue";
import DashboardTemplates from "./components/DashboardTemplates.vue";
import WidgetProperties from "./components/WidgetProperties.vue";
import {
  GRID_COLUMNS,
  GAP,
  ROW_HEIGHT,
  clampRect,
  findFreeSlot,
  type GridRect,
} from "./grid";
import {
  DASHBOARD_RANGES,
  DEFAULT_DASHBOARD_SETTINGS,
  dashboardSettingsFrom,
  isWidgetType,
  validateVariables,
  type DashboardLayout,
  type DashboardMode,
  type DashboardRange,
  type DashboardSettings,
  type DashboardTheme,
  type DashboardVariable,
  type DashboardWidget,
  type DashboardEntity,
  type WidgetBreakpoints,
  type WidgetType,
} from "./types";
import { getWidgetDefinition } from "./widgets/registry";
import { devicesApi, productsApi, sitesApi, type Device, type Product, type Site } from "../../api/d2";
import { deviceGroupsApi, type DeviceGroup } from "../../api/d3";

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();
const canWrite = computed(() => auth.can("dashboard.dashboard.write"));

const dashboardId = computed(() => Number(route.params.id));

const loading = ref(true);
const loadError = ref("");
const error = ref("");
const notice = ref("");
const conflict = ref(false);
const conflictMessage = ref("");
const saving = ref(false);
const dirty = ref(false);

const code = ref("");
const name = ref("");
const description = ref("");
const version = ref(0);
const widgets = ref<DashboardWidget[]>([]);
const variables = ref<DashboardVariable[]>([]);
const entities = ref<DashboardEntity[]>([]);
const entityDevices = ref<Device[]>([]);
const entityProducts = ref<Product[]>([]);
const entitySites = ref<Site[]>([]);
const entityGroups = ref<DeviceGroup[]>([]);
const selectedId = ref<string | null>(null);

const settingsOpen = ref(false);
const settings = ref<DashboardSettings>({
  ...DEFAULT_DASHBOARD_SETTINGS,
});

/**
 * Layout keys the editor does not own. They are round-tripped untouched so a
 * newer document does not lose fields when this editor saves.
 */
const KNOWN_LAYOUT_KEYS = new Set([
  "columns",
  "rowHeight",
  "gap",
  "time_window",
  "theme",
  "mode",
  "responsive",
]);
const layoutExtras = ref<Record<string, unknown>>({});

const RANGE_LABELS: Record<DashboardRange, string> = {
  "1h": "最近 1 小时",
  "24h": "最近 24 小时",
  "7d": "最近 7 天",
  "30d": "最近 30 天",
};

const selectedWidget = computed<DashboardWidget | null>(
  () => widgets.value.find((widget) => widget.id === selectedId.value) ?? null,
);

const resolvedEntityIds = ref<Record<string, number[]>>({});

function localEntityDeviceId(entity: DashboardEntity): number | null {
  const selector = entity.selector;
  if (selector.type === "device") return selector.id ?? null;
  if (selector.type === "site") {
    return entityDevices.value.find((device) => device.site_id === selector.id)?.id ?? null;
  }
  if (selector.type === "product") {
    return entityDevices.value.find((device) => device.product_id === selector.id)?.id ?? null;
  }
  return null;
}

const entityVariables = computed<DashboardVariable[]>(() =>
  entities.value.flatMap((entity) => {
    const first =
      resolvedEntityIds.value[entity.key]?.[0] ?? localEntityDeviceId(entity);
    if (!first) return [];
    return [
      {
        key: entity.key,
        type: "device" as const,
        default: first,
        label: entity.name || entity.key,
      },
    ];
  }),
);

const allVariables = computed(() => [
  ...variables.value,
  ...entityVariables.value,
]);

const usedWidgetTypes = computed<WidgetType[]>(() => [
  ...new Set(widgets.value.map((widget) => widget.type)),
]);

/**
 * Editing history is a stack of whole-document snapshots, not a command log:
 * the editor keeps one document model and each entry is a copy of the fields a
 * user can change. Layout settings will join this shape when they land.
 */
interface EditorSnapshot {
  widgets: DashboardWidget[];
  variables: DashboardVariable[];
  entities: DashboardEntity[];
  name: string;
  code: string;
  description: string;
  settings: DashboardSettings;
}

const HISTORY_LIMIT = 50;
const HISTORY_COALESCE_MS = 500;

const undoStack = ref<EditorSnapshot[]>([]);
const redoStack = ref<EditorSnapshot[]>([]);
const canUndo = computed(() => undoStack.value.length > 0);
const canRedo = computed(() => redoStack.value.length > 0);

/** Saved state used to decide `dirty`; updated on load and save only. */
let baselineSnapshot: EditorSnapshot | null = null;
let clipboardWidget: DashboardWidget | null = null;
let lastHistoryLabel = "";
let lastHistoryAt = 0;

let loadController: AbortController | null = null;
let noticeTimer: ReturnType<typeof setTimeout> | undefined;
let widgetSequence = 0;

function cloneWidget(source: DashboardWidget): DashboardWidget {
  const clone: DashboardWidget = {
    ...source,
    config: JSON.parse(JSON.stringify(source.config)) as Record<
      string,
      unknown
    >,
  };
  if (source.breakpoints) {
    const breakpoints: WidgetBreakpoints = {};
    if (source.breakpoints.sm) {
      breakpoints.sm = { ...source.breakpoints.sm };
    }
    if (source.breakpoints.md) {
      breakpoints.md = { ...source.breakpoints.md };
    }
    clone.breakpoints = breakpoints;
  }
  return clone;
}

function cloneWidgets(source: DashboardWidget[]): DashboardWidget[] {
  return source.map(cloneWidget);
}

function cloneVariables(
  source: DashboardVariable[],
): DashboardVariable[] {
  return source.map((variable) => ({ ...variable }));
}

function cloneEntities(source: DashboardEntity[]): DashboardEntity[] {
  return source.map((entity) => ({
    ...entity,
    selector: { ...entity.selector },
  }));
}

async function loadEntitySources(): Promise<void> {
  try {
    const [deviceRows, productRows, siteRows, groupRows, resolved] =
      await Promise.all([
        devicesApi.list(),
        productsApi.list(),
        sitesApi.list(),
        deviceGroupsApi.list(),
        dashboardsApi.entities(dashboardId.value).catch(() => []),
      ]);
    entityDevices.value = deviceRows;
    entityProducts.value = productRows;
    entitySites.value = siteRows;
    entityGroups.value = groupRows;
    resolvedEntityIds.value = Object.fromEntries(
      resolved.map((item) => [item.key, item.device_ids]),
    );
  } catch {
    entityDevices.value = [];
    entityProducts.value = [];
    entitySites.value = [];
    entityGroups.value = [];
  }
}

function entityTargetOptions(entity: DashboardEntity) {
  if (entity.selector.type === "device") {
    return entityDevices.value.map((row) => ({
      id: row.id,
      label: `${row.name} (${row.code})`,
    }));
  }
  if (entity.selector.type === "site") {
    return entitySites.value.map((row) => ({ id: row.id, label: row.name }));
  }
  if (entity.selector.type === "product") {
    return entityProducts.value.map((row) => ({ id: row.id, label: row.name }));
  }
  if (entity.selector.type === "group") {
    return entityGroups.value.map((row) => ({ id: row.id, label: row.name }));
  }
  return [];
}

function addEntity(): void {
  recordHistory("entities");
  entities.value = [
    ...entities.value,
    { key: "", name: "", selector: { type: "device", id: undefined } },
  ];
  updateDirty();
}

function removeEntity(index: number): void {
  recordHistory("entities");
  entities.value = entities.value.filter((_, item) => item !== index);
  updateDirty();
}

function updateEntity(
  index: number,
  field: "key" | "name" | "type" | "id" | "tagKey" | "tagValue",
  value: unknown,
): void {
  recordHistory("entities");
  entities.value = entities.value.map((entity, item) => {
    if (item !== index) return entity;
    if (field === "key") return { ...entity, key: String(value ?? "") };
    if (field === "name") return { ...entity, name: String(value ?? "") };
    if (field === "type") {
      return {
        ...entity,
        selector: { type: value as DashboardEntity["selector"]["type"] },
      };
    }
    if (field === "id") {
      return {
        ...entity,
        selector: { ...entity.selector, id: Number(value) || undefined },
      };
    }
    return {
      ...entity,
      selector: {
        ...entity.selector,
        [field === "tagKey" ? "key" : "value"]: String(value ?? ""),
      },
    };
  });
  updateDirty();
}

function currentSnapshot(): EditorSnapshot {
  return {
    widgets: cloneWidgets(widgets.value),
    variables: cloneVariables(variables.value),
    entities: cloneEntities(entities.value),
    name: name.value,
    code: code.value,
    description: description.value,
    settings: { ...settings.value },
  };
}

function snapshotsEqual(a: EditorSnapshot, b: EditorSnapshot): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}

/** Recompute `dirty` from the saved baseline so undo can clear it again. */
function updateDirty(): void {
  dirty.value =
    baselineSnapshot !== null &&
    !snapshotsEqual(currentSnapshot(), baselineSnapshot);
}

/**
 * Capture the document before a mutation. Rapid edits carrying the same label
 * (typing a title) coalesce into a single undo entry; a different label or a
 * pause longer than 500 ms starts a new one.
 */
function recordHistory(label: string): void {
  const now = Date.now();
  if (
    label === lastHistoryLabel &&
    now - lastHistoryAt < HISTORY_COALESCE_MS
  ) {
    lastHistoryAt = now;
    return;
  }
  const snapshot = currentSnapshot();
  const top = undoStack.value[undoStack.value.length - 1];
  if (top && snapshotsEqual(top, snapshot)) {
    lastHistoryLabel = label;
    lastHistoryAt = now;
    return;
  }
  undoStack.value = [...undoStack.value, snapshot].slice(-HISTORY_LIMIT);
  redoStack.value = [];
  lastHistoryLabel = label;
  lastHistoryAt = now;
}

function resetHistory(): void {
  undoStack.value = [];
  redoStack.value = [];
  lastHistoryLabel = "";
  lastHistoryAt = 0;
  baselineSnapshot = currentSnapshot();
  dirty.value = false;
}

function applySnapshot(snapshot: EditorSnapshot): void {
  widgets.value = cloneWidgets(snapshot.widgets);
  variables.value = cloneVariables(snapshot.variables);
  entities.value = cloneEntities(snapshot.entities);
  name.value = snapshot.name;
  code.value = snapshot.code;
  description.value = snapshot.description;
  settings.value = { ...snapshot.settings };
  const selectionExists = widgets.value.some(
    (widget) => widget.id === selectedId.value,
  );
  if (!selectionExists) {
    selectedId.value = widgets.value[0]?.id ?? null;
  }
  updateDirty();
}

function undo(): void {
  const previous = undoStack.value[undoStack.value.length - 1];
  if (!previous) return;
  undoStack.value = undoStack.value.slice(0, -1);
  redoStack.value = [...redoStack.value, currentSnapshot()];
  applySnapshot(previous);
  lastHistoryLabel = "";
  lastHistoryAt = 0;
}

function redo(): void {
  const next = redoStack.value[redoStack.value.length - 1];
  if (!next) return;
  redoStack.value = redoStack.value.slice(0, -1);
  undoStack.value = [...undoStack.value, currentSnapshot()].slice(
    -HISTORY_LIMIT,
  );
  applySnapshot(next);
  lastHistoryLabel = "";
  lastHistoryAt = 0;
}

function copySelectedWidget(): void {
  const widget = selectedWidget.value;
  if (!widget) return;
  clipboardWidget = cloneWidget(widget);
  showNotice("已复制组件");
}

function insertWidgetCopy(
  source: DashboardWidget,
  label: string,
  message: string,
): void {
  recordHistory(label);
  const rect = clampRect({
    x: source.x,
    y: source.y + 1,
    w: source.w,
    h: source.h,
  });
  const widget: DashboardWidget = {
    ...cloneWidget(source),
    id: makeWidgetId(),
    ...rect,
  };
  widgets.value = [...widgets.value, widget];
  selectedId.value = widget.id;
  updateDirty();
  showNotice(message);
}

function pasteClipboard(): void {
  if (!clipboardWidget) return;
  insertWidgetCopy(clipboardWidget, "paste", "已粘贴组件");
}

function duplicateSelectedWidget(): void {
  const widget = selectedWidget.value;
  if (!widget) return;
  insertWidgetCopy(widget, "duplicate", "已复制组件");
}

function showNotice(message: string): void {
  notice.value = message;
  if (noticeTimer) clearTimeout(noticeTimer);
  noticeTimer = setTimeout(() => {
    notice.value = "";
  }, 3200);
}

function makeWidgetId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return `w-${crypto.randomUUID()}`;
  }
  widgetSequence += 1;
  return `w-${Date.now().toString(36)}-${widgetSequence}`;
}

function normalizeBreakpointRect(raw: unknown) {
  if (raw === null || typeof raw !== "object") return null;
  const source = raw as Record<string, unknown>;
  const values = ["x", "y", "w", "h"].map((key) => Number(source[key]));
  if (!values.every((value) => Number.isFinite(value))) return null;
  const [x, y, w, h] = values;
  return clampRect({ x, y, w, h });
}

/** Keep stored overrides but re-clamp them to the 12-column contract. */
function normalizeBreakpoints(raw: unknown): WidgetBreakpoints | undefined {
  if (raw === null || typeof raw !== "object" || Array.isArray(raw)) {
    return undefined;
  }
  const source = raw as Record<string, unknown>;
  const result: WidgetBreakpoints = {};
  const sm = normalizeBreakpointRect(source.sm);
  const md = normalizeBreakpointRect(source.md);
  if (sm) result.sm = sm;
  if (md) result.md = md;
  return result.sm || result.md ? result : undefined;
}

function normalizeWidget(raw: unknown): DashboardWidget | null {
  if (raw === null || typeof raw !== "object") return null;
  const source = raw as Record<string, unknown>;
  if (typeof source.id !== "string" || !source.id) return null;
  if (!isWidgetType(source.type)) return null;
  const definition = getWidgetDefinition(source.type);
  const rect = clampRect({
    x: Number(source.x) || 0,
    y: Number(source.y) || 0,
    w: Number(source.w) || 1,
    h: Number(source.h) || 1,
  });
  const rawConfig =
    source.config !== null && typeof source.config === "object"
      ? (source.config as Record<string, unknown>)
      : {};
  const widget: DashboardWidget = {
    id: source.id,
    type: source.type,
    title:
      typeof source.title === "string"
        ? source.title
        : definition.label,
    ...rect,
    config: { ...definition.defaultConfig(), ...rawConfig },
  };
  const breakpoints = normalizeBreakpoints(source.breakpoints);
  if (breakpoints) widget.breakpoints = breakpoints;
  return widget;
}

function normalizeVariable(raw: unknown): DashboardVariable | null {
  if (raw === null || typeof raw !== "object") return null;
  const source = raw as Record<string, unknown>;
  const keyCandidate =
    typeof source.key === "string"
      ? source.key
      : typeof source.name === "string"
        ? source.name
        : "";
  if (!keyCandidate) return null;
  const type =
    source.type === "point" || source.type === "site"
      ? source.type
      : "device";
  const defaultValue =
    typeof source.default === "number" || typeof source.default === "string"
      ? source.default
      : type === "point"
        ? ""
        : 0;
  const variable: DashboardVariable = {
    key: keyCandidate,
    type,
    default: defaultValue,
  };
  if (typeof source.label === "string" && source.label) {
    variable.label = source.label;
  }
  return variable;
}

async function load(): Promise<void> {
  if (!Number.isInteger(dashboardId.value) || dashboardId.value <= 0) {
    loading.value = false;
    loadError.value = "无效的看板 ID。";
    return;
  }
  loadController?.abort();
  const controller = new AbortController();
  loadController = controller;
  loading.value = true;
  loadError.value = "";
  error.value = "";
  try {
    const document = await dashboardsApi.get(
      dashboardId.value,
      controller.signal,
    );
    if (controller.signal.aborted) return;
    version.value = document.version;
    code.value = document.code;
    name.value = document.name;
    description.value = document.description;
    widgets.value = (document.widgets ?? [])
      .map(normalizeWidget)
      .filter((widget): widget is DashboardWidget => widget !== null);
    variables.value = (document.variables ?? [])
      .map(normalizeVariable)
      .filter((variable): variable is DashboardVariable => variable !== null);
    entities.value = (document.entities ?? []).map((entity) => ({
      key: entity.key,
      name: entity.name,
      selector: { ...entity.selector },
    }));
    await loadEntitySources();
    settings.value = dashboardSettingsFrom(
      document.layout as Partial<DashboardLayout> | null,
    );
    layoutExtras.value = Object.fromEntries(
      Object.entries(
        (document.layout ?? {}) as Record<string, unknown>,
      ).filter(([key]) => !KNOWN_LAYOUT_KEYS.has(key)),
    );
    selectedId.value = widgets.value[0]?.id ?? null;
    resetHistory();
    settingsOpen.value = false;
    conflict.value = false;
    conflictMessage.value = "";
    notice.value = "";
  } catch (reason) {
    if (isAbortError(reason) || controller.signal.aborted) return;
    loadError.value = `看板加载失败：${errorMessage(reason)}`;
  } finally {
    if (loadController === controller) loading.value = false;
  }
}

function onNameInput(value: string): void {
  recordHistory("name");
  name.value = String(value ?? "");
  updateDirty();
}

/** Settings changes are part of the document, so they join undo history. */
function applySettings(
  patch: Partial<DashboardSettings>,
  label: string,
): void {
  recordHistory(label);
  settings.value = { ...settings.value, ...patch };
  updateDirty();
}

function onRangeChange(value: unknown): void {
  const range = String(value) as DashboardRange;
  if (!DASHBOARD_RANGES.includes(range)) return;
  applySettings({ timeRange: range }, "settings:range");
}

function onThemeChange(value: unknown): void {
  const theme: DashboardTheme = value === "control" ? "control" : "light";
  applySettings({ theme }, "settings:theme");
}

function onModeChange(value: unknown): void {
  const mode: DashboardMode = value === "scada" ? "scada" : "grid";
  applySettings({ mode }, "settings:mode");
}

function onResponsiveChange(value: unknown): void {
  applySettings({ responsive: Boolean(value) }, "settings:responsive");
}

function insertWidget(type: WidgetType): void {
  const definition = getWidgetDefinition(type);
  const slot = findFreeSlot(
    widgets.value,
    definition.defaultW,
    definition.defaultH,
  );
  const widget: DashboardWidget = {
    id: makeWidgetId(),
    type,
    title: definition.label,
    ...slot,
    config: definition.defaultConfig(),
  };
  widgets.value = [...widgets.value, widget];
  selectedId.value = widget.id;
}

function addWidget(type: WidgetType): void {
  recordHistory("add");
  insertWidget(type);
  updateDirty();
}

function applyTemplate(types: WidgetType[]): void {
  if (types.length === 0) return;
  recordHistory("template");
  for (const type of types) insertWidget(type);
  updateDirty();
  showNotice(`已按模板放入 ${types.length} 个组件，可继续拖拽调整。`);
}

function selectWidget(id: string): void {
  selectedId.value = id;
}

function updateWidgetRect(id: string, rect: GridRect): void {
  const index = widgets.value.findIndex((widget) => widget.id === id);
  if (index < 0) return;
  recordHistory("rect");
  const next = clampRect(rect);
  widgets.value = widgets.value.map((widget, other) =>
    other === index ? { ...widget, ...next } : widget,
  );
  updateDirty();
}

function onDropRejected(): void {
  showNotice("位置与其他组件重叠，已恢复原位置。");
}

function changedConfigKey(
  previous: DashboardWidget,
  next: DashboardWidget,
): string {
  const keys = new Set([
    ...Object.keys(previous.config),
    ...Object.keys(next.config),
  ]);
  for (const key of keys) {
    if (
      JSON.stringify(previous.config[key]) !==
      JSON.stringify(next.config[key])
    ) {
      return key;
    }
  }
  return "";
}

function changeWidget(next: DashboardWidget): void {
  const previous = widgets.value.find((widget) => widget.id === next.id);
  let label = "widget";
  if (previous) {
    if (previous.title !== next.title) {
      label = "widget:title";
    } else {
      const key = changedConfigKey(previous, next);
      if (key) label = `widget:config:${key}`;
    }
  }
  recordHistory(label);
  widgets.value = widgets.value.map((widget) =>
    widget.id === next.id ? next : widget,
  );
  updateDirty();
}

function removeWidget(id: string): void {
  recordHistory("remove");
  widgets.value = widgets.value.filter((widget) => widget.id !== id);
  if (selectedId.value === id) {
    selectedId.value = widgets.value[0]?.id ?? null;
  }
  updateDirty();
}

function updateVariables(next: DashboardVariable[]): void {
  recordHistory("variables");
  variables.value = next;
  updateDirty();
}

async function save(): Promise<void> {
  if (saving.value || loading.value) return;
  error.value = "";
  const trimmedName = name.value.trim();
  if (!trimmedName) {
    error.value = "请输入看板名称。";
    return;
  }
  if (trimmedName.length > 128) {
    error.value = "看板名称不能超过 128 个字符。";
    return;
  }
  const variableError = validateVariables(variables.value);
  if (variableError) {
    error.value = variableError;
    return;
  }
  const longTitle = widgets.value.find(
    (widget) => widget.title.length > 128,
  );
  if (longTitle) {
    error.value = "组件标题不能超过 128 个字符。";
    return;
  }

  saving.value = true;
  try {
    const layout: DashboardLayout = {
      ...layoutExtras.value,
      columns: GRID_COLUMNS,
      rowHeight: ROW_HEIGHT,
      gap: GAP,
      time_window: { range: settings.value.timeRange },
      theme: settings.value.theme,
      mode: settings.value.mode,
      responsive: settings.value.responsive,
    };
    const document = await dashboardsApi.update(dashboardId.value, {
      version: version.value,
      name: trimmedName,
      code: code.value,
      description: description.value,
      layout,
      widgets: widgets.value.map((widget) => ({
        ...widget,
        config: { ...widget.config },
      })),
      variables: variables.value.map((variable) => ({ ...variable })),
      entities: cloneEntities(entities.value),
    });
    version.value = document.version;
    code.value = document.code;
    name.value = document.name;
    description.value = document.description;
    // Saving keeps the undo stack but moves the dirty baseline forward.
    baselineSnapshot = currentSnapshot();
    lastHistoryLabel = "";
    lastHistoryAt = 0;
    dirty.value = false;
    conflict.value = false;
    conflictMessage.value = "";
    await loadEntitySources();
    showNotice("已保存");
  } catch (reason) {
    if (apiErrorStatus(reason) === 409) {
      conflict.value = true;
      conflictMessage.value =
        errorMessage(reason) || "看板已被其他人修改，请重新加载后再保存。";
    } else {
      error.value = `保存失败：${errorMessage(reason)}`;
    }
  } finally {
    saving.value = false;
  }
}

function confirmLeave(): boolean {
  if (!dirty.value) return true;
  return window.confirm("有未保存的修改，确定离开吗？");
}

function goBack(): void {
  if (!confirmLeave()) return;
  dirty.value = false;
  void router.push("/dashboards");
}

function goPreview(): void {
  if (!confirmLeave()) return;
  dirty.value = false;
  void router.push(`/dashboards/${dashboardId.value}`);
}

async function reloadFromServer(): Promise<void> {
  if (
    !window.confirm("重新加载将丢弃本地未保存的修改，确定继续？")
  ) {
    return;
  }
  await load();
}

function isEditableTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  const tag = target.tagName;
  return (
    tag === "INPUT" ||
    tag === "TEXTAREA" ||
    tag === "SELECT" ||
    target.isContentEditable
  );
}

function onKeydown(event: KeyboardEvent): void {
  const mod = event.ctrlKey || event.metaKey;
  // Saving works from any focus target, including text fields.
  if (mod && event.key.toLowerCase() === "s") {
    event.preventDefault();
    void save();
    return;
  }
  if (!mod || isEditableTarget(event.target) || !canWrite.value) return;
  const key = event.key.toLowerCase();
  if (key === "z") {
    event.preventDefault();
    if (event.shiftKey) redo();
    else undo();
    return;
  }
  if (key === "y") {
    event.preventDefault();
    redo();
    return;
  }
  if (key === "c") {
    event.preventDefault();
    copySelectedWidget();
    return;
  }
  if (key === "v") {
    event.preventDefault();
    pasteClipboard();
    return;
  }
  if (key === "d") {
    event.preventDefault();
    duplicateSelectedWidget();
  }
}

function onBeforeUnload(event: BeforeUnloadEvent): void {
  if (!dirty.value) return;
  event.preventDefault();
  event.returnValue = "";
}

onBeforeRouteLeave(() => confirmLeave());

onMounted(() => {
  void load();
  window.addEventListener("keydown", onKeydown);
  window.addEventListener("beforeunload", onBeforeUnload);
});

onBeforeUnmount(() => {
  loadController?.abort();
  if (noticeTimer) clearTimeout(noticeTimer);
  window.removeEventListener("keydown", onKeydown);
  window.removeEventListener("beforeunload", onBeforeUnload);
});

watch(
  () => route.params.id,
  (next, previous) => {
    if (next !== previous && route.path.endsWith("/edit")) void load();
  },
);
</script>

<style scoped>
.editor-page {
  display: grid;
  gap: 12px;
  min-width: 0;
}

.editor-topbar {
  position: sticky;
  top: 0;
  z-index: 20;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 9px 12px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: color-mix(in srgb, var(--card) 92%, transparent);
  box-shadow: var(--shadow-1);
  backdrop-filter: blur(8px);
}

.topbar-left {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 10px;
}

.name-block {
  display: grid;
  min-width: 240px;
  flex: 1;
  gap: 1px;
}

.dash-code {
  color: var(--muted);
  font-size: 12px;
  letter-spacing: 0.06em;
  text-transform: uppercase;
}

.name-input {
  max-width: 420px;
}

.topbar-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 7px;
}

.top-button {
  padding: 5px 12px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--card);
  color: var(--ink);
  font-size: 12px;
}

.top-button:hover:not(:disabled) {
  border-color: color-mix(in srgb, var(--blue) 32%, var(--line));
  color: var(--blue);
}

.top-button.primary {
  border-color: var(--blue);
  background: var(--blue);
  color: #fff;
}

.top-button.primary:hover:not(:disabled) {
  background: color-mix(in srgb, var(--blue) 88%, #000);
  color: #fff;
}

.top-button:disabled {
  opacity: 0.5;
}

.dirty-note {
  color: var(--amber);
  font-size: 12px;
  font-weight: 600;
}

.saved-note {
  color: var(--green);
  font-size: 12px;
  font-weight: 600;
}

.banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin: 0;
  padding: 8px 12px;
  border: 1px solid color-mix(in srgb, var(--red) 30%, var(--line));
  border-radius: 8px;
  background: color-mix(in srgb, var(--red) 6%, var(--card));
  color: var(--red);
  font-size: 12px;
}

.banner.conflict {
  border-color: color-mix(in srgb, var(--amber) 34%, var(--line));
  background: color-mix(in srgb, var(--amber) 7%, var(--card));
  color: var(--amber);
}

.banner-action {
  flex: none;
  padding: 3px 9px;
  border: 1px solid currentColor;
  border-radius: 6px;
  background: transparent;
  color: inherit;
  font-size: 12px;
}

.editor-loading {
  margin: 40px 0;
  color: var(--muted);
  font-size: 13px;
  text-align: center;
}

.editor-body {
  display: grid;
  grid-template-columns: 228px minmax(0, 1fr) 352px;
  align-items: start;
  gap: 14px;
}

.editor-palette {
  position: sticky;
  top: 78px;
  padding: 13px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--card);
  box-shadow: var(--shadow-1);
}

.editor-canvas-pane {
  display: grid;
  min-width: 0;
  gap: 7px;
}

.canvas-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  color: var(--muted);
  font-size: 12px;
}

.canvas-hint {
  font-size: 12px;
}

.shortcut-hint {
  margin: -1px 0 0;
  color: var(--muted);
  font-size: 12px;
  letter-spacing: 0.01em;
}

.editor-properties {
  display: grid;
  gap: 12px;
}

.editor-body.is-readonly {
  grid-template-columns: minmax(0, 1fr);
}

.settings-form {
  display: grid;
  gap: 16px;
}

.settings-form .field {
  display: grid;
  gap: 6px;
}

.settings-form .field-label {
  color: var(--ink);
  font-size: 12px;
  font-weight: 600;
}

.settings-form .field-hint {
  color: var(--muted);
  font-size: 12px;
  line-height: 1.5;
}

.settings-form .switch-field {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
}

.settings-form .switch-copy {
  display: grid;
  gap: 4px;
}

.settings-form :deep(.el-select) {
  width: 100%;
}

@media (max-width: 1280px) {
  .editor-body {
    grid-template-columns: 208px minmax(0, 1fr) 310px;
  }
}

@media (max-width: 1100px) {
  .editor-body {
    grid-template-columns: 200px minmax(0, 1fr);
  }

  .editor-properties {
    grid-column: 1 / -1;
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
    align-items: start;
  }
}

@media (max-width: 760px) {
  .editor-body,
  .editor-properties {
    grid-template-columns: minmax(0, 1fr);
  }

  .editor-palette {
    position: static;
  }

  .name-block {
    min-width: 0;
    width: 100%;
  }

  .name-input {
    max-width: none;
  }
}
.entities-editor {
  margin-top: 14px;
  padding: 12px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--card);
}
.entities-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: var(--text-sm);
  font-weight: 600;
}
.entities-hint {
  margin: 6px 0 10px;
  color: var(--muted);
  font-size: var(--text-xs);
  line-height: 1.5;
}
.entity-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 6px;
  margin-bottom: 8px;
}
.entity-row .el-select,
.entity-row .el-button {
  width: 100%;
}
</style>
