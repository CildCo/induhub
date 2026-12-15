<template>
  <div class="device-page">
    <PageHeader title="设备" description="管理设备生命周期、连接状态与实时遥测。">
      <template v-if="auth.can('device.device.write')" #actions>
        <RouterLink class="header-link" to="/admin/packages" data-testid="device-packages-link">
          设备包
        </RouterLink>
        <el-button data-testid="device-import-open" @click="importDialogOpen = true">
          批量导入
        </el-button>
        <el-button type="primary" @click="dialogOpen = true">
          注册设备
        </el-button>
        <el-button data-testid="device-onboarding-open" @click="wizardOpen = true">
          接入向导
        </el-button>
      </template>
    </PageHeader>

    <ListSurface>
      <template #toolbar>
        <el-input
          v-model="search"
          class="toolbar-search"
          placeholder="搜索编码或名称"
          aria-label="搜索设备"
          data-testid="device-search"
          clearable
        />
        <el-select
          v-model="filters.productId"
          class="toolbar-select"
          aria-label="产品"
          data-testid="filter-product"
        >
          <el-option label="全部产品" :value="0" />
          <el-option v-for="product in products" :key="product.id" :label="product.name" :value="product.id" />
        </el-select>
        <el-select
          v-model="filters.siteId"
          class="toolbar-select"
          aria-label="站点"
          data-testid="filter-site"
        >
          <el-option label="全部站点" :value="0" />
          <el-option v-for="site in sites" :key="site.id" :label="site.name" :value="site.id" />
        </el-select>
        <el-select
          v-model="filters.lifecycle"
          class="toolbar-select"
          aria-label="生命周期"
          data-testid="filter-lifecycle"
        >
          <el-option v-for="option in LIFECYCLE_OPTIONS" :key="option.value" :label="option.label" :value="option.value" />
        </el-select>
        <el-select
          v-model="filters.connectivity"
          class="toolbar-select"
          aria-label="连接状态"
          data-testid="filter-connectivity"
        >
          <el-option v-for="option in CONNECTIVITY_OPTIONS" :key="option.value" :label="option.label" :value="option.value" />
        </el-select>
        <AppButton type="button" @click="advancedOpen = !advancedOpen" variant="ghost" size="sm">
          高级筛选
        </AppButton>
      </template>

      <div v-if="advancedOpen" class="advanced-filters">
        <label class="advanced-field">
          <span>标签键</span>
          <el-input v-model="filters.tagKey" placeholder="标签键" data-testid="filter-tag-key" />
        </label>
        <label class="advanced-field">
          <span>标签值</span>
          <el-input v-model="filters.tagValue" placeholder="标签值" data-testid="filter-tag-value" />
        </label>
        <div class="advanced-field saved-views-field">
          <span>保存的视图</span>
          <div class="saved-views">
            <el-select id="device-view-select" v-model="selectedViewId" class="view-select" data-testid="device-view-select" @change="applySelectedView">
              <el-option label="选择视图" value="" />
              <el-option v-for="view in savedViews" :key="view.id" :label="view.name" :value="view.id" />
            </el-select>
            <el-input v-model="viewName" class="view-name" maxlength="40" placeholder="视图名称" aria-label="视图名称" data-testid="device-view-name" @keyup.enter.prevent="saveView" />
            <AppButton type="button" data-testid="device-view-save" size="sm" variant="ghost" @click="saveView">保存视图</AppButton>
            <AppButton type="button" data-testid="device-view-delete" size="sm" variant="ghost" :disabled="!selectedViewId" @click="deleteSelectedView">删除视图</AppButton>
            <span v-if="viewMessage" class="view-message" role="status">{{ viewMessage }}</span>
          </div>
        </div>
        <div class="advanced-actions">
          <el-button data-testid="tag-query" @click="applyTagFilter">查询</el-button>
          <el-button :disabled="activeFilterCount === 0" @click="clearFilters">清除筛选</el-button>
          <span v-if="activeFilterCount > 0" class="filter-count">已选 {{ activeFilterCount }} 项筛选</span>
        </div>
      </div>

      <p v-if="deleteError" class="table-error" role="alert">{{ deleteError }}</p>

      <div v-if="selectedIds.size > 0" class="bulk-bar" data-testid="device-bulk-bar">
        <span class="bulk-count">已选 {{ selectedIds.size }} 台</span>
        <AppButton
          v-if="selectedCanActivate"
          size="sm"
          :loading="bulkBusy"
          @click="bulkLifecycle('activate')"
        >
          批量启用
        </AppButton>
        <AppButton
          v-if="selectedCanDisable"
          size="sm"
          :loading="bulkBusy"
          @click="bulkLifecycle('disable')"
        >
          批量停用
        </AppButton>
        <AppButton size="sm" @click="exportSelected">导出所选</AppButton>
        <AppButton
          v-if="failedIds.size > 0"
          size="sm"
          :loading="bulkBusy"
          data-testid="device-bulk-retry"
          @click="retryFailed"
        >
          重试失败项（{{ failedIds.size }}）
        </AppButton>
        <AppButton size="sm" variant="ghost" @click="clearSelection">清除选择</AppButton>
        <span
          v-if="bulkMessage"
          class="bulk-message"
          role="status"
          data-testid="device-bulk-message"
        >{{ bulkMessage }}</span>
      </div>

      <div class="table-scroll">
        <table class="data-table device-table">
          <caption class="sr-only">设备列表</caption>
          <thead>
            <tr>
              <th scope="col" class="select-col">
                <el-checkbox
                  :model-value="allSelected"
                  :indeterminate="someSelected && !allSelected"
                  aria-label="全选设备"
                  @change="toggleAll"
                />
              </th>
              <th scope="col">设备</th>
              <th scope="col">产品</th>
              <th scope="col">站点</th>
              <th scope="col">生命周期</th>
              <th scope="col">连接状态</th>
              <th scope="col">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="visibleDevices.length === 0">
              <td colspan="7" class="table-empty">
                <template v-if="hasActiveFilters || search">
                  没有符合条件的设备
                </template>
                <template v-else>
                  暂无设备
                  <AppButton
                    v-if="auth.can('device.device.write')"
                    type="button"
                    size="sm"
                    @click="dialogOpen = true"
                  >
                    注册设备
                  </AppButton>
                </template>
              </td>
            </tr>
            <tr v-for="device in visibleDevices" :key="device.id" data-testid="device-row" @click="onRowClick($event, device)">
              <td class="select-col" @click.stop>
                <el-checkbox
                  :model-value="selectedIds.has(device.id)"
                  :aria-label="`选择 ${device.name}`"
                  @change="toggleRow(device.id)"
                />
              </td>
              <td>
                <RouterLink class="device-name" :to="`/devices/${device.id}`">{{ device.name }}</RouterLink>
                <span class="device-code mono">{{ device.code }}</span>
              </td>
              <td class="muted">{{ productName(device) }}</td>
              <td class="muted">{{ siteName(device) }}</td>
              <td><StatusPill :label="lifecycleLabel(device.lifecycle_status)" :tone="lifecycleTone(device.lifecycle_status)" /></td>
              <td><StatusText :label="connectivityLabel(device.connectivity_status)" :tone="connectivityTone(device.connectivity_status) as any" /></td>
              <td class="actions-cell">
                <AppButton type="button" @click.stop="openPreview(device)" size="sm">预览</AppButton>
                <template v-if="auth.can('device.device.write')">
                  <AppButton v-if="device.lifecycle_status === 'pre_registered'" type="button" @click.stop="confirmDelete(device)" variant="danger" size="sm">删除</AppButton>
                  <AppButton v-else type="button" disabled title="仅待激活设备可删除" aria-label="仅待激活设备可删除" size="sm">删除</AppButton>
                </template>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <template #footer>
        <span class="footer-count">共 {{ total }} 台</span>
        <span v-if="hasActiveFilters || search" class="footer-note">已应用筛选</span>
        <PaginationBar
          v-if="total > pageSize"
          class="pager"
          hide-summary
          :page="page"
          :page-size="pageSize"
          :total="total"
          @update:page="setPage"
          @update:page-size="setPageSize"
        />
      </template>
    </ListSurface>

    <CsvImportDialog
      v-model="importDialogOpen"
      title="批量导入设备"
      test-id="device-import"
      :fields="DEVICE_IMPORT_FIELDS"
      :import-batch="importDevices"
      skip-existing
      import-label="导入设备"
      @imported="onDevicesImported"
    />

    <DeviceFormDialog
      v-model="dialogOpen"
      :products="products"
      :sites="sites"
      :create="create"
    />

    <DeviceOnboardingWizard
      v-model="wizardOpen"
      :products="products"
      :sites="sites"
      :create="create"
      @completed="onOnboardingCompleted"
    />

    <DeviceConnectivityDrawer
      v-model="connectivityOpen"
      :device-id="connectivityDeviceId"
    />

    <DevicePreviewDrawer
      :device="selectedDevice"
      :product="selectedProduct"
      :site="selectedSite"
      @close="selectedDevice = null"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { ElMessage } from "element-plus";
