<template>
  <div class="audit-page">
    <PageHeader
      title="审计"
      description="查看本租户的操作审计事件；平台管理员可以按租户筛选并查看全部租户的事件。"
    />

    <nav class="detail-tabs" role="tablist" aria-label="审计范围">
      <button
        v-for="(tab, index) in TABS"
        :key="tab.key"
        type="button"
        role="tab"
        class="tab-button"
        :class="{ 'is-active': activeTab === tab.key }"
        :id="`audit-tab-${tab.key}`"
        :aria-controls="activeTab === tab.key ? `audit-panel-${tab.key}` : undefined"
        :aria-selected="activeTab === tab.key"
        :tabindex="activeTab === tab.key ? 0 : -1"
        @click="selectTab(tab.key)"
        @keydown="onTabKeydown($event, index)"
      >
        {{ tab.label }}
      </button>
    </nav>

    <section
      v-if="activeTab === 'tenant'"
      id="audit-panel-tenant"
      class="tab-panel"
      role="tabpanel"
      aria-labelledby="audit-tab-tenant"
      tabindex="0"
    >
      <ListSurface>
        <template #toolbar>
          <AppButton type="button" size="sm" @click="verifyChain">校验哈希链</AppButton>
          <AppButton type="button" size="sm" data-testid="audit-export" @click="exportTenant">
            导出 CSV
          </AppButton>
        </template>

        <div v-if="tenantLoading" class="table-state" role="status">正在加载租户审计事件…</div>
        <p v-else-if="tenantError" class="table-error" role="alert">
          <span>{{ tenantError }}</span>
          <AppButton type="button" @click="loadTenant" size="sm">重试</AppButton>
        </p>
        <EmptyState
          v-else-if="tenantRows.length === 0"
          title="暂无审计事件"
          description="当前租户还没有记录到操作审计事件。"
        />

        <div v-else class="table-scroll">
          <table class="data-table">
            <caption class="sr-only">租户审计事件</caption>
            <thead>
              <tr>
                <th scope="col">时间</th>
                <th scope="col">用户</th>
                <th scope="col">操作</th>
                <th scope="col">对象</th>
                <th scope="col">Trace ID</th>
                <th scope="col">结果</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="event in tenantRows" :key="event.id" data-testid="tenant-audit-row">
                <td class="mono event-time">{{ formatTime(event.time) }}</td>
                <td class="mono event-user">{{ userLabel(event.user_id) }}</td>
                <td class="mono event-action">{{ event.action }}</td>
                <td class="event-object">{{ objectLabel(event) }}</td>
                <td>
                  <button
                    v-if="event.trace_id"
                    type="button"
                    class="event-trace trace-copy"
                    :title="
                      copiedTrace === event.trace_id
                        ? '已复制'
                        : `${event.trace_id}（点击复制）`
                    "
                    @click="copyTrace(event.trace_id)"
                  >
                    {{ event.trace_id }}
                  </button>
                  <span v-else class="event-trace">—</span>
                </td>
                <td>
                  <StatusPill :label="resultLabel(event.result)" :tone="resultTone(event.result)" />
                </td>
              </tr>
            </tbody>
          </table>
        </div>

        <PaginationBar
          v-if="!tenantLoading && !tenantError"
          :page="tenantPage"
          :page-size="tenantPageSize"
          :total="tenantTotal"
          unit="条记录"
          @update:page="changeTenantPage"
          @update:page-size="changeTenantPageSize"
        />
      </ListSurface>
    </section>

    <section
      v-else
      id="audit-panel-platform"
      class="tab-panel"
      role="tabpanel"
      aria-labelledby="audit-tab-platform"
      tabindex="0"
    >
      <ListSurface>
        <template #toolbar>
          <template v-if="!platformForbidden">
            <label class="filter-label" for="audit-tenant-filter">租户 ID</label>
            <el-input
              id="audit-tenant-filter"
              v-model="tenantFilterInput"
              class="toolbar-search filter-input"
              inputmode="numeric"
              autocomplete="off"
              placeholder="全部租户"
              data-testid="audit-tenant-filter"
              @keydown.enter.prevent="applyTenantFilter"
            />
            <AppButton type="button" @click="applyTenantFilter" size="sm">应用</AppButton>
            <AppButton type="button" @click="clearTenantFilter" size="sm">清除</AppButton>
            <span class="filter-hint" aria-live="polite">
              {{
                tenantFilter === null
                  ? "未筛选：显示全部租户"
                  : `已筛选租户 #${tenantFilter}`
              }}
            </span>
          </template>
          <span v-else class="toolbar-count">共 0 条</span>
        </template>

        <p v-if="tenantFilterError" class="table-error" role="alert">{{ tenantFilterError }}</p>

        <div
          v-if="platformForbidden"
          class="permission-notice"
          role="alert"
          data-testid="platform-audit-forbidden"
        >
          <strong>需要平台管理员权限</strong>
          <p>服务端返回：{{ platformForbidden }}。当前账号无法查看平台审计事件。</p>
        </div>

        <template v-else>
          <div v-if="platformLoading" class="table-state" role="status">正在加载平台审计事件…</div>
          <p v-else-if="platformError" class="table-error" role="alert">
            <span>{{ platformError }}</span>
            <AppButton type="button" @click="loadPlatform" size="sm">重试</AppButton>
          </p>
          <EmptyState
            v-else-if="platformRows.length === 0"
            :title="tenantFilter === null ? '暂无审计事件' : '该筛选条件下暂无审计事件'"
            description="调整筛选条件后再试。"
          />

          <div v-else class="table-scroll">
            <table class="data-table">
              <caption class="sr-only">平台审计事件</caption>
              <thead>
                <tr>
                  <th scope="col">时间</th>
                  <th scope="col">租户</th>
                  <th scope="col">用户</th>
                  <th scope="col">操作</th>
                  <th scope="col">对象</th>
                  <th scope="col">Trace ID</th>
                  <th scope="col">结果</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="event in platformRows" :key="event.id" data-testid="platform-audit-row">
                  <td class="mono event-time">{{ formatTime(event.time) }}</td>
                  <td class="mono event-tenant" data-testid="platform-audit-tenant">
                    {{ tenantLabel(event) }}
                  </td>
                  <td class="mono event-user">{{ userLabel(event.user_id) }}</td>
                  <td class="mono event-action">{{ event.action }}</td>
                  <td class="event-object">{{ objectLabel(event) }}</td>
                  <td>
                    <button
                      v-if="event.trace_id"
                      type="button"
                      class="event-trace trace-copy"
                      :title="
                        copiedTrace === event.trace_id
                          ? '已复制'
                          : `${event.trace_id}（点击复制）`
                      "
                      @click="copyTrace(event.trace_id)"
                    >
                      {{ event.trace_id }}
                    </button>
                    <span v-else class="event-trace">—</span>
                  </td>
                  <td>
                    <StatusPill :label="resultLabel(event.result)" :tone="resultTone(event.result)" />
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          <PaginationBar
            v-if="!platformLoading && !platformError"
            :page="platformPage"
            :page-size="platformPageSize"
            :total="platformTotal"
            unit="条记录"
            @update:page="changePlatformPage"
            @update:page-size="changePlatformPageSize"
          />
        </template>
      </ListSurface>
    </section>
  </div>
