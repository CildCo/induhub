<template>
  <div class="asset-page">
    <PageHeader
      title="资产"
      description="按站点维护资产层级，管理资产类型及其引用关系。"
    />

    <section class="surface asset-surface">
      <p v-if="sitesLoading" class="state-block" role="status">
        正在加载站点…
      </p>

      <div v-else-if="sitesError" class="state-block is-error" role="alert">
        <span>{{ sitesError }}</span>
        <button type="button" class="state-action" @click="loadSites">
          重试
        </button>
      </div>

      <div v-else-if="sites.length === 0" class="state-block">
        <p>先创建站点</p>
        <RouterLink class="site-link" to="/sites">前往站点管理</RouterLink>
      </div>

      <template v-else>
        <div class="asset-toolbar">
          <label class="toolbar-field">
            <span>站点</span>
            <el-select
              id="asset-site"
              v-model="selectedSiteId"
              class="site-select"
              data-testid="asset-site-select"
              @change="onSiteChange"
            >
              <el-option
                v-for="site in sites"
                :key="site.id"
                :label="site.name"
                :value="site.id"
              />
            </el-select>
          </label>
          <span v-if="selectedSite" class="site-chip mono">
            {{ selectedSite.code }}
          </span>
          <div v-if="auth.can('site.asset.write')" class="toolbar-actions">
            <el-button size="small" type="primary" @click="openAddRoot">
              添加根资产
            </el-button>
            <el-button size="small" @click="typesOpen = true">
              资产类型
            </el-button>
          </div>
        </div>

        <div class="asset-body">
          <section class="asset-pane asset-tree-pane">
            <h2 class="pane-title">资产树</h2>

            <p v-if="treeLoading" class="state-block" role="status">
              正在加载资产…
            </p>
            <div
              v-else-if="treeError"
              class="state-block is-error"
              role="alert"
            >
              <span>{{ treeError }}</span>
              <button type="button" class="state-action" @click="loadTree">
                重试
              </button>
            </div>
            <p
              v-else-if="assets.length === 0"
              class="state-block"
              role="status"
            >
              该站点暂无资产
            </p>
            <AssetTree
              v-else
              :nodes="assets"
              :selected-id="selectedId"
              :expanded-ids="expandedIds"
              :readonly="!auth.can('site.asset.write')"
              @select="onSelect"
              @toggle="onToggle"
              @add-child="openAddChild"
              @rename="openRename"
              @move="openMove"
              @delete="requestDelete"
            />
          </section>

          <section class="asset-pane asset-detail-pane">
            <p v-if="!selectedAsset" class="state-block">
              从左侧资产树选择资产查看详情
            </p>
            <template v-else>
              <p v-if="actionError" class="action-error" role="alert">
                {{ actionError }}
              </p>
              <AssetDetailPanel
                :key="`${selectedAsset.id}-${detailVersion}`"
                :asset="selectedAsset"
                :type-name="typeName(selectedAsset)"
                :editable="auth.can('site.asset.write')"
                @changed="loadTree"
                @add-child="openAddChild(selectedAsset)"
                @rename="openRename(selectedAsset)"
                @move="openMove(selectedAsset)"
                @delete="requestDelete(selectedAsset)"
              />
            </template>
          </section>
        </div>
      </template>
    </section>

    <el-dialog
      v-model="addOpen"
      :title="addParent ? '添加子资产' : '添加根资产'"
      width="480px"
      destroy-on-close
    >
      <el-form label-width="80px" @submit.prevent>
        <el-form-item v-if="addParent" label="父资产">
          <span class="fixed-parent">{{ addParent.name }}</span>
        </el-form-item>
        <el-form-item label="编码" :error="addErrors.code">
          <el-input
            v-model="addForm.code"
            placeholder="编码"
            @input="addErrors.code = ''"
          />
        </el-form-item>
        <el-form-item label="名称" :error="addErrors.name">
          <el-input
            v-model="addForm.name"
            placeholder="名称"
            @input="addErrors.name = ''"
          />
        </el-form-item>
        <el-form-item label="类型">
          <el-select
            v-model="addForm.typeId"
            class="full-width"
            placeholder="选择资产类型"
            clearable
          >
            <el-option
              v-for="type in types"
              :key="type.id"
              :label="type.name"
              :value="type.id"
            />
          </el-select>
          <p v-if="typesError" class="field-hint" role="status">
            资产类型加载失败，将使用默认类型
          </p>
          <p
            v-else-if="typesLoaded && types.length === 0"
            class="field-hint"
            role="status"
          >
            暂无资产类型，将使用默认类型
          </p>
        </el-form-item>
        <p v-if="addErrors.form" class="form-error" role="alert">
          {{ addErrors.form }}
        </p>
      </el-form>
      <template #footer>
        <el-button @click="addOpen = false">取消</el-button>
        <el-button type="primary" :loading="addSaving" @click="saveAdd">
          保存
        </el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="renameOpen"
      title="重命名资产"
      width="480px"
      destroy-on-close
    >
      <el-form label-width="80px" @submit.prevent>
        <el-form-item label="编码">
          <span class="fixed-parent mono">{{ renameTarget?.code }}</span>
        </el-form-item>
        <el-form-item label="名称" :error="renameErrors.name">
          <el-input
            v-model="renameForm.name"
            placeholder="名称"
            @input="renameErrors.name = ''"
          />
        </el-form-item>
        <el-form-item label="类型">
          <el-select
            v-model="renameForm.typeId"
            class="full-width"
            placeholder="选择资产类型"
          >
            <el-option
              v-for="type in types"
              :key="type.id"
              :label="type.name"
              :value="type.id"
            />
          </el-select>
        </el-form-item>
        <p v-if="renameErrors.form" class="form-error" role="alert">
          {{ renameErrors.form }}
        </p>
      </el-form>
      <template #footer>
        <el-button @click="renameOpen = false">取消</el-button>
        <el-button
          type="primary"
          :loading="renameSaving"
          @click="saveRename"
        >
          保存
        </el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="moveOpen"
      title="移动资产"
      width="480px"
      destroy-on-close
    >
      <p class="move-current">
        当前资产：<strong>{{ moveTarget?.name }}</strong>
      </p>
      <el-form label-width="80px" @submit.prevent>
        <el-form-item label="新父资产">
          <el-select
            v-model="moveParentId"
            class="full-width"
            placeholder="选择父资产"
            :disabled="moveOptions.length === 0"
          >
            <el-option
              v-for="option in moveOptions"
              :key="option.id"
              :label="`${option.name}（${option.code}）`"
              :value="option.id"
            />
          </el-select>
          <p v-if="moveOptions.length === 0" class="field-hint">
            没有可用的父资产
          </p>
          <p v-else class="field-hint">
            后端不支持把资产移回根目录（parent_id 为空是无效操作），因此这里只列出已有资产。
          </p>
        </el-form-item>
        <p v-if="moveError" class="form-error" role="alert">
          {{ moveError }}
        </p>
      </el-form>
      <template #footer>
        <el-button @click="moveOpen = false">取消</el-button>
        <el-button
          type="primary"
          :loading="moveSaving"
          :disabled="moveParentId === null"
          @click="saveMove"
        >
          保存
        </el-button>
      </template>
    </el-dialog>

    <AssetTypeDialog
      v-model="typesOpen"
      :types="types"
      :loading="typesLoading"
      :loaded="typesLoaded"
      :error="typesError"
      @retry="loadTypes"
      @changed="onTypesChanged"
    />
  </div>