import { useRoute, useRouter } from "vue-router";
import StatusPill from "../../components/bento/StatusPill.vue";
import PageHeader from "../../components/common/PageHeader.vue";
import ListSurface from "../../components/common/ListSurface.vue";
import PaginationBar from "../../components/common/PaginationBar.vue";
import StatusText from "../../components/common/StatusText.vue";
import { AppButton } from "../../components/ui";
import CsvImportDialog from "../../components/common/CsvImportDialog.vue";
import type {
  CsvImportField,
  CsvImportPayload,
} from "../../components/common/csvImport";
import { confirmDestructive } from "../../components/common/confirmAction";
import { useAuthStore } from "../../stores/auth";
import { useSavedViews } from "../../composables/useSavedViews";
import {
  devicesApi,
  type Device,
  type ImportBatch,
} from "../../api/d2";
import DeviceFormDialog from "./DeviceFormDialog.vue";
import DeviceOnboardingWizard from "./DeviceOnboardingWizard.vue";
import DeviceConnectivityDrawer from "./DeviceConnectivityDrawer.vue";
import DevicePreviewDrawer from "./DevicePreviewDrawer.vue";
import {
  CONNECTIVITY_OPTIONS,
  LIFECYCLE_OPTIONS,
  connectivityLabel,
  connectivityTone,
  lifecycleLabel,
  lifecycleTone,
  useDevices,
} from "./useDevices";

