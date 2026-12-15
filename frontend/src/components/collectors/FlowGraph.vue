<template>
  <div class="flow-graph" data-testid="flow-graph">
    <div class="flow-legend">
      <span class="legend-item"><i class="dot config" />配置</span>
      <span class="legend-item"><i class="dot source" />采集</span>
      <span class="legend-item"><i class="dot transform" />转换</span>
      <span class="legend-item"><i class="dot output" />输出</span>
      <span class="legend-revision mono">修订 {{ revision || "—" }}</span>
      <div class="zoom-controls" role="group" aria-label="画布缩放">
        <button type="button" class="zoom-button" aria-label="缩小" @click="zoomOut">−</button>
        <span class="zoom-value">{{ Math.round(scale * 100) }}%</span>
        <button type="button" class="zoom-button" aria-label="放大" @click="zoomIn">+</button>
        <button type="button" class="zoom-button" @click="fit">适应</button>
      </div>
    </div>

    <div v-if="cards.length === 0" class="flow-empty">
      该采集器还没有可展示的运行节点，请先添加标签并部署。
    </div>
    <div v-else class="flow-scroll">
      <div
        class="flow-canvas-outer"
        :style="{
          width: `${canvasWidth * scale}px`,
          height: `${canvasHeight * scale}px`,
        }"
      >
      <div
        class="flow-canvas"
        :style="{
          ...canvasStyle,
          transform: `scale(${scale})`,
          transformOrigin: 'top left',
        }"
      >
      <svg class="flow-links" :width="canvasWidth" :height="canvasHeight">
        <path
          v-for="edge in edges"
          :key="edge.key"
          :d="edge.path"
          class="flow-edge"
        />
      </svg>
      <button
        v-for="card in cards"
        :key="card.node.id"
        type="button"
        class="flow-node"
        :class="[card.kind, { 'is-selected': selectedId === card.node.id }]"
        :style="{ left: `${card.x}px`, top: `${card.y}px` }"
        :data-testid="`flow-node-${card.node.id}`"
        @click="emit('select', card.node)"
      >
        <span class="node-kind">{{ kindLabel(card.kind) }}</span>
        <strong class="node-title">{{ card.title }}</strong>
        <span class="node-type mono">{{ card.node.type }}</span>
        </button>
      </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from "vue";
import type { FlowNode } from "../../api/collectors";

const props = defineProps<{
  nodes: FlowNode[];
  revision?: string;
  selectedId?: string | null;
}>();

const emit = defineEmits<{
  (event: "select", node: FlowNode): void;
}>();

type NodeKind = "config" | "source" | "transform" | "output";

interface NodeCard {
  node: FlowNode;
  kind: NodeKind;
  title: string;
  column: number;
  row: number;
  x: number;
  y: number;
}

const COLUMN_INDEX: Record<NodeKind, number> = {
  config: 0,
  source: 1,
  transform: 2,
  output: 3,
};

const CARD_W = 190;
const CARD_H = 62;
const COL_GAP = 92;
const ROW_GAP = 26;
const PAD = 22;

function classify(node: FlowNode): NodeKind {
  const type = node.type.toLowerCase();
  if (
    type.includes("modbus-client") ||
    type.includes("opcua-endpoint") ||
    type.includes("mqtt-broker") ||
    type.includes("s7 endpoint") ||
    type.includes("s7-endpoint")
  ) {
    return "config";
  }
  if (
    type.includes("modbus-read") ||
    type.includes("s7 in") ||
    type.includes("opcua-client") ||
    type.includes("http request") ||
    type.includes("mqtt in") ||
    type.includes("inject")
  ) {
    return "source";
  }
  if (
    type.includes("function") ||
    type.includes("change") ||
    type.includes("switch")
  ) {
    return "transform";
  }
  return "output";
}

function nodeTitle(node: FlowNode): string {
  const name = typeof node.name === "string" && node.name.trim();
  if (name) return name;
  const label = typeof node.label === "string" && node.label.trim();
  if (label) return label;
  if (typeof node.address === "string" && node.address.trim()) {
    return `读取 ${node.address}`;
  }
  if (typeof node.topic === "string" && node.topic.trim()) {
    return `主题 ${node.topic}`;
  }
  return node.type;
}

const cards = computed<NodeCard[]>(() => {
  const bucket: Record<NodeKind, FlowNode[]> = {
    config: [],
    source: [],
    transform: [],
    output: [],
  };
  for (const node of props.nodes) {
    if (node.type === "tab" || node.type === "debug") continue;
    bucket[classify(node)].push(node);
  }
  const result: NodeCard[] = [];
  for (const kind of Object.keys(bucket) as NodeKind[]) {
    bucket[kind].forEach((node, row) => {
      const column = COLUMN_INDEX[kind];
      result.push({
        node,
        kind,
        title: nodeTitle(node),
        column,
        row,
        x: PAD + column * (CARD_W + COL_GAP),
        y: PAD + row * (CARD_H + ROW_GAP),
      });
    });
  }
  return result;
});