</template>

<script setup lang="ts">
import {
  computed,
  onMounted,
  onUnmounted,
  reactive,
  ref,
} from "vue";
import { useRoute, useRouter } from "vue-router";
import AssetTree from "../../components/assets/AssetTree.vue";
import PageHeader from "../../components/common/PageHeader.vue";
import { confirmDestructive } from "../../components/common/confirmAction";
import { useAuthStore } from "../../stores/auth";
import {
  assetsApi,
  sitesApi,
  type Asset,
  type AssetType,
  type Site,
} from "../../api/d3";
import {
  apiErrorStatus,
  errorMessage,
  isAbortError,
} from "../../api/errors";
import AssetTypeDialog from "./AssetTypeDialog.vue";
import AssetDetailPanel from "./AssetDetailPanel.vue";

const route = useRoute();
const router = useRouter();
const auth = useAuthStore();

const sites = ref<Site[]>([]);
const sitesLoading = ref(false);
const sitesError = ref("");
const selectedSiteId = ref<number | null>(null);

const assets = ref<Asset[]>([]);
const treeLoading = ref(false);
const treeError = ref("");
const selectedId = ref<number | null>(null);
const expandedIds = ref<number[]>([]);
const actionError = ref("");

const types = ref<AssetType[]>([]);
const typesLoading = ref(false);
const typesLoaded = ref(false);
const typesError = ref("");
const typesOpen = ref(false);
const detailVersion = ref(0);