const {
  devices,
  products,
  sites,
  loading,
  error,
  filters,
  filtered,
  activeFilterCount,
  hasActiveFilters,
  total,
  page,
  pageSize,
  search,
  setPage,
  setPageSize,
  reload,
  applyTagFilter,
  clearFilters,
  create,
  remove,
  errorMessage,
} = useDevices();

const auth = useAuthStore();
const route = useRoute();
const router = useRouter();
const advancedOpen = ref(false);
const visibleDevices = filtered;
const dialogOpen = ref(false);
const wizardOpen = ref(false);
const connectivityOpen = ref(false);
const connectivityDeviceId = ref<number | null>(null);
const importDialogOpen = ref(false);
const selectedDevice = ref<Device | null>(null);
const selectedIds = ref<Set<number>>(new Set());
const bulkBusy = ref(false);
const bulkMessage = ref("");
const failedIds = ref<Set<number>>(new Set());
const lastBulkAction = ref<"activate" | "disable" | null>(null);

// Selections outlive filters, so the list keeps every loaded device around
// for bulk actions and export.
const deviceCache = new Map<number, Device>();
watch(
  devices,
  (list) => {
    for (const device of list) deviceCache.set(device.id, device);
  },
  { immediate: true },
);
const deleteError = ref("");

function queryNumber(value: unknown): number {
  const parsed = typeof value === "string" ? Number(value) : Number.NaN;
  return Number.isFinite(parsed) ? parsed : 0;
}

function queryString(value: unknown): string {
  return typeof value === "string" ? value : "";
}

// Restore the client-side filters from the URL before the first render, then
// keep the URL in step with them (same replace pattern as the asset list).
filters.productId = queryNumber(route.query.product_id);
filters.siteId = queryNumber(route.query.site_id);
filters.lifecycle = queryString(route.query.lifecycle);
filters.connectivity = queryString(route.query.connectivity);
filters.tagKey = queryString(route.query.tag_key);
filters.tagValue = queryString(route.query.tag_value);

function filterQuery(): Record<string, string> {
  const query: Record<string, string> = {};
  if (filters.productId !== 0) query.product_id = String(filters.productId);
  if (filters.siteId !== 0) query.site_id = String(filters.siteId);
  if (filters.lifecycle) query.lifecycle = filters.lifecycle;
  if (filters.connectivity) query.connectivity = filters.connectivity;
  if (filters.tagKey) query.tag_key = filters.tagKey;
  if (filters.tagValue) query.tag_value = filters.tagValue;
  return query;
}

watch(
  () => ({ ...filters }),
  () => {
    void router.replace({ path: "/devices", query: filterQuery() });
  },
);

interface DeviceSavedFilters {
  productId: number;
  siteId: number;
  lifecycle: string;
  connectivity: string;
  tagKey: string;
  tagValue: string;
}

