<template>
  <div class="product-page">
    <PageHeader title="产品" description="管理产品目录与物模型版本。">
      <template v-if="auth.can('product.product.write')" #actions>
        <el-button type="primary" @click="openCreate">新建产品</el-button>
      </template>
    </PageHeader>

    <ListSurface>
      <template #toolbar>
        <SearchInput
          v-model="query"
          class="toolbar-search"
          placeholder="搜索编码或名称"
          aria-label="搜索产品"
          data-testid="product-search"
        />
      </template>

      <p v-if="error" class="table-error" role="alert">
        <span>{{ error }}</span>
        <button type="button" class="table-retry" @click="reload">重试</button>
      </p>

      <p v-else-if="loading" class="table-state" role="status">
        正在加载产品…
      </p>

      <EmptyState
        v-else-if="products.length === 0"
        title="暂无产品"
        :description="
          auth.can('product.product.write')
            ? '产品定义设备的物模型，先创建产品，再注册设备。'
            : ''
        "
      >
        <AppButton
          v-if="auth.can('product.product.write')"
          type="button"
          size="sm"
          @click="openCreate"
        >
          新建产品
        </AppButton>
      </EmptyState>

      <div v-else class="table-scroll">
        <table class="data-table product-table">
          <caption class="sr-only">产品列表</caption>
          <thead>
            <tr>
              <th scope="col">编码</th>
              <th scope="col">名称</th>
              <th scope="col">分类</th>
              <th scope="col">当前版本</th>
              <th scope="col">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="filtered.length === 0" class="no-match-row">
              <td colspan="5">没有匹配的产品</td>
            </tr>
            <tr
              v-for="item in paged"
              :key="item.id"
              data-testid="product-row"
              @click="onRowClick($event, item.id)"
            >
              <td class="mono product-code">{{ item.code }}</td>
              <td>
                <RouterLink class="product-name" :to="`/products/${item.id}`">
                  {{ item.name }}
                </RouterLink>
              </td>
              <td class="muted">{{ item.category || "—" }}</td>
              <td
                class="muted version-cell"
                title="列表接口不返回版本号，打开详情可查看具体版本"
              >
                {{ versionLabel(item) }}
              </td>
              <td class="actions-cell">
                <AppButton
                  type="button"
                  @click.stop="openDetail(item.id)"
                  size="sm"
                >
                  详情
                </AppButton>
                <AppButton
                  v-if="auth.can('product.product.write')"
                  type="button"
                  @click.stop="confirmDelete(item)"
                  variant="danger" size="sm"
                >
                  删除
                </AppButton>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <template #footer>
        <span class="footer-count">
          <template v-if="query.trim()">筛选出 {{ filtered.length }} 个（共 {{ products.length }} 个）</template>
          <template v-else>共 {{ products.length }} 个产品</template>
        </span>
        <span v-if="query.trim()" class="footer-note">已应用搜索</span>
        <PaginationBar
          v-if="filtered.length > pageSize"
          class="pager"
          hide-summary
          :page="page"
          :page-size="pageSize"
          :total="filtered.length"
          @update:page="setPage"
          @update:page-size="setPageSize"
        />
      </template>
    </ListSurface>

    <p v-if="deleteError" class="delete-error" role="alert">
      {{ deleteError }}
    </p>

    <el-dialog v-model="dialogOpen" title="新建产品" width="480px">
      <el-form label-width="80px" @submit.prevent>
        <el-form-item label="编码" :error="codeError">
          <el-input
            v-model="form.code"
            placeholder="编码"
            @input="codeError = ''"
          />
        </el-form-item>
        <el-form-item label="名称" :error="nameError">
          <el-input
            v-model="form.name"
            placeholder="名称"
            @input="nameError = ''"
          />
        </el-form-item>
        <el-form-item label="分类">
          <el-input v-model="form.category" placeholder="分类（可选）" />
        </el-form-item>
        <el-form-item label="设备类型">
          <el-select v-model="form.templateId" class="template-select" data-testid="product-template">
            <el-option
              v-for="template in THING_MODEL_TEMPLATES"
              :key="template.id"
              :label="template.name"
              :value="template.id"
            />
          </el-select>
          <p class="template-hint">{{ selectedTemplate.description }}</p>
        </el-form-item>
      </el-form>
      <p v-if="submitError" class="dialog-error" role="alert">
        {{ submitError }}
      </p>
      <template #footer>
        <el-button :disabled="saving" @click="dialogOpen = false">
          取消
        </el-button>
        <el-button type="primary" :loading="saving" @click="save">
          保存
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { AppButton, SearchInput } from "../../components/ui";
import { computed, reactive, ref } from "vue";
import { useRouter } from "vue-router";
import EmptyState from "../../components/common/EmptyState.vue";
import ListSurface from "../../components/common/ListSurface.vue";
import PaginationBar from "../../components/common/PaginationBar.vue";
import PageHeader from "../../components/common/PageHeader.vue";
import { confirmDestructive } from "../../components/common/confirmAction";
import { useAuthStore } from "../../stores/auth";
import type { Product } from "../../api/d2";
import { errorMessage, apiErrorStatus } from "../../api/errors";
import { useProducts } from "./useProducts";
import { useClientPager } from "../../composables/useClientPager";
import {
  THING_MODEL_TEMPLATES,
  templateThingModel,
} from "./thingModelTemplates";