const addOpen = ref(false);
const addParent = ref<Asset | null>(null);
const addSaving = ref(false);
const addForm = reactive<{ code: string; name: string; typeId: number | null }>(
  { code: "", name: "", typeId: null },
);
const addErrors = reactive({ code: "", name: "", form: "" });

const renameOpen = ref(false);
const renameTarget = ref<Asset | null>(null);
const renameSaving = ref(false);
const renameForm = reactive<{ name: string; typeId: number | null }>({
  name: "",
  typeId: null,
});
const renameErrors = reactive({ name: "", form: "" });

const moveOpen = ref(false);
const moveTarget = ref<Asset | null>(null);
const moveParentId = ref<number | null>(null);
const moveSaving = ref(false);
const moveError = ref("");

let sitesController: AbortController | null = null;
let treeController: AbortController | null = null;
let typesController: AbortController | null = null;

const selectedSite = computed(
  () => sites.value.find((site) => site.id === selectedSiteId.value) ?? null,
);

const allAssets = computed(() => flattenAssets(assets.value));

const selectedAsset = computed(() => {
  if (selectedId.value === null) return null;
  return findNode(assets.value, selectedId.value);
});

const typeNames = computed(
  () => new Map(types.value.map((type) => [type.id, type.name])),
);

const moveOptions = computed(() => {
  const target = moveTarget.value;
  if (!target) return [];
  const excluded = new Set<number>();
  collectSubtreeIds(target, excluded);
  return allAssets.value.filter((asset) => !excluded.has(asset.id));
});

function flattenAssets(nodes: Asset[]): Asset[] {
  const result: Asset[] = [];
  const walk = (items: Asset[]): void => {
    for (const item of items) {
      result.push(item);
      if (item.children?.length) walk(item.children);
    }
  };
  walk(nodes);
  return result;
}

function findNode(nodes: Asset[], id: number): Asset | null {
  for (const node of nodes) {
    if (node.id === id) return node;
    if (node.children?.length) {
      const found = findNode(node.children, id);
      if (found) return found;
    }
  }
  return null;
}

function collectSubtreeIds(node: Asset, into: Set<number>): void {
  into.add(node.id);
  for (const child of node.children ?? []) {
    collectSubtreeIds(child, into);
  }
}

function addExpanded(id: number): void {
  if (!expandedIds.value.includes(id)) {
    expandedIds.value = [...expandedIds.value, id];
  }
}

function onToggle(node: Asset): void {
  expandedIds.value = expandedIds.value.includes(node.id)
    ? expandedIds.value.filter((id) => id !== node.id)
    : [...expandedIds.value, node.id];
}

function onSelect(node: Asset): void {
  selectedId.value = node.id;
  actionError.value = "";
}

function revealNode(id: number): void {
  selectedId.value = id;
  let node = findNode(assets.value, id);
  while (node && node.parent_id !== null) {
    addExpanded(node.parent_id);
    node = findNode(assets.value, node.parent_id);
  }
}

async function loadSites(): Promise<void> {
  sitesController?.abort();
  const controller = new AbortController();
  sitesController = controller;
  sitesLoading.value = true;
  sitesError.value = "";
  try {
    sites.value = await sitesApi.list(controller.signal);
  } catch (reason) {
    if (isAbortError(reason)) return;
    sitesError.value = errorMessage(reason);
    return;
  } finally {
    if (sitesController === controller) {
      sitesLoading.value = false;
    }
  }
  if (sites.value.length === 0) return;

  const requested =
    typeof route.query.site_id === "string"
      ? Number(route.query.site_id)
      : Number.NaN;
  const chosen =
    sites.value.find((site) => site.id === requested) ?? sites.value[0];
  selectedSiteId.value = chosen.id;
  if (String(chosen.id) !== String(route.query.site_id ?? "")) {
    void router.replace({
      path: "/assets",
      query: { site_id: String(chosen.id) },
    });
  }
  await loadTree();
  if (route.query.create === "1") openAddRoot();
}

async function loadTree(): Promise<void> {
  const siteId = selectedSiteId.value;
  if (siteId === null) {
    assets.value = [];
    return;
  }
  treeController?.abort();
  const controller = new AbortController();
  treeController = controller;
  treeLoading.value = true;
  treeError.value = "";
  try {
    assets.value = await assetsApi.tree(siteId, controller.signal);
  } catch (reason) {
    if (isAbortError(reason)) return;
    treeError.value = errorMessage(reason);
    return;
  } finally {
    if (treeController === controller) {
      treeLoading.value = false;
    }
  }
  if (
    selectedId.value !== null &&
    !findNode(assets.value, selectedId.value)
  ) {
    selectedId.value = null;
  }
}

