<template>
  <div class="dashboards-page" data-testid="dashboard-page">
    <PageHeader
      title="看板"
      description="用组件与变量搭建工业数据看板，支持版本保存、分享链接与 JSON 导入导出。"
    />

    <p v-if="actionMessage" class="banner is-success" role="status">
      {{ actionMessage }}
    </p>
    <p
      v-if="actionError"
      class="banner"
      role="alert"
      data-testid="dashboard-action-error"
    >
      {{ actionError }}
    </p>

    <ListSurface>
      <template #toolbar>
        <div class="filter-tabs" role="group" aria-label="看板筛选">
          <button
            type="button"
            class="filter-tab"
            :class="{ 'is-active': templateFilter === 'all' }"
            :aria-pressed="templateFilter === 'all'"
            data-testid="dashboard-filter-all"
            @click="selectFilter('all')"
          >
            全部
          </button>
          <button
            type="button"
            class="filter-tab"
            :class="{ 'is-active': templateFilter === 'boards' }"
            :aria-pressed="templateFilter === 'boards'"
            data-testid="dashboard-filter-boards"
            @click="selectFilter('boards')"
          >
            看板
          </button>
          <button
            type="button"
            class="filter-tab"
            :class="{ 'is-active': templateFilter === 'templates' }"
            :aria-pressed="templateFilter === 'templates'"
            data-testid="dashboard-filter-templates"
            @click="selectFilter('templates')"
          >
            模板
          </button>
        </div>
        <SearchInput
          v-model="query"
          class="toolbar-search"
          placeholder="搜索名称或编码"
          aria-label="搜索看板"
          data-testid="dashboard-search"
        />
        <AppButton
          v-if="auth.can('dashboard.dashboard.write')"
          type="button"
          data-testid="dashboard-import-open"
          @click="openImport"
          variant="ghost" size="sm"
        >
          导入
        </AppButton>
        <button
          v-if="auth.can('dashboard.dashboard.write')"
          type="button"
          class="toolbar-primary"
          data-testid="dashboard-create-open"
          @click="openCreate"
        >
          新建看板
        </button>
        <input
          ref="importInput"
          class="sr-only"
          type="file"
          accept="application/json,.json"
          aria-label="选择看板导入文件"
          @change="onImportFile"
        />
      </template>

      <p v-if="loading" class="surface-status" role="status">正在加载看板…</p>
      <div v-else-if="error" class="surface-status is-error" role="alert">
        <span>{{ error }}</span>
        <AppButton type="button" @click="load" size="sm">重试</AppButton>
      </div>
      <EmptyState
        v-else-if="items.length === 0"
        title="暂无看板"
        :description="
          auth.can('dashboard.dashboard.write')
            ? '新建看板或从模板开始搭建。'
            : '还没有可查看的看板。'
        "
      >
        <button
          v-if="auth.can('dashboard.dashboard.write')"
          type="button"
          class="toolbar-primary"
          @click="openCreate"
        >
          新建看板
        </button>
      </EmptyState>
      <template v-else>
        <div class="dashboard-grid">
          <article
            v-for="dashboard in items"
            :key="dashboard.id"
            class="dashboard-card"
            data-testid="dashboard-card"
            :data-dashboard-code="dashboard.code"
          >
            <header class="card-head">
              <div class="card-heading">
                <h2 class="card-title">{{ dashboard.name }}</h2>
                <span class="card-code mono">{{ dashboard.code }}</span>
              </div>
              <div class="card-badges">
                <StatusPill
                  v-if="dashboard.is_template"
                  label="模板"
                  tone="warning"
                  data-testid="dashboard-card-template"
                />
                <StatusPill
                  v-if="dashboard.is_public"
                  label="已分享"
                  tone="online"
                  data-testid="dashboard-card-share"
                />
              </div>
            </header>

            <p class="card-desc">
              {{ dashboard.description || "暂无描述" }}
            </p>
            <p class="card-meta">
              <span data-testid="dashboard-card-widgets">
                {{ dashboard.widget_count }} 个组件
              </span>
              <span class="mono">v{{ dashboard.version }}</span>
              <span>更新 {{ formatTime(dashboard.updated_at) }}</span>
            </p>

            <footer class="card-actions">
              <AppButton
                type="button"
                data-testid="dashboard-preview"
                :disabled="!canPreview"
                :title="canPreview ? undefined : '预览页将在后续版本提供'"
                @click="router.push(`/dashboards/${dashboard.id}`)"
                size="sm"
              >
                预览
              </AppButton>
              <AppButton
                v-if="auth.can('dashboard.dashboard.write')"
                type="button"
                data-testid="dashboard-edit"
                :disabled="!canEdit"
                :title="canEdit ? undefined : '编辑器将在后续版本提供'"
                @click="router.push(`/dashboards/${dashboard.id}/edit`)"
                size="sm"
              >
                编辑
              </AppButton>
              <el-dropdown
                trigger="click"
                @command="onDashboardCommand($event, dashboard)"
              >
                <button
                  type="button"
                  class="row-more"
                  aria-label="更多操作"
                  data-testid="dashboard-more"
                >
                  ⋯
                </button>
                <template #dropdown>
                  <el-dropdown-menu>
                    <el-dropdown-item
                      v-if="auth.can('dashboard.dashboard.share')"
                      command="share"
                      data-testid="dashboard-share"
                    >
                      分享
                    </el-dropdown-item>
                    <el-dropdown-item
                      v-if="auth.can('dashboard.dashboard.write')"
                      command="duplicate"
                      :disabled="duplicatingId !== null"
                      data-testid="dashboard-duplicate"
                    >
                      {{ duplicatingId === dashboard.id ? "复制中…" : "复制" }}
                    </el-dropdown-item>
                    <el-dropdown-item
                      v-if="
                        auth.can('dashboard.dashboard.write') &&
                        !dashboard.is_template
                      "
                      command="save-template"
                      :disabled="templateBusyId !== null"
                      data-testid="dashboard-save-template"
                    >
                      {{
                        templateBusyId === dashboard.id
                          ? "保存中…"
                          : "另存为模板"
                      }}
                    </el-dropdown-item>
                    <el-dropdown-item
                      v-if="
                        auth.can('dashboard.dashboard.write') &&
                        dashboard.is_template
                      "
                      command="use-template"
                      :disabled="templateBusyId !== null"
                      data-testid="dashboard-use-template"
                    >
                      {{
                        templateBusyId === dashboard.id
                          ? "处理中…"
                          : "从此模板新建"
                      }}
                    </el-dropdown-item>
                    <el-dropdown-item
                      v-if="
                        auth.can('dashboard.dashboard.write') &&
                        dashboard.is_template
                      "
                      command="unmark-template"
                      :disabled="templateBusyId !== null"
                      data-testid="dashboard-unmark-template"
                    >
                      取消模板
                    </el-dropdown-item>
                    <el-dropdown-item
                      command="export"
                      :disabled="exportingId !== null"
                      data-testid="dashboard-export"
                    >
                      {{ exportingId === dashboard.id ? "导出中…" : "导出" }}
                    </el-dropdown-item>
                    <el-dropdown-item
                      v-if="auth.can('dashboard.dashboard.write')"
                      command="delete"
                      divided
                      :disabled="deletingId !== null"
                      class="menu-danger"
                      data-testid="dashboard-delete"
                    >
                      {{ deletingId === dashboard.id ? "删除中…" : "删除" }}
                    </el-dropdown-item>
                  </el-dropdown-menu>
                </template>
              </el-dropdown>
            </footer>
          </article>
        </div>
        <PaginationBar
          :page="page"
          :page-size="pageSize"
          :total="total"
          unit="个看板"
          @update:page="changePage"
          @update:page-size="changePageSize"
        />
      </template>
    </ListSurface>

    <el-dialog
      v-model="createOpen"
      title="新建看板"
      width="560px"
      :close-on-click-modal="false"
      data-testid="dashboard-create-dialog"
      @closed="resetCreate"
    >
      <div class="dashboard-form">
        <p
          v-if="formError"
          class="form-error"
          role="alert"
          data-testid="dashboard-form-error"
        >
          {{ formError }}
        </p>
        <label class="field">
          <span class="field-label">名称</span>
          <el-input
            v-model="formName"
            maxlength="128"
            data-testid="dashboard-name"
          />
        </label>
        <label class="field">
          <span class="field-label">编码</span>
          <el-input
            v-model="formCode"
            maxlength="64"
            placeholder="例如 line-a-overview"
            data-testid="dashboard-code"
          />
        </label>
        <label class="field">
          <span class="field-label">描述（可选）</span>
          <el-input
            v-model="formDescription"
            type="textarea"
            :rows="3"
            maxlength="512"
            data-testid="dashboard-description"
          />
        </label>
        <el-checkbox v-model="formIsTemplate" data-testid="dashboard-form-template">
          保存为模板
        </el-checkbox>
      </div>
      <template #footer>
        <el-button :disabled="saving" @click="createOpen = false">
          取消
        </el-button>
        <el-button
          type="primary"
          :loading="saving"
          data-testid="dashboard-save"
          @click="saveDashboard"
        >
          保存
        </el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="shareOpen"
      title="分享看板"
      width="560px"
      :close-on-click-modal="false"
      data-testid="dashboard-share-dialog"
      @closed="resetShare"
    >
      <div class="share-body">
        <p v-if="shareError" class="form-error" role="alert">
          {{ shareError }}
        </p>
        <p class="dialog-hint">
          看板「{{ shareTarget?.name ?? "" }}」将通过只读链接对外展示。
        </p>

        <template v-if="shareLink">
          <label class="field">
            <span class="field-label">分享链接</span>
            <div class="share-row">
              <el-input
                :model-value="shareLink"
                readonly
                data-testid="dashboard-share-link"
              />
              <AppButton
                type="button"
                data-testid="dashboard-share-copy"
                @click="copyShareLink"
                variant="primary" size="md"
              >
                复制
              </AppButton>
            </div>
          </label>
          <p class="dialog-hint">
            任何持有链接的人都可只读查看，并且只能读取看板引用的设备数据。
          </p>
          <p v-if="copyNotice" class="copy-note" role="status">
            {{ copyNotice }}
          </p>
        </template>

        <p v-else-if="shareTarget?.is_public" class="dialog-hint">
          该看板已开启分享。为安全起见，链接仅在生成时显示一次；重新生成会使旧链接立即失效。
        </p>
        <p v-else-if="shareBusy" class="dialog-hint" role="status">
          正在生成分享链接…
        </p>
        <p v-else class="dialog-hint">
          生成链接后即可复制发送。未分享的看板不会对外暴露。
        </p>
      </div>
      <template #footer>
        <AppButton
          v-if="shareTarget?.is_public"
          type="button"
          data-testid="dashboard-share-revoke"
          :disabled="shareBusy"
          @click="revokeShare"
          variant="danger" size="md"
        >
          撤销分享
        </AppButton>
        <AppButton
          type="button"
          data-testid="dashboard-share-regenerate"
          :disabled="shareBusy"
          @click="generateShare"
          size="md"
        >
          {{ shareTarget?.is_public ? "重新生成链接" : "生成链接" }}
        </AppButton>
        <el-button @click="shareOpen = false">关闭</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { AppButton, SearchInput } from "../../components/ui";