const maxRows = computed(() => {
  const counts: Record<number, number> = {};
  for (const card of cards.value) {
    counts[card.column] = Math.max(counts[card.column] ?? 0, card.row + 1);
  }
  return Math.max(1, ...Object.values(counts));
});

const canvasWidth = computed(() => PAD * 2 + 4 * CARD_W + 3 * COL_GAP);
const canvasHeight = computed(
  () => PAD * 2 + maxRows.value * CARD_H + (maxRows.value - 1) * ROW_GAP,
);

const canvasStyle = computed(() => ({
  width: `${canvasWidth.value}px`,
  height: `${canvasHeight.value}px`,
}));

interface Edge {
  key: string;
  path: string;
}

const edges = computed<Edge[]>(() => {
  const byId = new Map(cards.value.map((card) => [card.node.id, card]));
  const result: Edge[] = [];
  for (const card of cards.value) {
    const wires = card.node.wires;
    if (!Array.isArray(wires)) continue;
    for (const group of wires) {
      if (!Array.isArray(group)) continue;
      for (const targetId of group) {
        const target = byId.get(String(targetId));
        if (!target) continue;
        const x1 = card.x + CARD_W;
        const y1 = card.y + CARD_H / 2;
        const x2 = target.x;
        const y2 = target.y + CARD_H / 2;
        const mid = (x1 + x2) / 2;
        result.push({
          key: `${card.node.id}-${target.node.id}`,
          path: `M ${x1} ${y1} C ${mid} ${y1}, ${mid} ${y2}, ${x2} ${y2}`,
        });
      }
    }
  }
  return result;
});

const scale = ref(1);
const MIN_SCALE = 0.5;
const MAX_SCALE = 1.5;

function setScale(next: number): void {
  scale.value = Math.min(MAX_SCALE, Math.max(MIN_SCALE, next));
}

function zoomIn(): void {
  setScale(scale.value + 0.1);
}

function zoomOut(): void {
  setScale(scale.value - 0.1);
}

function fit(): void {
  setScale(1);
}

const KIND_LABELS: Record<NodeKind, string> = {
  config: "配置",
  source: "采集",
  transform: "转换",
  output: "输出",
};

function kindLabel(kind: NodeKind): string {
  return KIND_LABELS[kind];
}
</script>

<style scoped>
.flow-graph {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 10px;
}

.flow-legend {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  color: var(--muted);
  font-size: 12px;
}

.legend-item {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
}

.dot.config {
  background: #64748b;
}

.dot.source {
  background: #0e7490;
}

.dot.transform {
  background: #7c3aed;
}

.dot.output {
  background: #1d4ed8;
}

.legend-revision {
  margin-left: auto;
  font-size: 12px;
}

.zoom-controls {
  display: flex;
  align-items: center;
  gap: 4px;
}

.zoom-button {
  height: var(--control-sm);
  min-width: var(--control-sm);
  padding: 0 7px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--card);
  color: var(--ink);
  font: inherit;
  font-size: var(--text-xs);
}

.zoom-button:hover {
  border-color: var(--blue);
  color: var(--blue);
}

.zoom-value {
  min-width: 40px;
  color: var(--muted);
  font-size: var(--text-xs);
  text-align: center;
}

.flow-empty {
  padding: 18px;
  border: 1px dashed var(--line);
  border-radius: var(--radius);
  color: var(--muted);
  font-size: 12px;
  text-align: center;
}

.flow-scroll {
  max-width: 100%;
  overflow: auto;
  border: 1px solid var(--line-soft);
  border-radius: var(--radius);
}

.flow-canvas-outer {
  position: relative;
  min-width: 0;
}

.flow-canvas {
  position: relative;
  background:
    radial-gradient(circle at 1px 1px, var(--line-soft) 1px, transparent 0)
    0 0 / 18px 18px;
}

.flow-links {
  position: absolute;
  inset: 0;
  pointer-events: none;
}

.flow-edge {
  fill: none;
  stroke: color-mix(in srgb, var(--blue) 35%, var(--line));
  stroke-width: 1.6;
}

.flow-node {
  position: absolute;
  display: flex;
  width: 190px;
  height: 62px;
  padding: 7px 10px;
  border: 1px solid var(--line);
  border-left-width: 3px;
  border-radius: 9px;
  background: var(--card);
  box-shadow: 0 1px 2px rgba(16, 24, 40, 0.05);
  flex-direction: column;
  gap: 2px;
  text-align: left;
  cursor: pointer;
}

.flow-node.config {
  border-left-color: #64748b;
}

.flow-node.source {
  border-left-color: #0e7490;
}

.flow-node.transform {
  border-left-color: #7c3aed;
}

.flow-node.output {
  border-left-color: #1d4ed8;
}

.flow-node:hover,
.flow-node.is-selected {
  border-color: var(--blue);
  box-shadow: 0 0 0 2px color-mix(in srgb, var(--blue) 14%, transparent);
}

.node-kind {
  color: var(--muted);
  font-size: 12px;
}

.node-title {
  overflow: hidden;
  color: var(--ink);
  font-size: 12px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.node-type {
  overflow: hidden;
  color: var(--faint);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