async function loadTypes(): Promise<void> {
  typesController?.abort();
  const controller = new AbortController();
  typesController = controller;
  typesLoading.value = true;
  typesError.value = "";
  try {
    types.value = await assetsApi.types(controller.signal);
    typesLoaded.value = true;
  } catch (reason) {
    if (isAbortError(reason)) return;
    typesError.value = errorMessage(reason);
    typesLoaded.value = true;
  } finally {
    if (typesController === controller) {
      typesLoading.value = false;
    }
  }
}

function onSiteChange(value: number): void {
  if (!value) return;
  selectedId.value = null;
  expandedIds.value = [];
  actionError.value = "";
  void router.replace({
    path: "/assets",
    query: { site_id: String(value) },
  });
  void loadTree();
}

function onTypesChanged(): void {
  detailVersion.value += 1;
  void loadTypes();
}

function typeName(asset: Asset): string {
  if (asset.type_id === null) return "—";
  return typeNames.value.get(asset.type_id) ?? `类型 #${asset.type_id}`;
}

function resetAddForm(): void {
  addForm.code = "";
  addForm.name = "";
  addForm.typeId = types.value[0]?.id ?? null;
  addErrors.code = "";
  addErrors.name = "";
  addErrors.form = "";
}

function openAddRoot(): void {
  addParent.value = null;
  resetAddForm();
  addOpen.value = true;
}

function openAddChild(parent: Asset): void {
  selectedId.value = parent.id;
  addParent.value = parent;
  resetAddForm();
  addOpen.value = true;
}

async function saveAdd(): Promise<void> {
  const siteId = selectedSiteId.value;
  if (siteId === null) return;
  addErrors.code = "";
  addErrors.name = "";
  addErrors.form = "";
  if (!addForm.code.trim()) {
    addErrors.code = "请输入编码";
    return;
  }
  if (!addForm.name.trim()) {
    addErrors.name = "请输入名称";
    return;
  }
  const parent = addParent.value;
  const requestedTypeId = addForm.typeId;
  addSaving.value = true;
  try {
    const created = await assetsApi.create({
      site_id: siteId,
      parent_id: parent?.id ?? null,
      code: addForm.code.trim(),
      name: addForm.name.trim(),
      type_id: requestedTypeId,
    });
    addOpen.value = false;
    if (parent) addExpanded(parent.id);
    // The backend auto-creates a default asset type when none is supplied;
    // refresh the type list so it appears without a full page reload.
    if (requestedTypeId === null) await loadTypes();
    await loadTree();
    revealNode(created.id);
  } catch (reason) {
    if (apiErrorStatus(reason) === 409) {
      addErrors.code = errorMessage(reason);
    } else {
      addErrors.form = `保存失败：${errorMessage(reason)}`;
    }
  } finally {
    addSaving.value = false;
  }
}

function openRename(asset: Asset): void {
  selectedId.value = asset.id;
  actionError.value = "";
  renameTarget.value = asset;
  renameForm.name = asset.name;
  renameForm.typeId = asset.type_id;
  renameErrors.name = "";
  renameErrors.form = "";
  renameOpen.value = true;
}

async function saveRename(): Promise<void> {
  const target = renameTarget.value;
  if (!target) return;
  renameErrors.name = "";
  renameErrors.form = "";
  if (!renameForm.name.trim()) {
    renameErrors.name = "请输入名称";
    return;
  }
  renameSaving.value = true;
  try {
    await assetsApi.update(target.id, {
      name: renameForm.name.trim(),
      ...(renameForm.typeId !== null
        ? { type_id: renameForm.typeId }
        : {}),
    });
    renameOpen.value = false;
    await loadTree();
    revealNode(target.id);
  } catch (reason) {
    renameErrors.form = `保存失败：${errorMessage(reason)}`;
  } finally {
    renameSaving.value = false;
  }
}

function openMove(asset: Asset): void {
  selectedId.value = asset.id;
  actionError.value = "";
  moveTarget.value = asset;
  moveParentId.value = asset.parent_id;
  moveError.value = "";
  moveOpen.value = true;
}

