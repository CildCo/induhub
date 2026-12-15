import { onBeforeUnmount, onMounted, ref } from "vue";
import {
  productsApi,
  type Product,
  type ProductCreateBody,
} from "../../api/d2";
import { errorMessage } from "../../api/errors";

/**
 * Product list state for the Bento pages.
 *
 * Every reload owns an AbortController so a slow response can never overwrite
 * a newer one or state from an unmounted page. Mutations (create/update/remove)
 * are deliberately not aborted once sent; after the server confirms them the
 * list reloads, so no optimistic row is invented on the client.
 */
export function useProducts() {
  const products = ref<Product[]>([]);
  const loading = ref(false);
  const error = ref("");

  let controller: AbortController | null = null;
  let disposed = false;

  async function reload(): Promise<void> {
    if (disposed) return;
    controller?.abort();
    const current = new AbortController();
    controller = current;

    loading.value = true;
    error.value = "";
    try {
      const items = await productsApi.list(current.signal);
      if (current.signal.aborted) return;
      products.value = items;
    } catch (reason) {
      if (current.signal.aborted) return;
      products.value = [];
      error.value = `产品列表加载失败：${errorMessage(reason)}`;
    } finally {
      if (current === controller) loading.value = false;
    }
  }

  async function create(body: ProductCreateBody): Promise<Product> {
    const product = await productsApi.create(body);
    if (!disposed) await reload();
    return product;
  }

  async function remove(id: number): Promise<void> {
    await productsApi.remove(id);
    if (!disposed) await reload();
  }

  onMounted(() => {
    void reload();
  });

  onBeforeUnmount(() => {
    disposed = true;
    controller?.abort();
  });

  return {
    products,
    loading,
    error,
    reload,
    create,
    remove,
  };
}
