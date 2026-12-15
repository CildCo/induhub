import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import {
  devicesApi,
  productsApi,
  sitesApi,
  type Device,
  type DeviceCreateBody,
  type DeviceListParams,
  type Product,
  type Site,
} from "../../api/d2";
import { errorMessage } from "../../api/errors";

/** Status tones mirrored from the Bento `StatusPill` primitive. */
export type DeviceStatusTone =
  | "online"
  | "offline"
  | "warning"
  | "error"
  | "neutral";

export interface DeviceFilterState {
  /** `0` means "all products"; selects use a real id otherwise. */
  productId: number;
  /** `0` means "all sites". */
  siteId: number;
  lifecycle: string;
  connectivity: string;
  tagKey: string;
  tagValue: string;
}

/** Lifecycle select: labels map to the backend's real status values. */
export const LIFECYCLE_OPTIONS = [
  { value: "", label: "全部" },
  { value: "pre_registered", label: "待激活" },
  { value: "active", label: "在用" },
  { value: "disabled", label: "停用" },
  { value: "retired", label: "退役" },
] as const;

export const CONNECTIVITY_OPTIONS = [
  { value: "", label: "全部" },
  { value: "online", label: "在线" },
  { value: "offline", label: "离线" },
] as const;

export function lifecycleLabel(status: string): string {
  switch (status) {
    case "pre_registered":
      return "待激活";
    case "active":
      return "在用";
    case "disabled":
      return "停用";
    case "retired":
      return "退役";
    default:
      return status || "未知";
  }
}

export function lifecycleTone(status: string): DeviceStatusTone {
  switch (status) {
    case "active":
      return "online";
    case "pre_registered":
      return "warning";
    case "disabled":
      return "error";
    case "retired":
      return "offline";
    default:
      return "neutral";
  }
}

export function connectivityLabel(status: string): string {
  switch (status) {
    case "online":
      return "在线";
    case "offline":
      return "离线";
    default:
      return status || "未知";
  }
}

export function connectivityTone(status: string): DeviceStatusTone {
  return status === "online" ? "online" : "offline";
}

/**
 * Device list state for the Bento devices page.
 *
 * The backend does the filtering and paging: product, site, lifecycle,
 * connectivity, search, tag filters, sort, page and page size all travel as
 * query parameters. That keeps the first paint fast on large tenants.
 */
export function useDevices() {
  const devices = ref<Device[]>([]);
  const products = ref<Product[]>([]);
  const sites = ref<Site[]>([]);
  const loading = ref(false);
  const error = ref("");
  const total = ref(0);
  const page = ref(1);
  const pageSize = ref(20);
  const search = ref("");

  const filters = reactive<DeviceFilterState>({
    productId: 0,
    siteId: 0,
    lifecycle: "",
    connectivity: "",
    tagKey: "",
    tagValue: "",
  });

  // Tags only affect the server query when 查询 is pressed, so an in-progress
  // edit in the inputs cannot silently change an unrelated reload.
  const appliedTags = reactive({ key: "", value: "" });

  let controller: AbortController | null = null;
  let disposed = false;
  let searchTimer: ReturnType<typeof setTimeout> | null = null;

  const filtered = computed(() => devices.value);

  const activeFilterCount = computed(() => {
    let count = 0;
    if (filters.productId !== 0) count += 1;
    if (filters.siteId !== 0) count += 1;
    if (filters.lifecycle) count += 1;
    if (filters.connectivity) count += 1;
    // Tag inputs only count once 查询 has sent them to the server; a typed but
    // unsubmitted tag pair has not narrowed the list yet.
    if (appliedTags.key || appliedTags.value) count += 1;
    return count;
  });

  const hasActiveFilters = computed(() => activeFilterCount.value > 0);

  async function reload(): Promise<void> {
    if (disposed) return;
    controller?.abort();
    const current = new AbortController();
    controller = current;

    loading.value = true;
    error.value = "";
    try {
      const params: DeviceListParams = {
        page: page.value,
        page_size: pageSize.value,
        sort: "-id",
      };
      if (filters.productId !== 0) params.product_id = filters.productId;
      if (filters.siteId !== 0) params.site_id = filters.siteId;
      if (filters.lifecycle) params.lifecycle_status = filters.lifecycle;
      if (filters.connectivity) {
        params.connectivity_status = filters.connectivity;
      }
      if (search.value.trim()) params.q = search.value.trim();
      if (appliedTags.key) params.tag_key = appliedTags.key;
      if (appliedTags.value) params.tag_value = appliedTags.value;

      const [devicePage, productItems, siteItems] = await Promise.all([
        devicesApi.page(params, current.signal),
        productsApi.list(current.signal),
        sitesApi.list(current.signal),
      ]);
      if (current.signal.aborted) return;
      devices.value = devicePage.items;
      total.value = devicePage.total;
      products.value = productItems;
      sites.value = siteItems;
    } catch (reason) {
      if (current.signal.aborted) return;
      devices.value = [];
      total.value = 0;
      error.value = `设备列表加载失败：${errorMessage(reason)}`;
    } finally {
      if (current === controller) loading.value = false;
    }
  }

  function resetAndReload(): void {
    page.value = 1;
    void reload();
  }

  /** Send the current tag key/value to the server and refresh the list. */
  function applyTagFilter(): void {
    appliedTags.key = filters.tagKey.trim();
    appliedTags.value = filters.tagValue.trim();
    resetAndReload();
  }

  function clearFilters(): void {
    filters.productId = 0;
    filters.siteId = 0;
    filters.lifecycle = "";
    filters.connectivity = "";
    filters.tagKey = "";
    filters.tagValue = "";
    appliedTags.key = "";
    appliedTags.value = "";
    search.value = "";
    resetAndReload();
  }

  function setPage(value: number): void {
    page.value = Math.max(1, value);
    void reload();
  }

  function setPageSize(value: number): void {
    pageSize.value = Math.max(1, Math.min(value, 200));
    page.value = 1;
    void reload();
  }

  async function create(body: DeviceCreateBody): Promise<Device> {
    const device = await devicesApi.create(body);
    if (!disposed) await reload();
    return device;
  }

  async function remove(id: number): Promise<void> {
    await devicesApi.remove(id);
    if (!disposed) await reload();
  }

  watch(
    () => [filters.productId, filters.siteId, filters.lifecycle, filters.connectivity],
    () => resetAndReload(),
  );
  watch(search, () => {
    if (searchTimer) clearTimeout(searchTimer);
    searchTimer = setTimeout(() => resetAndReload(), 300);
  });

  onMounted(() => {
    void reload();
  });

  onBeforeUnmount(() => {
    disposed = true;
    controller?.abort();
    if (searchTimer) clearTimeout(searchTimer);
  });

  return {
    devices,
    products,
    sites,
    loading,
    error,
    total,
    page,
    pageSize,
    search,
    filters,
    filtered,
    activeFilterCount,
    hasActiveFilters,
    reload,
    applyTagFilter,
    clearFilters,
    setPage,
    setPageSize,
    create,
    remove,
    errorMessage,
  };
}