async function saveMove(): Promise<void> {
  const target = moveTarget.value;
  const parentId = moveParentId.value;
  if (!target || parentId === null) {
    moveError.value = "请选择新的父资产";
    return;
  }
  moveSaving.value = true;
  moveError.value = "";
  try {
    await assetsApi.update(target.id, { parent_id: parentId });
    moveOpen.value = false;
    await loadTree();
    revealNode(target.id);
  } catch (reason) {
    moveError.value = `移动失败：${errorMessage(reason)}`;
  } finally {
    moveSaving.value = false;
  }
}

async function requestDelete(asset: Asset): Promise<void> {
  selectedId.value = asset.id;
  actionError.value = "";
  const confirmed = await confirmDestructive(
    `确定删除资产「${asset.name}」？删除后不可恢复。`,
    "删除资产",
    { confirmButtonText: "删除", cancelButtonText: "取消" },
  );
  if (!confirmed) return;
  try {
    await assetsApi.remove(asset.id);
    if (selectedId.value === asset.id) {
      selectedId.value = null;
    }
    await loadTree();
  } catch (reason) {
    actionError.value = `删除失败：${errorMessage(reason)}`;
  }
}

onMounted(() => {
  void loadTypes();
  void loadSites();
});

onUnmounted(() => {
  sitesController?.abort();
  treeController?.abort();
  typesController?.abort();
});
</script>

<style scoped>
.asset-page {
  display: flex;
  flex-direction: column;
  gap: var(--page-gap);
}

.asset-surface {
  overflow: hidden;
}

.asset-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  padding: 10px 14px;
  border-bottom: 1px solid var(--line-soft);
}

.toolbar-field {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--muted);
  font-size: var(--text-xs);
}

.site-select {
  width: 220px;
}

.site-chip {
  padding: 2px 8px;
  border-radius: var(--radius-sm);
  background: var(--surface-muted);
  color: var(--muted);
  font-size: var(--text-xs);
}

.toolbar-actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
  margin-left: auto;
}

.asset-body {
  display: grid;
  grid-template-columns: 320px minmax(0, 1fr);
}

.asset-pane {
  min-width: 0;
  padding: 14px;
}

.asset-detail-pane {
  border-left: 1px solid var(--line);
}

.pane-title {
  margin: 0 0 10px;
  color: var(--ink);
  font-size: var(--text-base);
  font-weight: 650;
}

.state-block {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin: 0;
  padding: 14px 0;
  color: var(--muted);
  font-size: var(--text-sm);
}

.state-block p {
  margin: 0;
}

.state-block.is-error {
  color: var(--red);
}

.state-action {
  padding: 2px 9px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--card);
  color: var(--ink);
  font-size: var(--text-xs);
}

.state-action:hover {
  border-color: var(--blue);
  color: var(--blue);
}

.site-link {
  color: var(--blue);
  font-size: var(--text-sm);
  font-weight: 600;
}

.detail-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 16px;
  margin: 0;
}

.detail-item {
  min-width: 0;
  padding: 8px 0;
  border-bottom: 1px solid var(--line-soft);
}

.detail-item dt {
  color: var(--muted);
  font-size: var(--text-xs);
}

.detail-item dd {
  margin: 3px 0 0;
  overflow: hidden;
  color: var(--ink);
  font-size: var(--text-base);
  font-weight: 550;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.detail-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 14px;
}

.action-error {
  margin: 12px 0 0;
  padding: 8px 10px;
  border: 1px solid color-mix(in srgb, var(--red) 25%, var(--line));
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--red) 6%, var(--card));
  color: var(--red);
  font-size: var(--text-sm);
  line-height: 1.5;
}

.fixed-parent {
  color: var(--ink);
  font-size: var(--text-base);
  font-weight: 550;
}

.full-width {
  width: 100%;
}

.field-hint {
  margin: 4px 0 0;
  color: var(--muted);
  font-size: var(--text-xs);
  line-height: 1.5;
}

.form-error {
  margin: 4px 0 0;
  color: var(--red);
  font-size: var(--text-sm);
  line-height: 1.5;
}

.move-current {
  margin: 0 0 12px;
  color: var(--muted);
  font-size: var(--text-sm);
}

.move-current strong {
  color: var(--ink);
}

.mono {
  font-family: var(--font-mono);
}

@media (max-width: 900px) {
  .asset-body {
    grid-template-columns: minmax(0, 1fr);
  }

  .asset-detail-pane {
    border-top: 1px solid var(--line);
    border-left: 0;
  }

  .detail-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .toolbar-actions {
    margin-left: 0;
  }
}
</style>
