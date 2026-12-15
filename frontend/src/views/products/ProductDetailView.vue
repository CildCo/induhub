<template>
  <div class="product-detail">
    <DetailHeader
      title="产品详情"
      :subtitle="subtitle"
      back-to="/products"
      back-label="返回产品列表"
    />

    <nav
      v-if="!notFound"
      class="detail-tabs"
      role="tablist"
      aria-label="产品详情分区"
    >
      <button
        v-for="(tab, index) in TABS"
        :key="tab.key"
        type="button"
        role="tab"
        class="tab-button"
        :class="{ 'is-active': activeTab === tab.key }"
        :id="`product-tab-${tab.key}`"
        :aria-controls="`product-panel-${tab.key}`"
        :aria-selected="activeTab === tab.key"
        :tabindex="activeTab === tab.key ? 0 : -1"
        :data-testid="`tab-${tab.key}`"
        @click="selectTab(tab.key)"
        @keydown="onTabKeydown($event, index)"
      >
        {{ tab.label }}
      </button>
    </nav>

    <div
      v-if="notFound || (loading && !product) || (error && !product)"
      class="surface state-surface"
    >
      <template v-if="notFound">
        <h2 class="state-title">产品不存在</h2>
        <p class="state-text">没有找到这个产品，它可能已被删除。</p>
        <RouterLink class="state-link" to="/products">
          返回产品列表
        </RouterLink>
      </template>

      <p
        v-else-if="loading && !product"
        class="state-text"
        role="status"
      >
        正在加载产品…
      </p>

      <div v-else class="state-error" role="alert">
        <span>{{ error }}</span>
        <button type="button" class="state-action" @click="load">
          重试
        </button>
      </div>
    </div>

    <template v-else-if="product">
      <div
        v-if="activeTab === 'overview'"
        id="product-panel-overview"
        class="tab-panel"
        role="tabpanel"
        aria-labelledby="product-tab-overview"
        tabindex="0"
      >
        <div class="overview-grid">
          <ProductOverviewSection
            ref="overviewRef"
            :product="product"
            :current-version="currentVersion"
            :saving="saving"
            :save-error="saveError"
            @edit="onEdit"
            @reset="saveError = ''"
          />
          <ProductVersionsSection
            :product="product"
            :versions="versions"
            :loading="versionsLoading"
            :error="versionsError"
            :pending="actionPending"
            :action-error="actionError"
            @publish="onPublish"
            @rollback="onRollback"
            @retry="reloadVersions"
          />
        </div>
      </div>

      <div
        v-else-if="activeTab === 'versions'"
        id="product-panel-versions"
        class="tab-panel"
        role="tabpanel"
        aria-labelledby="product-tab-versions"
        tabindex="0"
      >
        <ProductVersionsSection
          :product="product"
          :versions="versions"
          :loading="versionsLoading"
          :error="versionsError"
          :pending="actionPending"
          :action-error="actionError"
          @publish="onPublish"
          @rollback="onRollback"
          @retry="reloadVersions"
        />
      </div>

      <!-- KeepAlive caches component vnodes only, so the editor component
           must stay the direct child; the panel role lives on its root. -->
      <KeepAlive :max="4">
        <ThingModelEditor
          v-if="activeTab === 'model'"
          :key="editorKey"
          id="product-panel-model"
          class="tab-panel"
          role="tabpanel"
          aria-labelledby="product-tab-model"
          tabindex="0"
          :product="product"
          @saved="onDraftSaved"
        />
      </KeepAlive>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import DetailHeader from "../../components/common/DetailHeader.vue";
import {
  productsApi,
  type ModelVersion,
  type Product,
  type ProductUpdateBody,
} from "../../api/d2";
import { apiErrorStatus, errorMessage } from "../../api/errors";
import ProductOverviewSection from "./ProductOverviewSection.vue";
import ProductVersionsSection from "./ProductVersionsSection.vue";
import ThingModelEditor from "./ThingModelEditor.vue";

const TABS = [
  { key: "overview", label: "概览" },
  { key: "model", label: "物模型" },
  { key: "versions", label: "版本" },
] as const;

type TabKey = (typeof TABS)[number]["key"];

const route = useRoute();
const router = useRouter();

