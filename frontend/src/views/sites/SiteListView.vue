<template>
  <div class="site-page">
    <PageHeader
      title="站点"
      description="维护租户下的站点及其时区，查看站点下的资产。"
    >
      <template v-if="auth.can('site.site.write')" #actions>
        <el-button type="primary" @click="openCreate">新建站点</el-button>
      </template>
    </PageHeader>

    <ListSurface>
      <template #toolbar>
        <SearchInput
          id="site-search"
          v-model="query"
          class="toolbar-search"
          placeholder="搜索编码或名称"
          aria-label="搜索站点"
          data-testid="site-search"
        />
      </template>

      <p v-if="error" class="table-error" role="alert">
        <span>{{ error }}</span>
        <button type="button" class="table-retry" @click="load">重试</button>
      </p>

      <p v-else-if="loading" class="table-state" role="status">
        正在加载站点…
      </p>

      <EmptyState
        v-else-if="items.length === 0"
        title="暂无站点"
        :description="emptyText"
      />

      <p v-else-if="filtered.length === 0" class="table-state" role="status">
        没有符合条件的站点
      </p>

      <div v-else class="table-scroll">
        <table class="data-table site-table">
          <caption class="sr-only">站点列表</caption>
          <thead>
            <tr>
              <th scope="col">编码</th>
              <th scope="col">名称</th>
              <th scope="col">时区</th>
              <th scope="col">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="site in paged" :key="site.id" data-testid="site-row">
              <td class="mono site-code">{{ site.code }}</td>
              <td class="site-name">{{ site.name }}</td>
              <td class="muted">{{ site.timezone }}</td>
              <td class="actions-cell">
                <AppButton
                  type="button"
                  @click="openAssets(site)"
                  size="sm"
                >
                  查看资产
                </AppButton>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <template #footer>
        <span class="footer-count">
          <template v-if="query.trim()">筛选出 {{ filtered.length }} 个（共 {{ items.length }} 个）</template>
          <template v-else>共 {{ items.length }} 个站点</template>
        </span>
        <span v-if="query.trim()" class="footer-note">已应用搜索</span>
        <PaginationBar
          v-if="filtered.length > pageSize"
          hide-summary
          :page="page"
          :page-size="pageSize"
          :total="filtered.length"
          @update:page="setPage"
          @update:page-size="setPageSize"
        />
      </template>
    </ListSurface>

    <el-dialog
      v-model="dialog"
      title="新建站点"
      width="480px"
      destroy-on-close
    >
      <el-form label-width="80px" @submit.prevent>
        <el-form-item label="编码" :error="codeError">
          <el-input
            v-model="form.code"
            placeholder="编码"
            @input="clearFormErrors"
          />
        </el-form-item>
        <el-form-item label="名称">
          <el-input
            v-model="form.name"
            placeholder="名称"
            @input="clearFormErrors"
          />
        </el-form-item>
        <el-form-item label="时区">
          <el-input
            v-model="form.timezone"
            placeholder="时区"
            @input="clearFormErrors"
          />
        </el-form-item>
        <p v-if="formError" class="form-error" role="alert">
          {{ formError }}
        </p>
      </el-form>
      <template #footer>
        <el-button @click="dialog = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">
          保存
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { AppButton, SearchInput } from "../../components/ui";
import { computed, onMounted, onUnmounted, reactive, ref } from "vue";
import { useRouter } from "vue-router";
import EmptyState from "../../components/common/EmptyState.vue";
import ListSurface from "../../components/common/ListSurface.vue";
import PageHeader from "../../components/common/PageHeader.vue";
import PaginationBar from "../../components/common/PaginationBar.vue";
import { useClientPager } from "../../composables/useClientPager";
import { useAuthStore } from "../../stores/auth";
import { sitesApi, type Site } from "../../api/d3";
import {
  apiErrorStatus,
  errorMessage,
  isAbortError,
} from "../../api/errors";

const router = useRouter();
const auth = useAuthStore();

