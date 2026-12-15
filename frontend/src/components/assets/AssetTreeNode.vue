<template>
  <div
    class="asset-node"
    :class="{ 'is-active': active }"
    role="treeitem"
    :aria-level="level"
    :aria-selected="selectedId === node.id"
    :aria-expanded="hasChildren ? expanded : undefined"
    :data-asset-id="node.id"
    :tabindex="activeId === node.id ? 0 : -1"
  >
    <div class="node-row" @click="emit('select', node)">
      <button
        v-if="hasChildren"
        type="button"
        class="expander"
        :tabindex="active ? 0 : -1"
        :aria-label="expanded ? `折叠 ${node.name}` : `展开 ${node.name}`"
        @click.stop="emit('toggle', node)"
      >
        <IndustrialIcon
          name="chevron-right"
          :size="14"
          :class="{ rotated: expanded }"
        />
      </button>
      <span v-else class="expander-spacer" aria-hidden="true" />

      <IndustrialIcon name="asset" :size="15" class="node-icon" />
      <span class="node-name" :title="node.name">{{ node.name }}</span>
      <code class="node-code mono" :title="node.code">{{ node.code }}</code>

      <el-dropdown
        v-if="!readonly"
        trigger="click"
        :persistent="false"
        @command="onCommand"
        @visible-change="onDropdownVisible"
      >
        <button
          type="button"
          class="node-more"
          :tabindex="active ? 0 : -1"
          :aria-label="`更多操作：${node.name}`"
          @click.stop
        >
          ⋯
        </button>
        <template #dropdown>
          <el-dropdown-menu>
            <el-dropdown-item command="add-child">添加子资产</el-dropdown-item>
            <el-dropdown-item command="rename">重命名</el-dropdown-item>
            <el-dropdown-item command="move">移动</el-dropdown-item>
            <el-dropdown-item command="delete" divided>删除</el-dropdown-item>
          </el-dropdown-menu>
        </template>
      </el-dropdown>
    </div>

    <div v-if="hasChildren && expanded" class="node-children" role="group">
      <AssetTreeNode
        v-for="child in node.children"
        :key="child.id"
        :node="child"
        :level="level + 1"
        :selected-id="selectedId"
        :active-id="activeId"
        :expanded-ids="expandedIds"
        :active="activeId === child.id || selectedId === child.id"
        :readonly="readonly"
        @select="emit('select', $event)"
        @toggle="emit('toggle', $event)"
        @add-child="emit('add-child', $event)"
        @rename="emit('rename', $event)"
        @move="emit('move', $event)"
        @delete="emit('delete', $event)"
      />
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import IndustrialIcon from "../icons/IndustrialIcon.vue";
import type { Asset } from "../../api/d3";

const props = defineProps<{
  node: Asset;
  level: number;
  selectedId: number | null;
  activeId: number | null;
  expandedIds: number[];
  active: boolean;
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

const hasChildren = computed(() => (props.node.children?.length ?? 0) > 0);

const expanded = computed(
  () => hasChildren.value && props.expandedIds.includes(props.node.id),
);

let pendingCommand = "";

function onCommand(command: string): void {
  pendingCommand = command;
}

/**
 * Open the dialog only once the menu has closed and focus is back on the
 * trigger. Otherwise the dialog's focus-restore target is a menu item that
 * disappears with the menu, and closing the dialog drops focus to the body.
 */
function onDropdownVisible(visible: boolean): void {
  if (visible || !pendingCommand) return;
  const command = pendingCommand;
  pendingCommand = "";
  window.setTimeout(() => {
    if (command === "add-child") emit("add-child", props.node);
    else if (command === "rename") emit("rename", props.node);
    else if (command === "move") emit("move", props.node);
    else if (command === "delete") emit("delete", props.node);
  }, 0);
}
</script>

<style scoped>
.asset-node {
  min-width: 0;
}

.asset-node:focus {
  outline: none;
}

.asset-node:focus-visible > .node-row {
  outline: 2px solid var(--blue);
  outline-offset: -2px;
}

.node-row {
  display: flex;
  min-width: 0;
  min-height: 32px;
  align-items: center;
  gap: 6px;
  padding: 2px 6px;
  border-radius: 8px;
  cursor: pointer;
}

.node-row:hover {
  background: color-mix(in srgb, var(--blue) 5%, transparent);
}

.asset-node[aria-selected="true"] > .node-row {
  background: color-mix(in srgb, var(--blue) 9%, var(--card));
}

.asset-node[aria-selected="true"] > .node-row .node-name {
  color: var(--blue);
}

.expander {
  display: grid;
  width: 20px;
  height: 20px;
  flex: none;
  padding: 0;
  place-items: center;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: var(--muted);
}

.expander:hover {
  background: color-mix(in srgb, var(--muted) 12%, transparent);
  color: var(--ink);
}

.expander svg {
  transition: transform 0.15s ease;
}

.expander .rotated {
  transform: rotate(90deg);
}

.expander-spacer {
  width: 20px;
  flex: none;
}

.node-icon {
  flex: none;
  color: var(--sky);
}

/* The name is the row: it takes every spare pixel and always wins the
   ellipsis fight against the code, which is secondary metadata. */
.node-name {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  color: var(--ink);
  font-size: 12px;
  font-weight: 550;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.node-code {
  flex: 0 1 auto;
  max-width: 45%;
  min-width: 0;
  overflow: hidden;
  color: var(--muted);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.node-more {
  display: grid;
  width: 24px;
  height: 24px;
  flex: none;
  padding: 0;
  place-items: center;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: var(--muted);
  font-size: 14px;
  line-height: 1;
  opacity: 0;
}

.node-row:hover .node-more,
.asset-node:focus-within > .node-row .node-more,
.asset-node[aria-selected="true"] > .node-row .node-more {
  opacity: 1;
}

.node-more:hover {
  background: color-mix(in srgb, var(--blue) 8%, transparent);
  color: var(--blue);
}

.node-children {
  margin-left: 12px;
  padding-left: 4px;
  border-left: 1px dashed var(--line);
}

.mono {
  font-family: var(--font-mono);
}

@media (prefers-reduced-motion: reduce) {
  .expander svg {
    transition: none;
  }
}
</style>