import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRouter } from "vue-router";
import StatusPill from "../../components/bento/StatusPill.vue";
import PageHeader from "../../components/common/PageHeader.vue";
import ListSurface from "../../components/common/ListSurface.vue";
import PaginationBar from "../../components/common/PaginationBar.vue";
import EmptyState from "../../components/common/EmptyState.vue";
import { confirmDestructive } from "../../components/common/confirmAction";
import { useAuthStore } from "../../stores/auth";
import { errorMessage, isAbortError } from "../../api/errors";
import {
  DEFAULT_DASHBOARD_LAYOUT,
  dashboardsApi,
  type DashboardSummary,
} from "../../api/dashboards";

const CODE_RE = /^[A-Za-z0-9][A-Za-z0-9_.-]*$/;

const router = useRouter();
const auth = useAuthStore();
const canPreview = router
  .getRoutes()
  .some((record) => record.path === "/dashboards/:id");
const canEdit = router
  .getRoutes()
  .some((record) => record.path === "/dashboards/:id/edit");

const items = ref<DashboardSummary[]>([]);
const total = ref(0);
const page = ref(1);
const pageSize = ref(20);
const query = ref("");
type TemplateFilter = "all" | "boards" | "templates";
const templateFilter = ref<TemplateFilter>("all");
const loading = ref(true);
const error = ref("");
const actionMessage = ref("");
const actionError = ref("");
const duplicatingId = ref<number | null>(null);
const templateBusyId = ref<number | null>(null);
const exportingId = ref<number | null>(null);
const deletingId = ref<number | null>(null);

