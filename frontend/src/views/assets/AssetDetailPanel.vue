<template>
  <div class="detail-panel">
    <header class="panel-head">
      <div class="head-main">
        <h2 class="asset-name">{{ asset.name }}</h2>
        <span class="asset-code mono">{{ asset.code }}</span>
      </div>
      <div class="head-meta">
        <span class="chip">{{ typeName }}</span>
        <span class="chip">{{ asset.device_count ?? 0 }} 台设备</span>
        <span class="chip mono" data-testid="asset-id">#{{ asset.id }}</span>
      </div>
    </header>

    <p v-if="loading" class="state" role="status">正在加载资产数据…</p>
    <p v-else-if="error" class="state is-error" role="alert">{{ error }}</p>

    <template v-else>
      <section class="panel-section">
        <div class="section-head">
          <h3>属性</h3>
          <AppButton
            v-if="editable && attributes.length > 0"
            type="button"
            data-testid="asset-edit-attributes"
            @click="dialogOpen = true"
            size="sm"
          >
            编辑属性
          </AppButton>
        </div>

        <p v-if="attributes.length === 0" class="section-empty">
          该资产类型还没有定义属性。在「资产类型」中添加后，这里会显示实时值。
        </p>
        <table v-else class="data-table attr-table" data-testid="asset-attributes-table">
          <thead>
            <tr>
              <th>属性</th>
              <th>值</th>
              <th>来源</th>
              <th>更新时间</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="item in attributes"
              :key="item.definition_id"
              data-testid="asset-attribute-row"
            >
              <td>
                <span class="attr-name">{{ item.name }}</span>
                <span class="attr-code mono">{{ item.code }}</span>
              </td>
              <td class="attr-value">
                <el-input
                  v-if="editingId === item.definition_id"
                  v-model="editingValue"
                  class="inline-input"
                  size="small"
                  :aria-label="`编辑 ${item.name}`"
                  @keydown.enter.prevent="saveInline"
                  @keydown.esc.prevent="cancelInline"
                  @blur="saveInline"
                />
                <button
                  v-else-if="editable && item.source === 'static'"
                  type="button"
                  class="inline-value"
                  :title="`点击编辑 ${item.name}`"
                  @click="startInline(item)"
                >
                  {{ displayValue(item) }}
                </button>
                <span v-else>{{ displayValue(item) }}</span>
              </td>
              <td>
                <span v-if="item.source === 'telemetry'" class="source">
                  {{ bindingLabel(item) }}
                </span>
                <span v-else class="source">静态</span>
              </td>
              <td class="muted">{{ formatTime(item.received_ts) }}</td>
            </tr>
          </tbody>
        </table>
      </section>

      <section class="panel-section">
        <div class="section-head">
          <h3>关联设备</h3>
          <RouterLink class="section-link" to="/devices">设备管理</RouterLink>
        </div>
        <p v-if="devices.length === 0" class="section-empty">
          还没有设备挂到这台资产上。在设备详情中把「资产」设为它。
        </p>
        <ul v-else class="device-list">
          <li
            v-for="device in devices"
            :key="device.id"
            class="device-row"
            data-testid="asset-device-row"
          >
            <StatusText
              :label="device.connectivity_status === 'online' ? '在线' : '离线'"
              :tone="device.connectivity_status === 'online' ? 'online' : 'offline'"
            />
            <RouterLink class="device-link" :to="`/devices/${device.id}`">
              {{ device.name }}
            </RouterLink>
            <span class="device-code mono">{{ device.code }}</span>
          </li>
        </ul>
      </section>

      <section class="panel-section">
        <div class="section-head">
          <h3>当前告警</h3>
          <RouterLink
            v-if="alarms.length > 0"
            class="section-link"
            :to="`/alarms?asset_id=${asset.id}`"
          >
            查看全部
          </RouterLink>
        </div>
        <p v-if="alarms.length === 0" class="section-empty">暂无活动告警</p>
        <ul v-else class="alarm-list">
          <li
            v-for="alarm in alarms"
            :key="alarm.id"
            class="alarm-row"
            data-testid="asset-alarm-row"
          >
            <span class="severity" :class="`is-${alarm.severity}`">
              {{ severityLabel(alarm.severity) }}
            </span>
            <span class="alarm-message">{{ alarm.message }}</span>
            <span class="muted alarm-time">{{ formatTime(alarm.last_triggered_at) }}</span>
          </li>
        </ul>
      </section>

      <div v-if="editable" class="detail-actions">
        <AppButton type="button" @click="emit('add-child')" size="sm">
          添加子资产
        </AppButton>
        <AppButton type="button" @click="emit('rename')" size="sm">
          重命名
        </AppButton>
        <AppButton type="button" @click="emit('move')" size="sm">
          移动
        </AppButton>
        <AppButton
          type="button"
          @click="emit('delete')"
          variant="danger" size="sm"
        >
          删除
        </AppButton>
      </div>
    </template>

    <AssetAttributeDialog
      v-model="dialogOpen"
      :asset-id="asset.id"
      :asset-name="asset.name"
      :attributes="attributes"
      @saved="onSaved"
    />
  </div>
