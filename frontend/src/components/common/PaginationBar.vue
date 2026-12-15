<template>
  <nav class="pagination-bar" aria-label="分页">
    <p v-if="!hideSummary" class="summary" aria-live="polite">
      {{ summaryText }}
    </p>
    <div v-if="totalPages > 1" class="controls">
      <label class="page-size">
        <span class="page-size-label">每页</span>
        <select
          :value="pageSize"
          aria-label="每页条数"
          @change="onPageSizeChange"
        >
          <option v-for="size in pageSizes" :key="size" :value="size">
            {{ size }}
          </option>
        </select>
        <span class="page-size-label">条</span>
      </label>

      <div class="page-links">
        <button
          type="button"
          class="page-button"
          :disabled="!canPrevious"
          aria-label="上一页"
          @click="goTo(page - 1)"
        >
          上一页
        </button>
        <template v-if="totalPages > 1">
          <template v-for="(item, index) in pageItems" :key="`${item}-${index}`">
            <span v-if="item === '...'" class="ellipsis" aria-hidden="true">
              …
            </span>
            <button
              v-else
              type="button"
              class="page-number"
              :class="{ 'is-current': item === page }"
              :aria-current="item === page ? 'page' : undefined"
              :aria-label="`第 ${item} 页`"
              @click="goTo(Number(item))"
            >
              {{ item }}
            </button>
          </template>
        </template>
        <button
          type="button"
          class="page-button"
          :disabled="!canNext"
          aria-label="下一页"
          @click="goTo(page + 1)"
        >
          下一页
        </button>
      </div>
    </div>
  </nav>
</template>

<script setup lang="ts">
import { computed } from "vue";

const props = withDefaults(
  defineProps<{
    page: number;
    pageSize: number;
    total: number;
    pageSizes?: readonly number[];
    hideSummary?: boolean;
    unit?: string;
  }>(),
  { pageSizes: () => [20, 50, 100, 200], hideSummary: false, unit: "条" },
);

const emit = defineEmits<{
  (event: "update:page", value: number): void;
  (event: "update:pageSize", value: number): void;
}>();

const totalPages = computed(() =>
  Math.max(1, Math.ceil(props.total / Math.max(1, props.pageSize))),
);

const canPrevious = computed(() => props.total > 0 && props.page > 1);

const canNext = computed(
  () => props.total > 0 && props.page < totalPages.value,
);

const summaryText = computed(() => {
  const pages =
    totalPages.value > 1 ? `第 ${props.page} / ${totalPages.value} 页 · ` : "";
  return `${pages}共 ${props.total} ${props.unit}`;
});

/** Show at most seven page buttons, with gaps collapsed into an ellipsis. */
const pageItems = computed<Array<number | "...">>(() => {
  const total = totalPages.value;
  const current = props.page;
  if (total <= 7) {
    return Array.from({ length: total }, (_, index) => index + 1);
  }
  const items: Array<number | "..."> = [1];
  const start = Math.max(2, current - 1);
  const end = Math.min(total - 1, current + 1);
  if (start > 2) items.push("...");
  for (let index = start; index <= end; index += 1) items.push(index);
  if (end < total - 1) items.push("...");
  items.push(total);
  return items;
});

function goTo(page: number): void {
  if (page < 1 || page > totalPages.value || page === props.page) return;
  emit("update:page", page);
}

function onPageSizeChange(event: Event): void {
  const target = event.target;
  if (!(target instanceof HTMLSelectElement)) return;
  const value = Number(target.value);
  if (!props.pageSizes.includes(value)) return;
  if (value === props.pageSize) return;
  emit("update:pageSize", value);
  // A larger page size can leave the current page past the end; resetting to
  // the first page keeps the request honest without guessing the new total.
  if (props.page !== 1) emit("update:page", 1);
}
</script>

<style scoped>
.pagination-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
  padding: var(--space-3) var(--space-1);
}

.summary {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
  font-variant-numeric: var(--numeric-variant);
}

.controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
}

.page-links {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
}

.page-button {
  padding: 5px 12px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--card);
  color: var(--ink);
  font-size: 12px;
}

.page-button:hover:not(:disabled) {
  border-color: color-mix(in srgb, var(--blue) 30%, var(--line));
  color: var(--blue);
}

.page-button:disabled {
  color: var(--faint);
  cursor: not-allowed;
}

.page-number {
  min-width: 28px;
  height: 28px;
  padding: 0 6px;
  border: 1px solid transparent;
  border-radius: 7px;
  background: transparent;
  color: var(--muted);
  font-size: 12px;
  font-variant-numeric: var(--numeric-variant);
}

.page-number:hover {
  border-color: color-mix(in srgb, var(--blue) 30%, var(--line));
  color: var(--blue);
}

.page-number.is-current {
  border-color: color-mix(in srgb, var(--blue) 35%, var(--line));
  background: color-mix(in srgb, var(--blue) 7%, var(--card));
  color: var(--blue);
  font-weight: 600;
}

.ellipsis {
  min-width: 20px;
  color: var(--faint);
  font-size: 12px;
  text-align: center;
}

.page-size {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.page-size-label {
  color: var(--muted);
  font-size: 12px;
  white-space: nowrap;
}

.page-size select {
  height: 28px;
  padding: 0 6px;
  border: 1px solid var(--line);
  border-radius: 7px;
  background: var(--card);
  color: var(--ink);
  font-size: 12px;
}
</style>