const createOpen = ref(false);
const formName = ref("");
const formCode = ref("");
const formDescription = ref("");
const formIsTemplate = ref(false);
const formError = ref("");
const saving = ref(false);
const importInput = ref<HTMLInputElement | null>(null);

const shareOpen = ref(false);
const shareTarget = ref<DashboardSummary | null>(null);
const shareLink = ref("");
const shareBusy = ref(false);
const shareError = ref("");
const copyNotice = ref("");

let listController: AbortController | null = null;
let searchTimer: ReturnType<typeof setTimeout> | undefined;

function formatTime(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

async function load(): Promise<void> {
  listController?.abort();
  const controller = new AbortController();
  listController = controller;
  loading.value = true;
  error.value = "";
  try {
    const result = await dashboardsApi.list(
      {
        q: query.value.trim() || undefined,
        template:
          templateFilter.value === "all"
            ? undefined
            : templateFilter.value === "templates",
        page: page.value,
        limit: pageSize.value,
      },
      controller.signal,
    );
    if (controller.signal.aborted || listController !== controller) return;
    items.value = result.items;
    total.value = result.total;
  } catch (reason) {
    if (isAbortError(reason) || controller.signal.aborted) return;
    error.value = `看板加载失败：${errorMessage(reason)}`;
  } finally {
    if (listController === controller) loading.value = false;
  }
}

function changePage(value: number): void {
  page.value = value;
  void load();
}

function changePageSize(value: number): void {
  pageSize.value = value;
  page.value = 1;
  void load();
}

function selectFilter(value: TemplateFilter): void {
  if (templateFilter.value === value) return;
  templateFilter.value = value;
  page.value = 1;
  void load();
}

watch(query, () => {
  if (searchTimer) clearTimeout(searchTimer);
  searchTimer = setTimeout(() => {
    page.value = 1;
    void load();
  }, 250);
});

function updateSummary(id: number, patch: Partial<DashboardSummary>): void {
  const entry = items.value.find((item) => item.id === id);
  if (entry) Object.assign(entry, patch);
}

function openCreate(): void {
  resetCreate();
  createOpen.value = true;
}

function resetCreate(): void {
  formName.value = "";
  formCode.value = "";
  formDescription.value = "";
  formIsTemplate.value = false;
  formError.value = "";
  saving.value = false;
}

async function saveDashboard(): Promise<void> {
  formError.value = "";
  const name = formName.value.trim();
  const code = formCode.value.trim();
  if (!name) {
    formError.value = "请输入看板名称";
    return;
  }
  if (!code) {
    formError.value = "请输入看板编码";
    return;
  }
  if (code.length > 64 || !CODE_RE.test(code)) {
    formError.value = "编码必须为 1-64 位字母、数字、下划线、点或短横线";
    return;
  }
  saving.value = true;
  actionError.value = "";
  try {
    await dashboardsApi.create({
      code,
      name,
      description: formDescription.value.trim(),
      layout: DEFAULT_DASHBOARD_LAYOUT,
      widgets: [],
      variables: [],
      is_template: formIsTemplate.value,
    });
    createOpen.value = false;
    actionMessage.value = `看板「${name}」已创建`;
    page.value = 1;
    await load();
  } catch (reason) {
    formError.value = errorMessage(reason);
  } finally {
    saving.value = false;
  }
}

async function duplicateDashboard(dashboard: DashboardSummary): Promise<void> {
  duplicatingId.value = dashboard.id;
  actionError.value = "";
  try {
    const copy = await dashboardsApi.duplicate(dashboard.id);
    actionMessage.value = `已复制为「${copy.name}」`;
    page.value = 1;
    await load();
  } catch (reason) {
    actionError.value = `复制失败：${errorMessage(reason)}`;
  } finally {
    duplicatingId.value = null;
  }
}

async function saveAsTemplate(dashboard: DashboardSummary): Promise<void> {
  templateBusyId.value = dashboard.id;
  actionError.value = "";
  try {
    await dashboardsApi.update(dashboard.id, {
      version: dashboard.version,
      is_template: true,
    });
    actionMessage.value = `已将「${dashboard.name}」另存为模板`;
    await load();
  } catch (reason) {
    actionError.value = `另存为模板失败：${errorMessage(reason)}`;
  } finally {
    templateBusyId.value = null;
  }
}

async function useTemplate(dashboard: DashboardSummary): Promise<void> {
  templateBusyId.value = dashboard.id;
  actionError.value = "";
  try {
    const copy = await dashboardsApi.duplicate(dashboard.id);
    // Duplicates start as normal boards; clear the flag explicitly so the
    // copy is always editable as a regular dashboard.
    await dashboardsApi.update(copy.id, {
      version: copy.version,
      is_template: false,
    });
    actionMessage.value = `已从模板「${dashboard.name}」新建「${copy.name}」`;
    page.value = 1;
    await load();
    if (canEdit) {
      await router.push(`/dashboards/${copy.id}/edit`);
    }
  } catch (reason) {
    actionError.value = `从模板新建失败：${errorMessage(reason)}`;
  } finally {
    templateBusyId.value = null;
  }
}

async function unmarkTemplate(dashboard: DashboardSummary): Promise<void> {
  templateBusyId.value = dashboard.id;
  actionError.value = "";
  try {
    await dashboardsApi.update(dashboard.id, {
      version: dashboard.version,
      is_template: false,
    });
    actionMessage.value = `已取消「${dashboard.name}」的模板标记`;
    await load();
  } catch (reason) {
    actionError.value = `取消模板失败：${errorMessage(reason)}`;
  } finally {
    templateBusyId.value = null;
  }
}

async function removeDashboard(dashboard: DashboardSummary): Promise<void> {
  const confirmed = await confirmDestructive(
    `删除看板「${dashboard.name}」？该操作不能撤销。`,
    "删除看板",
    { confirmButtonText: "删除", cancelButtonText: "取消" },
  );
  if (!confirmed) return;
  deletingId.value = dashboard.id;
  actionError.value = "";
  try {
    await dashboardsApi.remove(dashboard.id);
    actionMessage.value = "看板已删除";
    if (items.value.length === 1 && page.value > 1) page.value -= 1;
    await load();
  } catch (reason) {
    actionError.value = `删除失败：${errorMessage(reason)}`;
  } finally {
    deletingId.value = null;
  }
}

async function exportDashboard(dashboard: DashboardSummary): Promise<void> {
  exportingId.value = dashboard.id;
  actionError.value = "";
  try {
    const { blob, filename } = await dashboardsApi.export(dashboard.id);
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    URL.revokeObjectURL(url);
    actionMessage.value = `已导出 ${filename}`;
  } catch (reason) {
    actionError.value = `导出失败：${errorMessage(reason)}`;
  } finally {
    exportingId.value = null;
  }
}

function openImport(): void {
  importInput.value?.click();
}

/** Overflow menu routes to the same handlers as the former inline buttons. */
function onDashboardCommand(
  command: unknown,
  dashboard: DashboardSummary,
): void {
  switch (command) {
    case "share":
      openShare(dashboard);
      break;
    case "duplicate":
      void duplicateDashboard(dashboard);
      break;
    case "save-template":
      void saveAsTemplate(dashboard);
      break;
    case "use-template":
      void useTemplate(dashboard);
      break;
    case "unmark-template":
      void unmarkTemplate(dashboard);
      break;
    case "export":
      void exportDashboard(dashboard);
      break;
    case "delete":
      void removeDashboard(dashboard);
      break;
  }
}

async function onImportFile(event: Event): Promise<void> {
  const input = event.target;
  if (!(input instanceof HTMLInputElement)) return;
  const file = input.files?.[0];
  input.value = "";
  if (!file) return;
  actionError.value = "";
  try {
    const text = await file.text();
    let payload: unknown;
    try {
      payload = JSON.parse(text);
    } catch {
      throw new Error("导入文件不是合法 JSON");
    }
    const created = await dashboardsApi.import(
      payload as Record<string, unknown>,
    );
    actionMessage.value = `已导入看板「${created.name}」`;
    page.value = 1;
    await load();
  } catch (reason) {
    actionError.value = `导入失败：${errorMessage(reason)}`;
  }
}

function openShare(dashboard: DashboardSummary): void {
  shareTarget.value = dashboard;
  shareLink.value = "";
  shareBusy.value = false;
  shareError.value = "";
  copyNotice.value = "";
  shareOpen.value = true;
}

function resetShare(): void {
  shareTarget.value = null;
  shareLink.value = "";
  shareBusy.value = false;
  shareError.value = "";
  copyNotice.value = "";
}

async function generateShare(): Promise<void> {
  const target = shareTarget.value;
  if (!target) return;
  shareBusy.value = true;
  shareError.value = "";
  copyNotice.value = "";
  try {
    const result = await dashboardsApi.share(target.id);
    shareLink.value = `${window.location.origin}${result.url_path}`;
    shareTarget.value = { ...target, is_public: true };
    updateSummary(target.id, { is_public: true });
    actionMessage.value = "分享链接已生成";
  } catch (reason) {
    shareError.value = `生成分享链接失败：${errorMessage(reason)}`;
  } finally {
    shareBusy.value = false;
  }
}

async function revokeShare(): Promise<void> {
  const target = shareTarget.value;
  if (!target) return;
  const confirmed = await confirmDestructive(
    `撤销看板「${target.name}」的分享？已发出的链接将立即失效。`,
    "撤销分享",
    { confirmButtonText: "撤销", cancelButtonText: "取消" },
  );
  if (!confirmed) return;
  shareBusy.value = true;
  shareError.value = "";
  try {
    await dashboardsApi.revoke(target.id);
    updateSummary(target.id, { is_public: false });
    shareTarget.value = { ...target, is_public: false };
    shareLink.value = "";
    copyNotice.value = "";
    actionMessage.value = "分享已撤销";
  } catch (reason) {
    shareError.value = `撤销分享失败：${errorMessage(reason)}`;
  } finally {
    shareBusy.value = false;
  }
}

async function copyShareLink(): Promise<void> {
  try {
    await navigator.clipboard.writeText(shareLink.value);
    copyNotice.value = "已复制到剪贴板";
  } catch {
    copyNotice.value = "复制失败，请手动选择链接复制";
  }
}

onMounted(() => {
  void load();
});

onBeforeUnmount(() => {
  listController?.abort();
  if (searchTimer) clearTimeout(searchTimer);
});
</script>

<style scoped>
.dashboards-page {
  display: flex;
  flex-direction: column;
  gap: var(--page-gap);
}

.toolbar-search {
  width: 240px;
}

.filter-tabs {
  display: inline-flex;
  gap: 2px;
  padding: 2px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--card);
}

