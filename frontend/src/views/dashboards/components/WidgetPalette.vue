<template>
  <section class="palette" aria-label="组件库" data-testid="widget-palette">
    <header class="palette-head">
      <h2 class="palette-title">组件库</h2>
      <p class="palette-hint">按分类浏览，点击组件添加到画布首个空位</p>
    </header>

    <div class="palette-tools">
      <el-input
        v-model="query"
        clearable
        size="small"
        placeholder="搜索组件名称或说明"
        data-testid="gallery-search"
      />
      <div class="palette-filter" role="group" aria-label="组件筛选">
        <button
          type="button"
          class="filter-button"
          :class="{ 'is-active': filter === 'all' }"
          data-testid="gallery-filter-all"
          @click="filter = 'all'"
        >
          全部
        </button>
        <button
          type="button"
          class="filter-button"
          :class="{ 'is-active': filter === 'used' }"
          data-testid="gallery-filter-used"
          @click="filter = 'used'"
        >
          已用
        </button>
      </div>
    </div>

    <p
      v-if="filteredGroups.length === 0"
      class="palette-empty"
      data-testid="gallery-empty"
    >
      没有匹配的组件。
    </p>

    <div
      v-for="group in filteredGroups"
      :key="group.category"
      class="palette-group"
      data-testid="gallery-category"
      :data-category="group.category"
    >
      <h3 class="palette-group-title">{{ group.category }}</h3>
      <div class="palette-list">
        <button
          v-for="definition in group.definitions"
          :key="definition.type"
          type="button"
          class="palette-item"
          :data-testid="`palette-${definition.type}`"
          @click="emit('add', definition.type)"
        >
          <span class="palette-icon">
            <IndustrialIcon :name="definition.icon" :size="18" />
          </span>
          <span class="palette-text">
            <span class="palette-label">{{ definition.label }}</span>
            <span class="palette-description">
              {{ definition.description }}
            </span>
            <span class="palette-code mono">{{ definition.type }}</span>
          </span>
          <IndustrialIcon name="plus" :size="14" class="palette-plus" />
        </button>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, ref } from "vue";
import IndustrialIcon from "../../../components/icons/IndustrialIcon.vue";
import type { WidgetType } from "../types";
import {
  WIDGET_DEFINITIONS,
  type WidgetDefinition,
} from "../widgets/registry";

const props = withDefaults(
  defineProps<{
    /** Types currently present in the document, for the 已用 filter. */
    usedTypes?: WidgetType[];
  }>(),
  { usedTypes: () => [] },
);

const emit = defineEmits<{
  (e: "add", type: WidgetType): void;
}>();

const query = ref("");
const filter = ref<"all" | "used">("all");

const usedSet = computed(() => new Set(props.usedTypes));

interface WidgetGroup {
  category: string;
  definitions: WidgetDefinition[];
}

const filteredGroups = computed<WidgetGroup[]>(() => {
  const search = query.value.trim().toLowerCase();
  const groups = new Map<string, WidgetDefinition[]>();
  for (const definition of WIDGET_DEFINITIONS) {
    if (filter.value === "used" && !usedSet.value.has(definition.type)) {
      continue;
    }
    if (search) {
      const haystack =
        `${definition.label} ${definition.type} ${definition.category} ${definition.description}`.toLowerCase();
      if (!haystack.includes(search)) continue;
    }
    const bucket = groups.get(definition.category) ?? [];
    bucket.push(definition);
    groups.set(definition.category, bucket);
  }
  return Array.from(groups, ([category, definitions]) => ({
    category,
    definitions,
  }));
});
</script>

<style scoped>
.palette {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}

.palette-head {
  display: grid;
  gap: 2px;
}

.palette-title {
  margin: 0;
  font-size: 14px;
  font-weight: 650;
}

.palette-hint {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.4;
}

.palette-tools {
  display: grid;
  gap: 7px;
}

.palette-filter {
  display: inline-flex;
  align-self: flex-start;
  padding: 2px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: color-mix(in srgb, var(--bg) 55%, var(--card));
}

.filter-button {
  padding: 3px 10px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: var(--muted);
  font: inherit;
  font-size: 12px;
}

.filter-button.is-active {
  background: var(--card);
  color: var(--ink);
  box-shadow: 0 1px 2px rgba(17, 28, 46, 0.08);
}

.palette-empty {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
}

.palette-group {
  display: grid;
  gap: 6px;
}

.palette-group-title {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
  font-weight: 650;
  letter-spacing: 0.04em;
}

.palette-list {
  display: grid;
  gap: 6px;
}

.palette-item {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 8px 10px;
  border: 1px solid var(--line);
  border-radius: 10px;
  background: var(--card);
  text-align: left;
  transition:
    border-color 120ms ease,
    transform 120ms ease;
}

.palette-item:hover {
  border-color: color-mix(in srgb, var(--blue) 34%, var(--line));
  transform: translateX(2px);
}

.palette-icon {
  display: grid;
  width: 30px;
  height: 30px;
  flex: none;
  place-items: center;
  border-radius: 8px;
  background: color-mix(in srgb, var(--sky) 8%, var(--card));
  color: var(--sky);
}

.palette-text {
  display: grid;
  min-width: 0;
  flex: 1;
  gap: 1px;
}

.palette-label {
  color: var(--ink);
  font-size: 12px;
  font-weight: 600;
}

.palette-description {
  overflow: hidden;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.35;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.palette-code {
  overflow: hidden;
  color: var(--muted);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
  opacity: 0.75;
}

.palette-plus {
  flex: none;
  color: var(--muted);
}
</style>