const items = ref<Site[]>([]);
const loading = ref(false);
const error = ref("");
const query = ref("");
const dialog = ref(false);
const saving = ref(false);
const codeError = ref("");
const formError = ref("");
const form = reactive({ code: "", name: "", timezone: "Asia/Shanghai" });

let loadController: AbortController | null = null;

const filtered = computed(() => {
  const needle = query.value.trim().toLowerCase();
  if (!needle) return items.value;
  return items.value.filter(
    (site) =>
      site.code.toLowerCase().includes(needle) ||
      site.name.toLowerCase().includes(needle),
  );
});

const ordered = computed(() =>
  [...filtered.value].sort((left, right) => right.id - left.id),
);
const { page, pageSize, paged, setPage, setPageSize } = useClientPager(ordered, 50);

const emptyText = computed(() => {
  if (query.value.trim()) return "没有符合条件的站点";
  return auth.can("site.site.write") ? "先新建一个站点" : "";
});

async function load(): Promise<void> {
  loadController?.abort();
  const controller = new AbortController();
  loadController = controller;
  loading.value = true;
  error.value = "";
  try {
    items.value = await sitesApi.list(controller.signal);
  } catch (reason) {
    if (isAbortError(reason)) return;
    error.value = errorMessage(reason);
  } finally {
    if (loadController === controller) {
      loading.value = false;
    }
  }
}

function openCreate(): void {
  Object.assign(form, { code: "", name: "", timezone: "Asia/Shanghai" });
  codeError.value = "";
  formError.value = "";
  dialog.value = true;
}

function clearFormErrors(): void {
  codeError.value = "";
  formError.value = "";
}

function validate(): boolean {
  codeError.value = "";
  formError.value = "";
  if (!form.code.trim()) {
    codeError.value = "请输入编码";
    return false;
  }
  if (!form.name.trim()) {
    formError.value = "请输入名称";
    return false;
  }
  return true;
}

async function save(): Promise<void> {
  if (!validate()) return;
  saving.value = true;
  try {
    await sitesApi.create({
      code: form.code.trim(),
      name: form.name.trim(),
      timezone: form.timezone.trim() || "Asia/Shanghai",
    });
    dialog.value = false;
    // Keep the freshly created row visible even if a search was active.
    query.value = "";
    await load();
  } catch (reason) {
    if (apiErrorStatus(reason) === 409) {
      codeError.value = errorMessage(reason);
    } else {
      formError.value = `保存失败：${errorMessage(reason)}`;
    }
  } finally {
    saving.value = false;
  }
}

function openAssets(site: Site): void {
  void router.push({ path: "/assets", query: { site_id: String(site.id) } });
}

onMounted(load);
onUnmounted(() => loadController?.abort());
</script>

<style scoped>
.site-page {
  display: flex;
  flex-direction: column;
  gap: var(--page-gap);
}

.toolbar-search {
  width: 240px;
}

.toolbar-count {
  margin-left: auto;
  color: var(--muted);
  font-size: var(--text-xs);
  white-space: nowrap;
}

.table-error,
.table-state {
  margin: 0;
  padding: 14px 17px;
  color: var(--muted);
  font-size: var(--text-sm);
  line-height: 1.5;
}

.table-error {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  color: var(--red);
}

.table-retry {
  padding: 2px 9px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--card);
  color: var(--ink);
  font-size: var(--text-xs);
}

.table-retry:hover {
  border-color: var(--blue);
  color: var(--blue);
}

.table-scroll {
  overflow-x: auto;
}

.site-table {
  min-width: 620px;
}

.site-code {
  color: var(--muted);
  font-size: var(--text-xs);
}

.site-name {
  color: var(--ink);
  font-weight: 550;
}

.actions-cell {
  text-align: right;
}

.form-error {
  margin: 4px 0 0;
  color: var(--red);
  font-size: var(--text-sm);
}

.mono {
  font-family: var(--font-mono);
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
</style>
