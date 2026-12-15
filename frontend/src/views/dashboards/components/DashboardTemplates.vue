<template>
  <section class="tpl-card" data-testid="dashboard-templates">
    <div class="tpl-head">
      <strong>从模板开始</strong>
      <span>选一个常用布局，会一次性放好组件，之后照常拖拽调整</span>
    </div>
    <div class="tpl-grid">
      <button
        v-for="template in TEMPLATES"
        :key="template.key"
        type="button"
        class="tpl-option"
        :data-testid="`dashboard-template-${template.key}`"
        @click="emit('apply', template.types)"
      >
        <strong>{{ template.name }}</strong>
        <span>{{ template.hint }}</span>
      </button>
    </div>
    <p class="tpl-foot">也可以从左侧组件库逐个添加，或直接拖拽空白区域。</p>
  </section>
</template>

<script setup lang="ts">
import type { WidgetType } from "../types";

const emit = defineEmits<{ (event: "apply", types: WidgetType[]): void }>();

const TEMPLATES: Array<{
  key: string;
  name: string;
  hint: string;
  types: WidgetType[];
}> = [
  {
    key: "monitor",
    name: "设备监控",
    hint: "数值卡 + 趋势 + 仪表 + 告警列表",
    types: ["stat", "timeseries", "gauge", "alarm-list"],
  },
  {
    key: "line",
    name: "产线概览",
    hint: "罐 + 泵 + 状态灯 + 告警列表",
    types: ["tank", "pump", "status", "alarm-list"],
  },
  {
    key: "alarms",
    name: "报警看板",
    hint: "告警列表 + 统计 + 明细表",
    types: ["alarm-list", "stat", "table"],
  },
];
</script>

<style scoped>
.tpl-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-bottom: 12px;
  padding: 14px 16px;
  border: 1px dashed color-mix(in srgb, var(--blue) 35%, var(--line));
  border-radius: var(--radius);
  background: color-mix(in srgb, var(--blue) 3%, var(--card));
}

.tpl-head {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 8px;
}

.tpl-head strong {
  color: var(--ink);
  font-size: var(--text-md);
}

.tpl-head span {
  color: var(--muted);
  font-size: var(--text-xs);
}

.tpl-grid {
  display: grid;
  gap: 8px;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
}

.tpl-option {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 10px 12px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--card);
  text-align: left;
}

.tpl-option:hover {
  border-color: color-mix(in srgb, var(--blue) 45%, var(--line));
  background: color-mix(in srgb, var(--blue) 5%, var(--card));
}

.tpl-option strong {
  color: var(--ink);
  font-size: var(--text-sm);
}

.tpl-option span {
  color: var(--muted);
  font-size: var(--text-xs);
}

.tpl-foot {
  margin: 0;
  color: var(--muted);
  font-size: var(--text-xs);
}
</style>