const product = ref<Product | null>(null);
const versions = ref<ModelVersion[]>([]);
const loading = ref(true);
const error = ref("");
const notFound = ref(false);
const versionsLoading = ref(true);
const versionsError = ref("");
const saving = ref(false);
const saveError = ref("");
const actionPending = ref(false);
const actionError = ref("");
const overviewRef = ref<InstanceType<typeof ProductOverviewSection> | null>(
  null,
);

let pageController: AbortController | null = null;
let versionsController: AbortController | null = null;
let saveController: AbortController | null = null;
let actionController: AbortController | null = null;
let disposed = false;

const productId = computed(() => {
  const raw = route.params.id;
  const value = Array.isArray(raw) ? raw[0] : raw;
  return Number(value);
});

const subtitle = computed(() =>
  product.value ? `${product.value.code} · ${product.value.name}` : "",
);

function isProductTab(value: unknown): value is TabKey {
  return typeof value === "string" && TABS.some((tab) => tab.key === value);
}

const activeTab = computed<TabKey>(() => {
  const raw = route.query.tab;
  const value = Array.isArray(raw) ? raw[0] : raw;
  return isProductTab(value) ? value : "overview";
});

const currentVersion = computed<number | null>(() => {
  const currentId = product.value?.current_model_version_id;
  if (currentId === null || currentId === undefined) return null;
  return versions.value.find((version) => version.id === currentId)?.version ?? null;
});

const editorKey = computed(
  () =>
    `${product.value?.id ?? 0}:${product.value?.current_model_version_id ?? 0}`,
);

function selectTab(tab: TabKey): void {
  if (activeTab.value === tab) return;
  // A stale continuation must never rewrite another product's URL. While the
  // current product is still loading (null) the route id is the only identity.
  if (
    disposed ||
    (product.value !== null && product.value.id !== productId.value)
  ) {
    return;
  }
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
    document.getElementById(`product-tab-${tab.key}`)?.focus();
  });
}

async function load(): Promise<void> {
  // A route-id change must never keep rendering the previous product while the
  // new one loads, and the old versions request must not race the new one.
  pageController?.abort();
  versionsController?.abort();
  saveController?.abort();
  actionController?.abort();
  const controller = new AbortController();
  pageController = controller;

  product.value = null;
  versions.value = [];
  actionError.value = "";

  const id = productId.value;
  if (!Number.isInteger(id) || id <= 0) {
    notFound.value = true;
    loading.value = false;
    versionsLoading.value = false;
    return;
  }

  loading.value = true;
  versionsLoading.value = true;
  error.value = "";
  versionsError.value = "";
  notFound.value = false;

  const [productResult, versionsResult] = await Promise.allSettled([
    productsApi.get(id, controller.signal),
    productsApi.versions(id, controller.signal),
  ]);
  if (controller.signal.aborted) return;

  if (productResult.status === "fulfilled") {
    product.value = productResult.value;
  } else if (apiErrorStatus(productResult.reason) === 404) {
    product.value = null;
    notFound.value = true;
  } else {
    product.value = null;
    error.value = `产品加载失败：${errorMessage(productResult.reason)}`;
  }
  loading.value = false;

  if (versionsResult.status === "fulfilled") {
    versions.value = versionsResult.value;
  } else {
    versions.value = [];
    versionsError.value = `模型版本加载失败：${errorMessage(versionsResult.reason)}`;
  }
  versionsLoading.value = false;
}

async function reloadVersions(): Promise<void> {
  const id = productId.value;
  if (
    disposed ||
    !product.value ||
    product.value.id !== id ||
    !Number.isInteger(id)
  ) {
    return;
  }

  versionsController?.abort();
  const controller = new AbortController();
  versionsController = controller;
  versionsLoading.value = true;
  versionsError.value = "";
  try {
    const items = await productsApi.versions(id, controller.signal);
    if (
      controller.signal.aborted ||
      disposed ||
      product.value?.id !== id ||
      productId.value !== id
    ) {
      return;
    }
    versions.value = items;
  } catch (reason) {
    if (
      controller.signal.aborted ||
      disposed ||
      product.value?.id !== id ||
      productId.value !== id
    ) {
      return;
    }
    versions.value = [];
    versionsError.value = `模型版本加载失败：${errorMessage(reason)}`;
  } finally {
    if (controller === versionsController) versionsLoading.value = false;
  }
}