const {
  views: savedViews,
  add: addSavedView,
  remove: removeSavedView,
  apply: applySavedView,
} = useSavedViews<DeviceSavedFilters>("devices");

const selectedViewId = ref("");
const viewName = ref("");
const viewMessage = ref("");

function saveView(): void {
  viewMessage.value = "";
  const result = addSavedView(viewName.value, {
    productId: filters.productId,
    siteId: filters.siteId,
    lifecycle: filters.lifecycle,
    connectivity: filters.connectivity,
    tagKey: filters.tagKey,
    tagValue: filters.tagValue,
  });
  if (!result.ok) {
    viewMessage.value =
      result.reason === "limit" ? "最多保存 10 个视图" : "请输入视图名称";
    return;
  }
  selectedViewId.value = result.view.id;
  viewName.value = "";
  viewMessage.value = `已保存视图「${result.view.name}」`;
}

function applySelectedView(): void {
  const saved = applySavedView(selectedViewId.value);
  if (!saved) return;
  filters.productId =
    typeof saved.productId === "number" ? saved.productId : 0;
  filters.siteId = typeof saved.siteId === "number" ? saved.siteId : 0;
  filters.lifecycle =
    typeof saved.lifecycle === "string" ? saved.lifecycle : "";
  filters.connectivity =
    typeof saved.connectivity === "string" ? saved.connectivity : "";
  filters.tagKey = typeof saved.tagKey === "string" ? saved.tagKey : "";
  filters.tagValue = typeof saved.tagValue === "string" ? saved.tagValue : "";
  // Tag filters live server-side, so a view recall reloads like 查询 does.
  applyTagFilter();
  const view = savedViews.value.find((item) => item.id === selectedViewId.value);
  viewMessage.value = view ? `已应用视图「${view.name}」` : "";
}

function deleteSelectedView(): void {
  const view = savedViews.value.find((item) => item.id === selectedViewId.value);
  if (!view) return;
  removeSavedView(view.id);
  selectedViewId.value = "";
  viewMessage.value = `已删除视图「${view.name}」`;
}

const allSelected = computed(
  () =>
    visibleDevices.value.length > 0 &&
    visibleDevices.value.every((device) => selectedIds.value.has(device.id)),
);
const someSelected = computed(() => selectedIds.value.size > 0);

const selectedDevices = computed(() =>
  [...selectedIds.value]
    .map((id) => deviceCache.get(id))
    .filter((device): device is Device => Boolean(device)),
);
const selectedCanActivate = computed(
  () =>
    auth.can("device.device.write") &&
    selectedDevices.value.some(
      (device) => device.lifecycle_status === "pre_registered",
    ),
);
const selectedCanDisable = computed(
  () =>
    auth.can("device.device.write") &&
    selectedDevices.value.some((device) => device.lifecycle_status === "active"),
);

function toggleAll(value: boolean | string | number): void {
  selectedIds.value = value
    ? new Set(visibleDevices.value.map((device) => device.id))
    : new Set();
}

function toggleRow(id: number): void {
  const next = new Set(selectedIds.value);
  if (next.has(id)) next.delete(id);
  else next.add(id);
  selectedIds.value = next;
}

async function bulkLifecycle(
  action: "activate" | "disable",
  retryOnly = false,
): Promise<void> {
  const pool = retryOnly
    ? selectedDevices.value.filter((device) => failedIds.value.has(device.id))
    : selectedDevices.value;
  const eligible = pool.filter((device) =>
    action === "activate"
      ? device.lifecycle_status === "pre_registered"
      : device.lifecycle_status === "active",
  );
  if (eligible.length === 0) {
    bulkMessage.value = "所选设备没有可执行该操作的状态";
    return;
  }
  const verb = action === "activate" ? "启用" : "停用";
  if (!retryOnly) {
    const confirmed = await confirmDestructive(
      `将${verb} ${eligible.length} 台设备，确定继续吗？`,
      `批量${verb}`,
      { confirmButtonText: verb, cancelButtonText: "取消" },
    );
    if (!confirmed) return;
  }
  bulkBusy.value = true;
  bulkMessage.value = "";
  const failed = new Set<number>();
  let done = 0;
  for (const device of eligible) {
    try {
      await devicesApi.lifecycle(device.id, action);
      done += 1;
    } catch {
      failed.add(device.id);
    }
  }
  bulkBusy.value = false;
  failedIds.value = failed;
  lastBulkAction.value = action;
  if (failed.size === 0) {
    ElMessage.success(`已${verb} ${done} 台`);
    clearSelection();
  } else {
    selectedIds.value = new Set(failed);
    bulkMessage.value = `已${verb} ${done} 台成功，${failed.size} 台失败，可重试失败项`;
    ElMessage.warning(`已${verb} ${done} 台，${failed.size} 台失败`);
  }
  void reload();
}

