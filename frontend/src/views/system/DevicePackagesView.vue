<template>
  <div class="packages-page" data-testid="packages-page">
    <PageHeader
      title="设备包"
      description="把产品、点位、看板与规则打包安装到当前租户；已存在的编码会自动跳过，不会覆盖现有数据。"
    />

    <p
      v-if="actionMessage"
      class="action-banner is-success"
      role="status"
      data-testid="packages-action-message"
    >
      {{ actionMessage }}
    </p>
    <p
      v-if="actionError"
      class="action-banner"
      role="alert"
      data-testid="packages-action-error"
    >
      {{ actionError }}
    </p>

    <ListSurface>
      <template #toolbar>
        <span class="toolbar-count">共 {{ total }} 个设备包</span>
        <AppButton
          v-if="canWrite"
          type="button"
          data-testid="package-open-create"
          @click="openCreate"
          variant="primary" size="sm"
        >
          新建设备包
        </AppButton>
      </template>

      <div v-if="loading" class="table-state" role="status">正在加载设备包…</div>
      <p v-else-if="error" class="table-error" role="alert">
        <span>{{ error }}</span>
        <AppButton type="button" @click="loadPackages(true)" size="sm">重试</AppButton>
      </p>
      <EmptyState
        v-else-if="packages.length === 0"
        title="暂无设备包"
        description="创建后即可一键接入产品、设备、点位、看板与规则。"
      />

      <div v-else class="table-scroll">
        <table class="data-table">
          <caption class="sr-only">设备包列表</caption>
          <thead>
            <tr>
              <th scope="col">名称 / 编码</th>
              <th scope="col">设备</th>
              <th scope="col">点位</th>
              <th scope="col">规则</th>
              <th scope="col">看板</th>
              <th scope="col">描述</th>
              <th scope="col">创建时间</th>
              <th scope="col">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="pkg in packages" :key="pkg.id" data-testid="package-row">
              <td class="name-cell">
                <span class="package-name" data-testid="package-name">
                  {{ pkg.name }}
                </span>
                <span class="code-chip" data-testid="package-code">
                  {{ pkg.code }}
                </span>
              </td>
              <td class="mono count-cell" data-testid="package-device-count">
                {{ pkg.device_count }}
              </td>
              <td class="mono count-cell" data-testid="package-point-count">
                {{ pkg.point_count }}
              </td>
              <td class="mono count-cell" data-testid="package-rule-count">
                {{ pkg.rule_count }}
              </td>
              <td>
                <span
                  v-if="pkg.has_dashboard"
                  class="dashboard-badge"
                  data-testid="package-dashboard-badge"
                >
                  包含看板
                </span>
                <span v-else class="muted" data-testid="package-dashboard-badge">—</span>
              </td>
              <td class="description-cell">{{ pkg.description || "—" }}</td>
              <td class="muted" data-testid="package-created">
                {{ formatCreatedAt(pkg.created_at) }}
              </td>
              <td class="actions-cell">
                <AppButton
                  v-if="canWrite"
                  type="button"
                  data-testid="package-install"
                  :aria-label="`安装设备包 ${pkg.name}`"
                  @click="openInstall(pkg)"
                  size="sm"
                >
                  安装
                </AppButton>
                <AppButton
                  v-if="canWrite"
                  type="button"
                  data-testid="package-delete"
                  :disabled="deletingId !== null"
                  :aria-label="`删除设备包 ${pkg.name}`"
                  @click="removePackage(pkg)"
                  variant="danger" size="sm"
                >
                  {{ deletingId === pkg.id ? "删除中…" : "删除" }}
                </AppButton>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div v-if="!loading && !error && packages.length < total" class="load-more-row">
        <AppButton
          type="button"
          :disabled="loadingMore"
          data-testid="packages-load-more"
          @click="loadMore"
          size="sm"
        >
          {{ loadingMore ? "加载中…" : `加载更多（${packages.length}/${total}）` }}
        </AppButton>
      </div>
    </ListSurface>


    <el-dialog
      v-model="installOpen"
      title="安装设备包"
      width="720px"
      :close-on-click-modal="false"
      data-testid="package-install-dialog"
      @closed="resetInstall"
    >
      <template v-if="!installResult">
        <p class="install-lead">
          即将安装「{{ installPackage?.name }}」（{{ installPackage?.code }}）。
          已存在的产品、设备、点位、看板或规则编码会自动跳过，不会覆盖已有数据。
        </p>
        <el-form label-width="96px" @submit.prevent>
          <el-form-item label="目标站点">
            <el-select
              v-model="installSiteId"
              class="full-width"
              clearable
              placeholder="不指定（按清单 site_code 或留空）"
              :disabled="installing || installSitesLoading"
              data-testid="package-install-site"
            >
              <el-option
                v-for="site in installSites"
                :key="site.id"
                :label="`${site.name}（${site.code}）`"
                :value="site.id"
              />
            </el-select>
            <p
              v-if="installSitesError"
              class="field-error"
              role="alert"
              data-testid="package-install-sites-error"
            >
              {{ installSitesError }}
            </p>
            <p v-else class="field-hint">
              指定后，本次创建的设备都归属该站点，优先于清单中的 site_code。
            </p>
          </el-form-item>
          <p
            v-if="installError"
            class="form-error"
            role="alert"
            data-testid="package-install-error"
          >
            {{ installError }}
          </p>
        </el-form>
      </template>

      <div v-else class="install-result" data-testid="package-install-result">
        <section class="result-section">
          <h3>已创建</h3>
          <dl class="result-list" data-testid="package-install-created">
            <div class="result-row">
              <dt>产品</dt>
              <dd>
                {{ idText(installResult.created.product_id) }}
              </dd>
            </div>
            <div class="result-row">
              <dt>设备</dt>
              <dd>
                {{ installResult.created.device_ids.length }} 台{{
                  installResult.created.device_ids.length
                    ? `（${idList(installResult.created.device_ids)}）`
                    : ""
                }}
              </dd>
            </div>
            <div class="result-row">
              <dt>点位</dt>
              <dd>{{ installResult.created.point_count }} 个</dd>
            </div>
            <div class="result-row">
              <dt>看板</dt>
              <dd>{{ idText(installResult.created.dashboard_id) }}</dd>
            </div>
            <div class="result-row">
              <dt>规则</dt>
              <dd>
                {{ installResult.created.rule_ids.length }} 条{{
                  installResult.created.rule_ids.length
                    ? `（${idList(installResult.created.rule_ids)}）`
                    : ""
                }}
              </dd>
            </div>
          </dl>
          <div class="result-links">
            <RouterLink class="result-link" to="/devices">
              设备
            </RouterLink>
            <RouterLink class="result-link" to="/dashboards">
              看板
            </RouterLink>
            <RouterLink class="result-link" to="/rules">
              规则
            </RouterLink>
          </div>
        </section>

        <section class="result-section">
          <h3>已跳过（{{ installResult.skipped.length }}）</h3>
          <p
            v-if="installResult.skipped.length === 0"
            class="state-line"
            data-testid="package-install-skipped-empty"
          >
            无
          </p>
          <ul v-else class="result-list">
            <li
              v-for="(item, index) in installResult.skipped"
              :key="`skipped-${index}`"
              class="result-item"
              data-testid="package-install-skipped-row"
            >
              {{ describeEntity(item) }}（已存在，跳过）
            </li>
          </ul>
        </section>

        <section class="result-section">
          <h3>错误（{{ installResult.errors.length }}）</h3>
          <p
            v-if="installResult.errors.length === 0"
            class="state-line"
            data-testid="package-install-errors-empty"
          >
            无
          </p>
          <ul v-else class="result-list">
            <li
              v-for="(item, index) in installResult.errors"
              :key="`error-${index}`"
              class="result-item is-error"
              data-testid="package-install-error-row"
            >
              {{ describeEntity(item) }}：{{ item.error }}
            </li>
          </ul>
        </section>
      </div>

      <template #footer>
        <template v-if="!installResult">
          <el-button :disabled="installing" @click="installOpen = false">
            取消
          </el-button>
          <el-button
            type="primary"
            :loading="installing"
            data-testid="package-install-submit"
            @click="submitInstall"
          >
            安装
          </el-button>
        </template>
        <el-button
          v-else
          type="primary"
          data-testid="package-install-done"
          @click="installOpen = false"
        >
          完成
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import PageHeader from "../../components/common/PageHeader.vue";
import { AppButton } from "../../components/ui";
import ListSurface from "../../components/common/ListSurface.vue";
import EmptyState from "../../components/common/EmptyState.vue";
import { confirmDestructive } from "../../components/common/confirmAction";
import { useAuthStore } from "../../stores/auth";
import { sitesApi } from "../../api/d3";
import type { Site } from "../../api/client";
import {
  devicePackagesApi,
  type DevicePackageInstallError,
  type DevicePackageInstallResult,
  type DevicePackageSkipped,
  type DevicePackageSummary,
} from "../../api/packages";
import {
  apiErrorDetails,
  apiErrorStatus,
  errorMessage,
  isAbortError,
} from "../../api/errors";