.filter-tab {
  padding: 4px 11px;
  border: 0;
  border-radius: 5px;
  background: transparent;
  color: var(--muted);
  font-size: var(--text-sm);
}

.filter-tab.is-active {
  background: var(--blue-soft);
  color: var(--blue);
  font-weight: 600;
}

.toolbar-count {
  margin-left: auto;
  color: var(--muted);
  font-size: var(--text-xs);
  white-space: nowrap;
}

.toolbar-primary {
  height: 32px;
  padding: 0 14px;
  border: 1px solid var(--primary-action-bg);
  border-radius: var(--radius-sm);
  background: var(--primary-action-bg);
  color: var(--primary-action-ink);
  font-size: var(--text-sm);
  font-weight: 600;
}

.surface-status {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  margin: 0;
  padding: 18px 14px;
  color: var(--muted);
  font-size: var(--text-sm);
}

.surface-status.is-error {
  color: var(--red);
}

.dashboard-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  gap: var(--space-3);
  padding: var(--space-3);
}

.dashboard-card {
  display: flex;
  min-width: 0;
  flex-direction: column;
  padding: 14px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--card);
}

.card-head {
  display: flex;
  align-items: flex-start;
  gap: var(--space-2);
}

.card-heading {
  min-width: 0;
  flex: 1;
}