function clearSelection(): void {
  selectedIds.value = new Set();
  failedIds.value = new Set();
  lastBulkAction.value = null;
  bulkMessage.value = "";
}

function retryFailed(): void {
  if (lastBulkAction.value && failedIds.value.size > 0) {
    void bulkLifecycle(lastBulkAction.value, true);
  }
}

function exportSelected(): void {
  const rows = selectedDevices.value;
  if (rows.length === 0) return;
  const header = ["code", "name", "product", "site", "lifecycle", "connectivity"];
  const csv = [
    header.join(","),
    ...rows.map((device) =>
      [
        device.code,
        device.name,
        productName(device),
        siteName(device),
        device.lifecycle_status,
        device.connectivity_status,
      ]
        .map((value) => `"${String(value).replaceAll('"', '""')}"`)
        .join(","),
    ),
  ].join("\n");
  const blob = new Blob([`﻿${csv}`], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const anchorEl = document.createElement("a");
  anchorEl.href = url;
  anchorEl.download = "devices.csv";
  anchorEl.click();
  URL.revokeObjectURL(url);
}

onMounted(() => {
  if (route.query.create === "1") dialogOpen.value = true;
  // Tag filters are server-side, so a URL that carries them must be applied
  // once the list composable has loaded its first page.
  if (filters.tagKey || filters.tagValue) applyTagFilter();
});

const DEVICE_IMPORT_FIELDS: CsvImportField[] = [
  {
    key: "code",
    label: "编码",
    required: true,
    aliases: ["code", "设备编码", "编号"],
  },
  {
    key: "name",
    label: "名称",
    required: true,
    aliases: ["name", "设备名称"],
  },
  {
    key: "product_code",
    label: "产品编码",
    required: true,
    aliases: ["product", "product_code", "产品", "产品编码", "产品编号"],
  },
  {
    key: "site_code",
    label: "站点编码",
    aliases: ["site", "site_code", "站点", "站点编码", "站点编号"],
  },
];

async function importDevices(payload: CsvImportPayload): Promise<ImportBatch> {
  const mapping = payload.mapping;
  return devicesApi.importDevices({
    csv: payload.csv,
    mapping: {
      code: mapping.code ?? "",
      name: mapping.name ?? "",
      product_code: mapping.product_code ?? "",
      site_code: mapping.site_code ?? null,
    },
    skip_existing: payload.skip_existing,
  });
}

function onDevicesImported(batch: ImportBatch): void {
  if (batch.created > 0) void reload();
}

const productNames = computed(
  () => new Map(products.value.map((product) => [product.id, product.name])),
);
const siteNames = computed(
  () => new Map(sites.value.map((site) => [site.id, site.name])),
);

const selectedProduct = computed(() => {
  const device = selectedDevice.value;
  if (!device) return null;
  return products.value.find((product) => product.id === device.product_id) ?? null;
});

const selectedSite = computed(() => {
  const device = selectedDevice.value;
  if (!device || device.site_id === null) return null;
  return sites.value.find((site) => site.id === device.site_id) ?? null;
});

function productName(device: Device): string {
  return productNames.value.get(device.product_id) ?? "—";
}

function siteName(device: Device): string {
  if (device.site_id === null) return "—";
  return siteNames.value.get(device.site_id) ?? "—";
}

function openPreview(device: Device): void {
  selectedDevice.value = device;
}

/** The wizard's ack both completes onboarding and opens the connectivity view. */
function onOnboardingCompleted(device: Device): void {
  wizardOpen.value = false;
  connectivityDeviceId.value = device.id;
  connectivityOpen.value = true;
}

/** The whole row is a mouse shortcut; links and action buttons keep their job. */
function onRowClick(event: MouseEvent, device: Device): void {
  const target = event.target as HTMLElement | null;
  if (target?.closest("a, button")) return;
  openPreview(device);
}

async function confirmDelete(device: Device): Promise<void> {
  if (device.lifecycle_status !== "pre_registered") return;
  deleteError.value = "";
  const confirmed = await confirmDestructive(
    `确定删除待激活设备「${device.name}」？仅待激活设备可删除，删除后不可恢复。`,
    "删除设备",
    {
      confirmButtonText: "删除",
      cancelButtonText: "取消",
    },
  );
  if (!confirmed) return;

  try {
    await remove(device.id);
    if (selectedDevice.value?.id === device.id) selectedDevice.value = null;
  } catch (reason) {
    deleteError.value = `删除失败：${errorMessage(reason)}`;
  }
}
</script>

<style scoped>
.header-link {
  align-self: center;
  border: 1px solid var(--line);
  border-radius: 10px;
  color: var(--ink);
  font-size: 13px;
  padding: 9px 14px;
  text-decoration: none;
}

.header-link:hover {
  border-color: var(--blue);
}

.device-page {
  display: flex;
  flex-direction: column;
  gap: var(--page-gap);
}

.toolbar-search {
  width: 240px;
}

.toolbar-select {
  width: 140px;
}

.toolbar-count {
  margin-left: auto;
  color: var(--muted);
  font-size: var(--text-xs);
  white-space: nowrap;
}

.advanced-filters {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 10px;
  padding: 12px 14px;
  border-bottom: 1px solid var(--line-soft);
  background: var(--surface-muted);
}

.advanced-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  color: var(--muted);
  font-size: var(--text-xs);
}