async function onEdit(payload: ProductUpdateBody): Promise<void> {
  if (!product.value || saving.value) return;
  const id = product.value.id;
  const routeId = productId.value;
  saveController?.abort();
  const controller = new AbortController();
  saveController = controller;
  saving.value = true;
  saveError.value = "";
  try {
    // The PUT response is authoritative; replace the displayed product with it
    // instead of guessing what the server stored.
    const updated = await productsApi.update(id, payload, controller.signal);
    if (
      controller.signal.aborted ||
      disposed ||
      product.value?.id !== id ||
      productId.value !== routeId
    ) {
      return;
    }
    product.value = updated;
    overviewRef.value?.closeEdit();
  } catch (reason) {
    if (
      controller.signal.aborted ||
      disposed ||
      product.value?.id !== id ||
      productId.value !== routeId
    ) {
      return;
    }
    saveError.value = `保存失败：${errorMessage(reason)}`;
  } finally {
    if (saveController === controller) {
      saveController = null;
      saving.value = false;
    }
  }
}

async function onDraftSaved(_version: ModelVersion): Promise<void> {
  // The editor's save continuation must not move another product's page.
  if (disposed || !product.value || product.value.id !== productId.value) {
    return;
  }
  await reloadVersions();
  if (disposed || !product.value || product.value.id !== productId.value) {
    return;
  }
  selectTab("versions");
}

async function onPublish(version: ModelVersion): Promise<void> {
  await runVersionAction("publish", version);
}

async function onRollback(version: ModelVersion): Promise<void> {
  await runVersionAction("rollback", version);
}

async function runVersionAction(
  action: "publish" | "rollback",
  version: ModelVersion,
): Promise<void> {
  if (!product.value || actionPending.value) return;
  const id = product.value.id;
  const routeId = productId.value;
  actionController?.abort();
  const controller = new AbortController();
  actionController = controller;
  actionPending.value = true;
  actionError.value = "";
  try {
    const updated =
      action === "publish"
        ? await productsApi.publish(id, version.version, controller.signal)
        : await productsApi.rollback(id, version.version, controller.signal);
    if (
      controller.signal.aborted ||
      disposed ||
      product.value?.id !== id ||
      productId.value !== routeId
    ) {
      return;
    }
    product.value = updated;
    await reloadVersions();
  } catch (reason) {
    if (
      controller.signal.aborted ||
      disposed ||
      product.value?.id !== id ||
      productId.value !== routeId
    ) {
      return;
    }
    const label = action === "publish" ? "发布" : "回滚";
    actionError.value = `${label}失败：${errorMessage(reason)}`;
  } finally {
    if (actionController === controller) {
      actionController = null;
      actionPending.value = false;
    }
  }
}

function cleanUnknownTab(): void {
  const raw = route.query.tab;
  const value = Array.isArray(raw) ? raw[0] : raw;
  if (value !== undefined && !isProductTab(value)) {
    void router.replace({ query: { ...route.query, tab: "overview" } });
  }
}

watch(
  () => route.params.id,
  () => {
    void load();
  },
);

watch(() => route.query.tab, cleanUnknownTab);

onMounted(() => {
  cleanUnknownTab();
  void load();
});

onBeforeUnmount(() => {
  disposed = true;
  pageController?.abort();
  versionsController?.abort();
  saveController?.abort();
  actionController?.abort();
});
</script>

<style scoped>
.product-detail {
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
}

.overview-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--space-4);
  align-items: start;
}

.state-surface {
  padding: 18px;
}

.state-title {
  margin: 0 0 8px;
  color: var(--ink);
  font-size: var(--text-lg);
  font-weight: 650;
}

.state-text {
  margin: 0;
  color: var(--muted);
  font-size: var(--text-sm);
  line-height: 1.6;
}

.state-link {
  display: inline-block;
  margin-top: 10px;
  color: var(--blue);
  font-size: var(--text-sm);
  font-weight: 600;
}

.state-link:hover {
  text-decoration: underline;
}

.state-error {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  color: var(--red);
  font-size: var(--text-sm);
}

.state-action {
  padding: 3px 10px;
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

@media (max-width: 1100px) {
  .overview-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
