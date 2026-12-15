import { computed, ref, watch, type Ref } from "vue";

/**
 * Page a client-side list. Pages hide themselves when everything fits, so a
 * short list behaves exactly like an unpaged one.
 */
export function useClientPager<T>(items: Ref<T[]>, size = 25) {
  const page = ref(1);
  const pageSize = ref(size);
  const pageCount = computed(() =>
    Math.max(1, Math.ceil(items.value.length / pageSize.value)),
  );
  const paged = computed(() => {
    const start = (page.value - 1) * pageSize.value;
    return items.value.slice(start, start + pageSize.value);
  });

  watch([items, pageSize], () => {
    if (page.value > pageCount.value) page.value = pageCount.value;
  });

  function setPage(value: number) {
    page.value = value;
  }

  function setPageSize(value: number) {
    pageSize.value = value;
    page.value = 1;
  }

  return { page, pageSize, pageCount, paged, setPage, setPageSize };
}