.advanced-field .el-input {
  width: 150px;
}

.advanced-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.footer-count,
.footer-note {
  color: var(--muted);
  font-size: var(--text-xs);
}

.footer-note {
  margin-left: auto;
}
.pager {
  margin-left: 12px;
}

.filter-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 10px;
  padding: var(--density-panel-y) var(--density-panel-x);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--card);
  box-shadow: var(--shadow-1);
}

.filter-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.filter-label {
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
}

.filter-select {
  width: 150px;
}

.tag-input {
  width: 130px;
}

.saved-views-field {
  min-width: 0;
}

.saved-views {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.view-select {
  max-width: 140px;
}

.view-name {
  width: 110px;
}

.view-message {
  color: var(--muted);
  font-size: 12px;
  white-space: nowrap;
}

.filter-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-left: auto;
}

.filter-count {
  color: var(--muted);
  font-size: 12px;
  white-space: nowrap;
}

.count-chip {
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--surface-muted);
  color: var(--chip-ink);
  font-family: var(--font-mono);
  font-size: 12px;
  white-space: nowrap;
}

.table-error {
  margin: 0;
  padding: 9px 17px;
  border-bottom: 1px solid color-mix(in srgb, var(--red) 20%, var(--line));
  background: color-mix(in srgb, var(--red) 6%, var(--card));
  color: var(--red);
  font-size: 12px;
  line-height: 1.5;
}

.table-scroll {
  overflow-x: auto;
}

.device-table {
  width: 100%;
  min-width: 760px;
  border-collapse: collapse;
}

.device-table th {
  height: auto;
  padding: var(--density-table-y) var(--density-data-x);
  border-bottom: 1px solid var(--line);
  background: var(--surface-head);
  color: var(--muted);
  font-size: var(--text-xs);
  font-weight: 600;
  text-align: left;
  white-space: nowrap;
}

.device-table td {
  height: auto;
  padding: var(--density-data-y) var(--density-data-x);
  border-bottom: 1px solid var(--line-soft);
  font-size: var(--text-sm);
  white-space: nowrap;
}

.device-table tbody tr:last-child td {
  border-bottom: 0;
}

.device-table tbody tr[data-testid="device-row"] {
  cursor: pointer;
}

.device-table tbody tr[data-testid="device-row"]:hover {
  background: var(--surface-hover);
}

.device-code {
  display: block;
  margin-top: 2px;
  color: var(--faint);
  font-size: 12px;
}

.device-name {
  color: var(--ink);
  font-weight: 600;
}

.device-name:hover {
  color: var(--blue);
  text-decoration: underline;
}

.actions-cell {
  text-align: right;
}

.bulk-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  padding: 8px 16px;
  border-bottom: 1px solid var(--line-soft);
  background: var(--blue-soft);
}

.bulk-message {
  margin-left: auto;
  color: var(--muted);
  font-size: var(--text-xs);
}

.bulk-count {
  color: var(--ink);
  font-size: var(--text-xs);
  font-weight: 600;
}

.select-col {
  width: 40px;
  padding-right: 0 !important;
}

.table-empty {
  height: 96px;
  color: var(--muted);
  text-align: center;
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

@media (max-width: 900px) {
  .filter-actions {
    margin-left: 0;
  }
}

.app-button + .app-button { margin-left: 6px; }
</style>