</template>

<script setup lang="ts">
import { AppButton } from "../../components/ui";
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import PageHeader from "../../components/common/PageHeader.vue";
import ListSurface from "../../components/common/ListSurface.vue";
import EmptyState from "../../components/common/EmptyState.vue";
import StatusPill from "../../components/bento/StatusPill.vue";
import PaginationBar from "../../components/common/PaginationBar.vue";
import { ElMessage } from "element-plus";
import { auditApi, type AuditEvent } from "../../api/d3";
import { api } from "../../api/client";
import {
  apiErrorStatus,
  errorMessage,
  isAbortError,
} from "../../api/errors";

const TABS = [
  { key: "tenant", label: "租户审计" },
  { key: "platform", label: "平台审计" },
] as const;

type TabKey = (typeof TABS)[number]["key"];

const route = useRoute();
const router = useRouter();

function tabFromQuery(value: unknown): TabKey {
  const raw = Array.isArray(value) ? value[0] : value;
  return raw === "platform" ? "platform" : "tenant";
}

const activeTab = computed<TabKey>(() => tabFromQuery(route.query.tab));

const tenantRows = ref<AuditEvent[]>([]);
const tenantTotal = ref(0);
const tenantPage = ref(1);
const tenantPageSize = ref(20);
const tenantLoading = ref(true);
const tenantError = ref("");

const platformRows = ref<AuditEvent[]>([]);
const platformTotal = ref(0);
const platformPage = ref(1);
const platformPageSize = ref(20);
const platformLoading = ref(false);
const platformError = ref("");
const platformForbidden = ref("");

const tenantFilterInput = ref("");
const tenantFilter = ref<number | null>(null);
const tenantFilterError = ref("");

let tenantController: AbortController | null = null;
let platformController: AbortController | null = null;

/** Parse a backend timestamp, treating a zone-less value as UTC. */
function parseBackendTime(raw: string): Date {
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/.test(raw);
  return new Date(hasZone ? raw : `${raw}Z`);
}