const router = useRouter();
const auth = useAuthStore();
const { products, loading, error, reload, create, remove } = useProducts();

const query = ref("");
const dialogOpen = ref(false);
const saving = ref(false);
const codeError = ref("");
const nameError = ref("");
const submitError = ref("");
const deleteError = ref("");

const form = reactive({
  code: "",
  name: "",
  category: "",
  templateId: "blank",
});

const selectedTemplate = computed(
  () =>
    THING_MODEL_TEMPLATES.find((item) => item.id === form.templateId) ??
    THING_MODEL_TEMPLATES[THING_MODEL_TEMPLATES.length - 1],
);

const filtered = computed(() => {
  const needle = query.value.trim().toLowerCase();
  if (!needle) return products.value;
  return products.value.filter(
    (product) =>
      product.code.toLowerCase().includes(needle) ||
      product.name.toLowerCase().includes(needle),
  );
});

const ordered = computed(() =>
  [...filtered.value].sort((left, right) => right.id - left.id),
);
const { page, pageSize, paged, setPage, setPageSize } = useClientPager(ordered, 20);

function versionLabel(product: Product): string {
  // The list endpoint only carries the current model version id, which is
  // internal. Show the honest published state instead of leaking the id.
  return product.current_model_version_id === null ? "未发布" : "已发布";
}

function openDetail(id: number): void {
  void router.push(`/products/${id}`);
}

/** The whole row is a mouse shortcut; the name link serves keyboard users. */
function onRowClick(event: MouseEvent, id: number): void {
  const target = event.target as HTMLElement | null;
  if (target?.closest("a, button")) return;
  openDetail(id);
}

function resetForm(): void {
  form.code = "";
  form.name = "";
  form.category = "";
  form.templateId = "blank";
  codeError.value = "";
  nameError.value = "";
  submitError.value = "";
}

function openCreate(): void {
  resetForm();
  dialogOpen.value = true;
}

async function save(): Promise<void> {
  if (saving.value) return;
  codeError.value = form.code.trim() ? "" : "请输入编码";
  nameError.value = form.name.trim() ? "" : "请输入名称";
  if (codeError.value || nameError.value) return;

  submitError.value = "";
  saving.value = true;
  try {
    await create({
      code: form.code.trim(),
      name: form.name.trim(),
      category: form.category.trim() || null,
      thing_model: templateThingModel(selectedTemplate.value),
    });
    dialogOpen.value = false;
    resetForm();
  } catch (reason) {
    // Duplicate codes come back as 409; keep the message on the code field so
    // the user sees exactly what to change.
    if (apiErrorStatus(reason) === 409) {
      codeError.value = errorMessage(reason);
    } else {
      submitError.value = `保存失败：${errorMessage(reason)}`;
    }
  } finally {
    saving.value = false;
  }
}

async function confirmDelete(product: Product): Promise<void> {
  deleteError.value = "";
  const confirmed = await confirmDestructive(
    `确定删除产品「${product.name}」？删除后不可恢复。若该产品下仍有设备，后端会拒绝删除。`,
    "删除产品",
    {
      confirmButtonText: "删除",
      cancelButtonText: "取消",
    },
  );
  if (!confirmed) return;

  try {
    await remove(product.id);
  } catch (reason) {
    deleteError.value = `删除失败：${errorMessage(reason)}`;
  }
}
</script>

<style scoped>
.product-page {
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

.product-table {
  min-width: 640px;
}

.product-table tbody tr[data-testid="product-row"] {
  cursor: pointer;
}

.product-code {
  color: var(--muted);
  font-size: var(--text-xs);
}

.product-name {
  color: var(--ink);
  font-weight: 600;
}

.product-name:hover {
  color: var(--blue);
  text-decoration: underline;
}

.version-cell {
  font-size: var(--text-xs);
}

.actions-cell {
  text-align: right;
}

.no-match-row td {
  color: var(--muted);
  text-align: center;
}

.delete-error {
  margin: 0;
  padding: 9px 14px;
  border: 1px solid color-mix(in srgb, var(--red) 26%, var(--line));
  border-radius: var(--radius);
  background: color-mix(in srgb, var(--red) 6%, var(--card));
  color: var(--red);
  font-size: var(--text-sm);
  line-height: 1.5;
}

.dialog-error {
  margin: 0 0 12px;
  padding: 8px 11px;
  border: 1px solid color-mix(in srgb, var(--red) 26%, var(--line));
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--red) 6%, var(--card));
  color: var(--red);
  font-size: var(--text-sm);
  line-height: 1.5;
}

.template-select {
  width: 100%;
}

.template-hint {
  margin: 4px 0 0;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.5;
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

.app-button + .app-button { margin-left: 6px; }
</style>