const PAGE_SIZE = 50;
const auth = useAuthStore();
const route = useRoute();
const router = useRouter();
const canWrite = computed(() => auth.can("device.device.write"));

function openCreate(): void {
  clearBanners();
  void router.push("/admin/packages/new");
}

const packages = ref<DevicePackageSummary[]>([]);
const total = ref(0);
const listPage = ref(1);
const loading = ref(true);
const loadingMore = ref(false);
const error = ref("");
const actionMessage = ref("");
const actionError = ref("");
const deletingId = ref<number | null>(null);

const installOpen = ref(false);
const installPackage = ref<DevicePackageSummary | null>(null);
const installSiteId = ref<number | null>(null);
const installSites = ref<Site[]>([]);
const installSitesLoading = ref(false);
const installSitesLoaded = ref(false);
const installSitesError = ref("");
const installing = ref(false);
const installError = ref("");
const installResult = ref<DevicePackageInstallResult | null>(null);

let listController: AbortController | null = null;
let installController: AbortController | null = null;
let sitesController: AbortController | null = null;
let disposed = false;

function clearBanners(): void {
  actionMessage.value = "";
  actionError.value = "";
}

async function loadPackages(reset = true): Promise<void> {
  if (!reset && (loading.value || loadingMore.value)) return;
  listController?.abort();
  const controller = new AbortController();
  listController = controller;
  if (reset) {
    loading.value = true;
  } else {
    loadingMore.value = true;
  }
  error.value = "";
  const page = reset ? 1 : listPage.value + 1;
  try {
    const result = await devicePackagesApi.list(
      page,
      PAGE_SIZE,
      controller.signal,
    );
    if (controller.signal.aborted || listController !== controller) return;
    packages.value = reset
      ? result.items
      : [...packages.value, ...result.items];
    total.value = result.total;
    listPage.value = result.page;
  } catch (reason) {
    if (isAbortError(reason) || controller.signal.aborted) return;
    if (apiErrorStatus(reason) === 403) {
      error.value = "无权访问设备包（403）";
    } else {
      error.value = `设备包加载失败：${errorMessage(reason)}`;
    }
  } finally {
    if (listController === controller) {
      loading.value = false;
      loadingMore.value = false;
    }
  }
}