</template>

<script setup lang="ts">
import { AppButton } from "../../components/ui";
import { ref, watch } from "vue";
import { RouterLink } from "vue-router";
import AssetAttributeDialog from "./AssetAttributeDialog.vue";
import StatusText from "../../components/common/StatusText.vue";
import { devicesApi, type Device } from "../../api/d2";
import { assetsApi, type Asset, type AssetAttribute } from "../../api/d3";
import { alarmsApi, type Alarm } from "../../api/rules";
import { errorMessage, isAbortError } from "../../api/errors";

const props = defineProps<{
  asset: Asset;
  typeName: string;
  editable: boolean;
}>();

const emit = defineEmits<{
  (event: "changed"): void;
  (event: "add-child"): void;
  (event: "rename"): void;
  (event: "move"): void;
  (event: "delete"): void;
}>();

const attributes = ref<AssetAttribute[]>([]);
const devices = ref<Device[]>([]);
const alarms = ref<Alarm[]>([]);
const loading = ref(false);
const error = ref("");
const dialogOpen = ref(false);
const editingId = ref<number | null>(null);
const editingValue = ref("");
const inlineSaving = ref(false);

let controller: AbortController | null = null;

const SEVERITY_LABELS: Record<string, string> = {
  critical: "严重",
  warning: "警告",
  info: "提示",
};

function severityLabel(severity: string): string {
  return SEVERITY_LABELS[severity] ?? severity;
}

function displayValue(item: AssetAttribute): string {
  if (item.source === "static") {
    if (item.value_text === null || item.value_text === "") return "—";
    return item.unit ? `${item.value_text} ${item.unit}` : item.value_text;
  }
  if (item.latest_value === null) return "—";
  const text =
    typeof item.latest_value === "number"
      ? item.latest_value.toLocaleString("zh-CN", {
          maximumFractionDigits: 3,
        })
      : item.latest_value;
  return item.unit ? `${text} ${item.unit}` : text;
}

function bindingLabel(item: AssetAttribute): string {
  const device = item.device_code ?? (item.device_id ? `#${item.device_id}` : "");
  const point = item.point_code ?? "";
  if (!device && !point) return "未绑定";
  return [device, point].filter(Boolean).join(" · ");
}

function formatTime(raw: string | null): string {
  if (!raw) return "—";
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/.test(raw);
  const date = new Date(hasZone ? raw : `${raw}Z`);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  });
}

async function load(): Promise<void> {
  controller?.abort();
  const request = new AbortController();
  controller = request;
  loading.value = true;
  error.value = "";
  try {
    const [attributeItems, deviceItems, alarmPage] = await Promise.all([
      assetsApi.attributes(props.asset.id, request.signal),
      devicesApi.list({ asset_id: props.asset.id }, request.signal),
      alarmsApi.list(
        { asset_id: props.asset.id, status: "active", limit: 5 },
        request.signal,
      ),
    ]);
    if (request.signal.aborted) return;
    attributes.value = attributeItems;
    devices.value = deviceItems;
    alarms.value = alarmPage.items;
  } catch (reason) {
    if (isAbortError(reason) || request.signal.aborted) return;
    error.value = `加载失败：${errorMessage(reason)}`;
  } finally {
    if (controller === request) loading.value = false;
  }
}

function startInline(item: AssetAttribute): void {
  if (item.source !== "static") return;
  editingId.value = item.definition_id;
  editingValue.value = item.value_text ?? "";
}