.card-title {
  margin: 0;
  overflow: hidden;
  color: var(--ink);
  font-size: var(--text-md);
  font-weight: 650;
  line-height: 1.3;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.card-code {
  display: block;
  margin-top: 2px;
  overflow: hidden;
  color: var(--faint);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.card-badges {
  display: flex;
  flex-wrap: wrap;
  flex: none;
  gap: 4px;
}

.card-desc {
  margin: 10px 0;
  color: var(--muted);
  font-size: var(--text-sm);
  line-height: 1.55;
  word-break: break-word;
}

.card-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 5px 12px;
  margin: 0 0 12px;
  color: var(--muted);
  font-size: 12px;
}

.card-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: auto;
  padding-top: 10px;
  border-top: 1px solid var(--line-soft);
}

.row-more {
  width: 28px;
  height: 26px;
  padding: 0;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--card);
  color: var(--muted);
  font-size: 12px;
  line-height: 1;
}

.row-more:hover {
  border-color: color-mix(in srgb, var(--blue) 30%, var(--line));
  color: var(--blue);
}

:deep(.menu-danger) {
  color: var(--red);
}

.banner {
  margin: 0;
  padding: 9px 12px;
  border: 1px solid color-mix(in srgb, var(--red) 30%, var(--line));
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--red) 6%, var(--card));
  color: var(--red);
  font-size: var(--text-sm);
}

.banner.is-success {
  border-color: color-mix(in srgb, var(--green) 30%, var(--line));
  background: color-mix(in srgb, var(--green) 6%, var(--card));
  color: var(--green);
}

.dashboard-form,
.share-body {
  display: grid;
  gap: 11px;
}

.field {
  display: grid;
  gap: 6px;
}

.field-label {
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
}

.dialog-hint {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.55;
}

.form-error {
  margin: 0;
  color: var(--red);
  font-size: 12px;
}

.copy-note {
  margin: 0;
  color: var(--green);
  font-size: 12px;
}

.share-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.share-row :deep(.el-input) {
  min-width: 0;
  flex: 1;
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

@media (max-width: 760px) {
  .toolbar-search {
    width: 100%;
  }

  .toolbar-count {
    margin-left: 0;
  }
}

.surface-status .app-button { margin-left: auto; }
</style>