function loadMore(): void {
  void loadPackages(false);
}

function formatCreatedAt(raw: string): string {
  if (!raw) return "—";
  const normalized = /[zZ]|[+-]\d\d:?\d\d$/.test(raw) ? raw : `${raw}Z`;
  const date = new Date(normalized);
  if (Number.isNaN(date.getTime())) return raw;
  return date.toLocaleString("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

/* ----------------------------------------------------------------- install */

async function ensureSites(): Promise<void> {
  if (installSitesLoaded.value || installSitesLoading.value) return;
  sitesController?.abort();
  const controller = new AbortController();
  sitesController = controller;
  installSitesLoading.value = true;
  installSitesError.value = "";
  try {
    const sites = await sitesApi.list(controller.signal);
    if (controller.signal.aborted || sitesController !== controller) return;
    installSites.value = sites;
    installSitesLoaded.value = true;
  } catch (reason) {
    if (isAbortError(reason) || controller.signal.aborted) return;
    installSitesError.value = `站点加载失败：${errorMessage(reason)}`;
  } finally {
    if (sitesController === controller) installSitesLoading.value = false;
  }
}

function openInstall(pkg: DevicePackageSummary): void {
  clearBanners();
  resetInstall();
  installPackage.value = pkg;
  installOpen.value = true;
  void ensureSites();
}

function resetInstall(): void {
  installPackage.value = null;
  installSiteId.value = null;
  installing.value = false;
  installError.value = "";
  installResult.value = null;
  installController?.abort();
  installController = null;
}

function idText(id: number | null): string {
  return id === null ? "—" : `#${id}`;
}

function idList(ids: number[]): string {
  return ids.map((id) => `#${id}`).join("、");
}

const TYPE_LABELS: Record<string, string> = {
  product: "产品",
  device: "设备",
  point: "点位",
  dashboard: "看板",
  rule: "规则",
};

function describeEntity(
  item: DevicePackageSkipped | DevicePackageInstallError,
): string {
  const type = TYPE_LABELS[item.type] ?? item.type;
  const code = item.code ?? item.name ?? "";
  return code ? `${type} ${code}` : type;
}

async function submitInstall(): Promise<void> {
  const pkg = installPackage.value;
  if (!pkg || installing.value) return;
  clearBanners();
  installError.value = "";
  installing.value = true;
  installController?.abort();
  const controller = new AbortController();
  installController = controller;
  try {
    const result = await devicePackagesApi.install(
      pkg.id,
      installSiteId.value === null ? {} : { site_id: installSiteId.value },
      controller.signal,
    );
    if (controller.signal.aborted || disposed) return;
    installResult.value = result;
    if (result.errors.length > 0) {
      actionError.value = `设备包 ${pkg.name} 安装完成，但有 ${result.errors.length} 项失败`;
    } else {
      actionMessage.value = `设备包 ${pkg.name} 安装完成`;
    }
  } catch (reason) {
    if (isAbortError(reason) || controller.signal.aborted) return;
    if (apiErrorStatus(reason) === 403) {
      installError.value = "无权安装设备包（403），需要租户级 device.device.write 权限";
    } else {
      installError.value = `安装失败：${errorMessage(reason)}`;
    }
  } finally {
    if (!disposed && installController === controller) {
      installing.value = false;
      installController = null;
    }
  }
}

/* ------------------------------------------------------------------ delete */

async function removePackage(pkg: DevicePackageSummary): Promise<void> {
  if (deletingId.value !== null) return;
  clearBanners();
  const confirmed = await confirmDestructive(
    `确定删除设备包「${pkg.name}」？只会移除清单记录，已安装的产品、设备、点位、看板与规则不会被删除。`,
    "删除设备包",
    { confirmButtonText: "删除", cancelButtonText: "取消" },
  );
  if (!confirmed || disposed) return;
  deletingId.value = pkg.id;
  try {
    await devicePackagesApi.remove(pkg.id);
    if (disposed) return;
    actionMessage.value = `已删除设备包 ${pkg.name}（${pkg.code}）`;
    await loadPackages(true);
  } catch (reason) {
    if (isAbortError(reason)) return;
    actionError.value = `删除失败：${errorMessage(reason)}`;
  } finally {
    if (!disposed) deletingId.value = null;
  }
}

onMounted(() => {
  const created = route.query.created;
  const createdCode = Array.isArray(created) ? created[0] : created;
  if (typeof createdCode === "string" && createdCode) {
    actionMessage.value = `已创建设备包 ${createdCode}`;
    const query = { ...route.query };
    delete query.created;
    void router.replace({ query });
  } else if (route.query.create === "1") {
    void router.replace("/admin/packages/new");
    return;
  }
  void loadPackages(true);
});

onBeforeUnmount(() => {
  disposed = true;
  listController?.abort();
  installController?.abort();
  sitesController?.abort();
});
</script>

<style scoped>
.packages-page {
  display: flex;
  flex-direction: column;
  gap: var(--page-gap);
}

.action-banner {
  margin: 0;
  padding: 9px 14px;
  border: 1px solid color-mix(in srgb, var(--red) 28%, var(--line));
  border-radius: var(--radius);
  background: color-mix(in srgb, var(--red) 5%, var(--card));
  color: var(--red);
  font-size: var(--text-sm);
}

.action-banner.is-success {
  border-color: color-mix(in srgb, var(--green) 30%, var(--line));
  background: color-mix(in srgb, var(--green) 6%, var(--card));
  color: var(--green);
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

.name-cell {
  white-space: nowrap;
}

.package-name {
  color: var(--ink);
  font-weight: 600;
}

.code-chip {
  display: inline-block;
  margin-left: 8px;
  padding: 1px 7px;
  border: 1px solid var(--line);
  border-radius: 999px;
  background: var(--card);
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: var(--text-xs);
}

.count-cell {
  color: var(--ink);
  white-space: nowrap;
}

.dashboard-badge {
  display: inline-flex;
  padding: 1px 8px;
  border: 1px solid color-mix(in srgb, var(--blue) 28%, var(--line));
  border-radius: 999px;
  background: var(--blue-soft);
  color: var(--blue);
  font-size: var(--text-xs);
  white-space: nowrap;
}

.description-cell {
  max-width: 240px;
  overflow-wrap: anywhere;
  color: var(--muted);
}

.actions-cell {
  text-align: right;
  white-space: nowrap;
}

.load-more-row {
  display: flex;
  justify-content: center;
  padding: 12px 16px;
}

.manifest-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  width: 100%;
  margin-top: 8px;
}

.field-hint {
  color: var(--muted);
  font-size: 12px;
  line-height: 1.5;
}

.field-error {
  width: 100%;
  margin: 4px 0 0;
  color: var(--red);
  font-size: 12px;
  line-height: 1.5;
}

.form-error {
  margin: 4px 0 0;
  color: var(--red);
  font-size: 12px;
}

.full-width {
  width: 100%;
}

.install-lead {
  margin: 0 0 14px;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.6;
}

.install-result {
  display: grid;
  gap: 16px;
}

.result-section h3 {
  margin: 0 0 6px;
  color: var(--ink);
  font-size: 12px;
  font-weight: 600;
}

.result-list {
  display: grid;
  gap: 4px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.result-row {
  display: flex;
  gap: 10px;
  color: var(--ink);
  font-size: 12px;
}

.result-row dt {
  min-width: 44px;
  color: var(--muted);
}

.result-row dd {
  margin: 0;
  font-family: var(--font-mono);
}

.result-item {
  padding: 5px 9px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--card);
  color: var(--ink);
  font-size: 12px;
  line-height: 1.5;
}

.result-item.is-error {
  border-color: color-mix(in srgb, var(--red) 25%, var(--line));
  background: color-mix(in srgb, var(--red) 4%, #ffffff);
  color: var(--red);
}

.state-line {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
}

.result-links {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 10px;
}

.result-link {
  display: inline-flex;
  padding: 4px 11px;
  border: 1px solid color-mix(in srgb, var(--blue) 30%, var(--line));
  border-radius: 8px;
  background: color-mix(in srgb, var(--blue) 6%, var(--card));
  color: var(--blue);
  font-size: 12px;
  text-decoration: none;
}

.result-link:hover {
  background: color-mix(in srgb, var(--blue) 12%, var(--card));
}

.mono {
  font-family: var(--font-mono);
}

.muted {
  color: var(--muted);
  white-space: nowrap;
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

.app-button + .app-button { margin-left: 6px; }
</style>
