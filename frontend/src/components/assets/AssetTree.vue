<template>
  <div v-if="nodes.length === 0" class="asset-tree-empty" role="status">
    暂无资产
  </div>
  <div
    v-else
    ref="containerEl"
    class="asset-tree"
    role="tree"
    aria-label="资产树"
    @keydown="onKeydown"
    @focusin="onFocusIn"
  >
    <AssetTreeNode
      v-for="node in nodes"
      :key="node.id"
      :node="node"
      :level="1"
      :selected-id="selectedId ?? null"
      :active-id="focusedId"
      :expanded-ids="expandedIds"
      :active="focusedId === node.id || selectedId === node.id"
      :readonly="readonly"
      @select="onSelect"
      @toggle="onToggle"
      @add-child="onAddChild"
      @rename="onRename"
      @move="onMove"
      @delete="onDelete"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import AssetTreeNode from "./AssetTreeNode.vue";
import type { Asset } from "../../api/d3";

/**
 * Recursive asset tree. Selection, expansion and all mutations are emitted to
 * the parent; this component never fetches and never mutates the tree. When
 * `expandedIds` is not supplied the tree keeps its own expansion state so it
 * also works as an uncontrolled widget.
 *
 * Keyboard model (roving tabindex on the treeitem):
 *   ArrowUp / ArrowDown  move selection between visible nodes
 *   ArrowRight           expand a collapsed node, or move to its first child
 *   ArrowLeft            collapse an expanded node, or move to its parent
 *   Enter                select the focused node
 *   Space                toggle expansion (only nodes with children)
 */
const props = defineProps<{
  nodes: Asset[];
  selectedId?: number | null;
  expandedIds?: number[];
  readonly?: boolean;
}>();

const emit = defineEmits<{
  (event: "select", node: Asset): void;
  (event: "toggle", node: Asset): void;
  (event: "add-child", node: Asset): void;
  (event: "rename", node: Asset): void;
  (event: "move", node: Asset): void;
  (event: "delete", node: Asset): void;
}>();

interface FlatNode {
  node: Asset;
  level: number;
  parentId: number | null;
}

const containerEl = ref<HTMLElement | null>(null);
const internalExpanded = ref<number[]>([]);
const focusedId = ref<number | null>(props.selectedId ?? null);

const expandedIds = computed<number[]>(
  () => props.expandedIds ?? internalExpanded.value,
);

const flatNodes = computed<FlatNode[]>(() => {
  const result: FlatNode[] = [];
  const walk = (
    items: Asset[],
    level: number,
    parentId: number | null,
  ): void => {
    for (const item of items) {
      result.push({ node: item, level, parentId });
      if (item.children?.length && expandedIds.value.includes(item.id)) {
        walk(item.children, level + 1, item.id);
      }
    }
  };
  walk(props.nodes, 1, null);
  return result;
});

watch(
  () => props.selectedId,
  (id) => {
    if (id !== undefined && id !== null) focusedId.value = id;
  },
);

watch(
  flatNodes,
  (list) => {
    const stillVisible = list.some(
      (entry) => entry.node.id === focusedId.value,
    );
    if (!stillVisible) {
      focusedId.value = list[0]?.node.id ?? null;
    }
  },
  { immediate: true },
);

async function focusNode(id: number): Promise<void> {
  await nextTick();
  const element = containerEl.value?.querySelector<HTMLElement>(
    `[data-asset-id="${id}"]`,
  );
  element?.focus();
}

function selectNode(node: Asset, moveFocus = true): void {
  focusedId.value = node.id;
  emit("select", node);
  if (moveFocus) void focusNode(node.id);
}

function onSelect(node: Asset): void {
  selectNode(node);
}

function onToggle(node: Asset): void {
  if (props.expandedIds === undefined) {
    internalExpanded.value = internalExpanded.value.includes(node.id)
      ? internalExpanded.value.filter((id) => id !== node.id)
      : [...internalExpanded.value, node.id];
  }
  emit("toggle", node);
}

function onAddChild(node: Asset): void {
  emit("add-child", node);
}

function onRename(node: Asset): void {
  emit("rename", node);
}

function onMove(node: Asset): void {
  emit("move", node);
}

function onDelete(node: Asset): void {
  emit("delete", node);
}

function onFocusIn(event: FocusEvent): void {
  const target = event.target;
  if (!(target instanceof HTMLElement)) return;
  const item = target.closest<HTMLElement>('[role="treeitem"]');
  if (!item) return;
  const id = Number(item.dataset.assetId);
  if (Number.isFinite(id)) focusedId.value = id;
}

function onKeydown(event: KeyboardEvent): void {
  const target = event.target;
  if (!(target instanceof HTMLElement)) return;
  const item = target.closest<HTMLElement>('[role="treeitem"]');
  if (!item) return;
  // Only the treeitem itself participates in the tree key model. Events from
  // the expander or row-action buttons must keep their native Enter/Space
  // behavior instead of being turned into selection/toggle commands.
  if (event.target !== item) return;
  const id = Number(item.dataset.assetId);
  const index = flatNodes.value.findIndex((entry) => entry.node.id === id);
  if (index < 0) return;
  const entry = flatNodes.value[index];
  const node = entry.node;

  switch (event.key) {
    case "ArrowDown": {
      const next = flatNodes.value[index + 1];
      if (!next) return;
      event.preventDefault();
      selectNode(next.node);
      return;
    }
    case "ArrowUp": {
      const previous = flatNodes.value[index - 1];
      if (!previous) return;
      event.preventDefault();
      selectNode(previous.node);
      return;
    }
    case "ArrowRight": {
      if (!node.children?.length) return;
      event.preventDefault();
      if (!expandedIds.value.includes(node.id)) {
        onToggle(node);
      } else {
        const next = flatNodes.value[index + 1];
        if (next && next.parentId === node.id) selectNode(next.node);
      }
      return;
    }
    case "ArrowLeft": {
      if (node.children?.length && expandedIds.value.includes(node.id)) {
        event.preventDefault();
        onToggle(node);
        return;
      }
      if (entry.parentId === null) return;
      const parent = flatNodes.value.find(
        (candidate) => candidate.node.id === entry.parentId,
      );
      if (!parent) return;
      event.preventDefault();
      selectNode(parent.node);
      return;
    }
    case "Enter": {
      event.preventDefault();
      selectNode(node, false);
      return;
    }
    case " ": {
      if (!node.children?.length) return;
      event.preventDefault();
      onToggle(node);
      return;
    }
    default:
      return;
  }
}
</script>

<style scoped>
.asset-tree {
  min-width: 0;
  padding: var(--space-1);
}

.asset-tree-empty {
  display: grid;
  min-height: 96px;
  place-items: center;
  color: var(--muted);
  font-size: 12px;
}
</style>