function formatTime(raw: string): string {
  const date = parseBackendTime(raw);
  if (Number.isNaN(date.getTime())) return raw;
  return date.toLocaleString("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  });
}

function userLabel(userId: number | null): string {
  return userId === null ? "—" : `#${userId}`;
}

/** Platform events show the owning tenant id so the filter value is discoverable. */
function tenantLabel(event: AuditEvent): string {
  return event.tenant_id === null ? "—" : `#${event.tenant_id}`;
}

function objectLabel(event: AuditEvent): string {
  if (!event.object_type) return "—";
  return event.object_id
    ? `${event.object_type} #${event.object_id}`
    : event.object_type;
}

function resultLabel(result: string): string {
  if (result === "success") return "成功";
  if (result === "failure") return "失败";
  return result;
}

function resultTone(result: string): "online" | "error" | "neutral" {
  if (result === "success") return "online";
  if (result === "failure") return "error";
  return "neutral";
}

const copiedTrace = ref<string | null>(null);
let copyTimer: number | undefined;

/** Copying is a convenience; the full value is always in the title tooltip. */
async function copyTrace(traceId: string | null): Promise<void> {
  if (!traceId || !navigator.clipboard) return;
  try {
    await navigator.clipboard.writeText(traceId);
    copiedTrace.value = traceId;
    window.clearTimeout(copyTimer);
    copyTimer = window.setTimeout(() => {
      copiedTrace.value = null;
    }, 1500);
  } catch {
    // Clipboard access can be blocked (insecure context); keep the tooltip.
  }
}

async function verifyChain(): Promise<void> {
  try {
    const result = await auditApi.verify(activeTab.value === "platform");
    ElMessage.success(
      result.ok
        ? `哈希链校验通过（${result.checked} 条）`
        : `哈希链在事件 ${result.broken_at} 断开`,
    );
  } catch (err) {
    ElMessage.error(errorMessage(err));
  }
}

async function exportTenant(): Promise<void> {
  tenantError.value = "";
  try {
    const { data } = await api.get("/audit-events/export", {
      responseType: "blob",
    });
    const url = URL.createObjectURL(data as Blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "audit-events.csv";
    anchor.click();
    URL.revokeObjectURL(url);
  } catch (reason) {
    tenantError.value = errorMessage(reason);
  }
}

async function loadTenant(): Promise<void> {
  tenantController?.abort();
  const controller = new AbortController();
  tenantController = controller;
  tenantLoading.value = true;
  tenantError.value = "";
  try {
    const data = await auditApi.tenant(
      tenantPage.value,
      tenantPageSize.value,
      controller.signal,
    );
    if (controller.signal.aborted || tenantController !== controller) return;
    tenantRows.value = data.items;
    tenantTotal.value = data.total;
    tenantPage.value = data.page;
  } catch (reason) {
    if (isAbortError(reason) || controller.signal.aborted) return;
    tenantRows.value = [];
    tenantTotal.value = 0;
    tenantError.value =
      apiErrorStatus(reason) === 403
        ? "无权查看审计日志（403）"
        : `审计事件加载失败：${errorMessage(reason)}`;
  } finally {
    if (tenantController === controller) {
      tenantLoading.value = false;
    }
  }
}

async function loadPlatform(): Promise<void> {
  platformController?.abort();
  const controller = new AbortController();
  platformController = controller;
  platformLoading.value = true;
  platformError.value = "";
  platformForbidden.value = "";
  try {
    const data = await auditApi.platform(
      platformPage.value,
      platformPageSize.value,
      tenantFilter.value,
      controller.signal,
    );
    if (controller.signal.aborted || platformController !== controller) return;
    platformRows.value = data.items;
    platformTotal.value = data.total;
    platformPage.value = data.page;
  } catch (reason) {
    if (isAbortError(reason) || controller.signal.aborted) return;
    platformRows.value = [];
    platformTotal.value = 0;
    if (apiErrorStatus(reason) === 403) {
      // A permission failure is never an empty list: surface the server's
      // message in a dedicated notice instead of the empty-state copy.
      platformForbidden.value = errorMessage(reason);
    } else {
      platformError.value = `审计事件加载失败：${errorMessage(reason)}`;
    }
  } finally {
    if (platformController === controller) {
      platformLoading.value = false;
    }
  }
}

function selectTab(tab: TabKey): void {
  if (tab === activeTab.value) return;
  void router.replace({ query: { ...route.query, tab } });
}

/** WAI-ARIA tabs: Left/Right wrap, Home/End jump to the ends. */
function onTabKeydown(event: KeyboardEvent, index: number): void {
  let nextIndex = -1;
  if (event.key === "ArrowRight") {
    nextIndex = (index + 1) % TABS.length;
  } else if (event.key === "ArrowLeft") {
    nextIndex = (index - 1 + TABS.length) % TABS.length;
  } else if (event.key === "Home") {
    nextIndex = 0;
  } else if (event.key === "End") {
    nextIndex = TABS.length - 1;
  } else {
    return;
  }
  event.preventDefault();
  const tab = TABS[nextIndex];
  selectTab(tab.key);
  void nextTick(() => {
    document.getElementById(`audit-tab-${tab.key}`)?.focus();
  });
}

function changeTenantPage(value: number): void {
  if (value === tenantPage.value) return;
  tenantPage.value = value;
  void loadTenant();
}

function changeTenantPageSize(value: number): void {
  if (value === tenantPageSize.value) return;
  tenantPageSize.value = value;
  tenantPage.value = 1;
  void loadTenant();
}

function changePlatformPage(value: number): void {
  if (value === platformPage.value) return;
  platformPage.value = value;
  void loadPlatform();
}

function changePlatformPageSize(value: number): void {
  if (value === platformPageSize.value) return;
  platformPageSize.value = value;
  platformPage.value = 1;
  void loadPlatform();
}

function applyTenantFilter(): void {
  const raw = tenantFilterInput.value.trim();
  if (raw === "") {
    clearTenantFilter();
    return;
  }
  if (!/^[1-9]\d*$/.test(raw) || !Number.isSafeInteger(Number(raw))) {
    tenantFilterError.value = "请输入有效的租户 ID（正整数）";
    return;
  }
  tenantFilterError.value = "";
  tenantFilter.value = Number(raw);
  platformPage.value = 1;
  void loadPlatform();
}

function clearTenantFilter(): void {
  const hadFilter = tenantFilter.value !== null;
  tenantFilterInput.value = "";
  tenantFilterError.value = "";
  tenantFilter.value = null;
  if (!hadFilter) return;
  platformPage.value = 1;
  void loadPlatform();
}

function cleanUnknownTab(): void {
  const raw = route.query.tab;
  const value = Array.isArray(raw) ? raw[0] : raw;
  if (value !== undefined && value !== "tenant" && value !== "platform") {
    void router.replace({ query: { ...route.query, tab: "tenant" } });
  }
}

watch(
  () => activeTab.value,
  (tab) => {
    // Switching tabs must not leave the previous tab's request in flight.
    if (tab === "tenant") {
      platformController?.abort();
      void loadTenant();
    } else {
      tenantController?.abort();
      void loadPlatform();
    }
  },
  { immediate: true },
);

onMounted(cleanUnknownTab);
watch(() => route.query.tab, cleanUnknownTab);

onBeforeUnmount(() => {
  tenantController?.abort();
  platformController?.abort();
  window.clearTimeout(copyTimer);
});
</script>

<style scoped>
.audit-page {
  display: flex;
  flex-direction: column;
  gap: var(--page-gap);
}

.filter-label {
  color: var(--muted);
  font-size: var(--text-xs);
  font-weight: 600;
}

.filter-input {
  width: 140px;
  font-family: var(--font-mono);
}

.filter-hint {
  color: var(--muted);
  font-size: var(--text-xs);
  white-space: nowrap;
}

.toolbar-count {
  margin-left: auto;
  color: var(--muted);
  font-size: var(--text-xs);
  white-space: nowrap;
}

.table-scroll {
  overflow-x: auto;
}

.table-state {
  padding: 18px 16px;
  color: var(--muted);
  font-size: var(--text-sm);
}

.table-error {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  margin: 0;
  padding: 9px 16px;
  border-bottom: 1px solid color-mix(in srgb, var(--red) 20%, var(--line));
  background: color-mix(in srgb, var(--red) 6%, var(--card));
  color: var(--red);
  font-size: var(--text-sm);
}

.event-time {
  color: var(--muted);
  white-space: nowrap;
}

.event-user {
  color: var(--muted);
}

.event-action {
  color: var(--ink);
  font-weight: 550;
}

.event-object {
  color: var(--muted);
}

.event-trace {
  display: inline-block;
  max-width: 130px;
  overflow: hidden;
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  text-overflow: ellipsis;
  vertical-align: bottom;
}

.trace-copy {
  padding: 2px 6px;
  border: 1px solid transparent;
  border-radius: var(--radius-sm);
  background: transparent;
  cursor: copy;
  font: inherit;
  font-family: var(--font-mono);
  line-height: 1.4;
  text-align: left;
}

.trace-copy:hover {
  border-color: var(--line);
  color: var(--blue);
}

.permission-notice {
  display: grid;
  gap: 6px;
  padding: 24px 20px;
  color: var(--muted);
  font-size: var(--text-sm);
  line-height: 1.6;
}

.permission-notice strong {
  color: var(--ink);
  font-size: var(--text-base);
}

.permission-notice p {
  margin: 0;
}
</style>