function cancelInline(): void {
  editingId.value = null;
  editingValue.value = "";
}

async function saveInline(): Promise<void> {
  if (editingId.value === null || inlineSaving.value) return;
  const definitionId = editingId.value;
  const value = editingValue.value.trim();
  inlineSaving.value = true;
  try {
    const items = attributes.value.map((item) => {
      if (item.source === "telemetry") {
        return {
          definition_id: item.definition_id,
          device_id: item.device_id,
          point_code: item.point_code,
        };
      }
      return {
        definition_id: item.definition_id,
        value_text:
          item.definition_id === definitionId ? value : item.value_text,
      };
    });
    attributes.value = await assetsApi.saveAttributes(props.asset.id, items);
    editingId.value = null;
    emit("changed");
  } catch (reason) {
    error.value = `保存失败：${errorMessage(reason)}`;
  } finally {
    inlineSaving.value = false;
  }
}

function onSaved(): void {
  emit("changed");
  void load();
}

watch(() => props.asset.id, load, { immediate: true });
</script>

<style scoped>
.detail-panel {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 18px;
}

.panel-head {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 10px;
}

.head-main {
  display: flex;
  min-width: 0;
  align-items: baseline;
  gap: 8px;
}

.asset-name {
  margin: 0;
  color: var(--ink);
  font-size: 16px;
  font-weight: 650;
}

.asset-code {
  color: var(--muted);
  font-size: 12px;
}

.head-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-left: auto;
}

.chip {
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--surface-muted);
  color: var(--muted);
  font-size: 12px;
}

.state {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
}

.state.is-error {
  color: var(--red);
}

.panel-section {
  min-width: 0;
}

.section-head {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 8px;
}

.section-head h3 {
  margin: 0;
  color: var(--ink);
  font-size: 12px;
  font-weight: 650;
}

.section-link {
  margin-left: auto;
  color: var(--blue);
  font-size: 12px;
  font-weight: 600;
}

.section-empty {
  margin: 0;
  padding: 10px 0;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.6;
}

.attr-table {
  width: 100%;
}

.attr-name {
  color: var(--ink);
}

.attr-code {
  margin-left: 6px;
  color: var(--faint);
  font-size: 12px;
}

.attr-value {
  color: var(--ink);
  font-variant-numeric: tabular-nums;
  font-weight: 600;
}

.inline-value {
  padding: 0;
  border: 0;
  background: transparent;
  color: inherit;
  font: inherit;
  text-align: left;
  cursor: text;
}

.inline-value:hover {
  box-shadow: 0 1px 0 var(--blue);
}

.inline-input {
  width: 100%;
  min-width: 80px;
}

.inline-input :deep(.el-input__wrapper) {
  height: 26px;
  padding: 0 6px;
  box-shadow: 0 0 0 1px var(--blue) inset;
  font-size: var(--text-xs);
}

.source {
  color: var(--muted);
  font-size: 12px;
}

.device-list,
.alarm-list {
  padding: 0;
  margin: 0;
  list-style: none;
}

.device-row,
.alarm-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 7px 0;
  border-top: 1px solid var(--line-soft);
}

.device-link {
  min-width: 0;
  overflow: hidden;
  color: var(--ink);
  font-size: 12px;
  font-weight: 550;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.device-link:hover {
  color: var(--blue);
}

.device-code {
  color: var(--faint);
  font-size: 12px;
}

.alarm-row {
  gap: 8px;
}

.severity {
  flex: none;
  padding: 1px 7px;
  border-radius: 999px;
  background: var(--surface-muted);
  color: var(--muted);
  font-size: 12px;
}

.severity.is-critical {
  background: color-mix(in srgb, var(--red) 10%, var(--card));
  color: var(--red);
}

.severity.is-warning {
  background: color-mix(in srgb, var(--amber) 12%, var(--card));
  color: var(--amber);
}

.alarm-message {
  min-width: 0;
  flex: 1;
  overflow: hidden;
  color: var(--ink);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.alarm-time {
  flex: none;
  font-size: 12px;
}

.muted {
  color: var(--muted);
}

.detail-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  padding-top: 12px;
  border-top: 1px solid var(--line-soft);
}

.mono {
  font-family: var(--font-mono);
}
</style>
