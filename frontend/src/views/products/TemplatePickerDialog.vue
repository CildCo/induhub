<template>
  <el-dialog
    v-model="visible"
    title="套用设备类型模板"
    width="720px"
    class="model-dialog"
    append-to-body
    data-testid="template-dialog"
  >
    <p class="dialog-hint">
      选择最接近的设备类型，平台会预填属性、事件和服务；已有的同名字段不会被覆盖，之后仍可修改。
    </p>
    <div class="template-grid">
      <button
        v-for="template in THING_MODEL_TEMPLATES"
        :key="template.id"
        type="button"
        class="template-card"
        :class="{ 'is-selected': selected === template.id }"
        :data-testid="`template-card-${template.id}`"
        @click="selected = template.id"
      >
        <span class="template-name">{{ template.name }}</span>
        <span class="template-desc">{{ template.description }}</span>
        <span class="template-counts">
          {{ template.properties.length }} 属性 ·
          {{ template.events.length }} 事件 ·
          {{ template.services.length }} 服务
        </span>
      </button>
    </div>
    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button
        type="primary"
        data-testid="template-apply"
        :disabled="!current"
        @click="apply"
      >
        套用模板
      </el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed, ref } from "vue";
import {
  THING_MODEL_TEMPLATES,
  type ThingModelTemplate,
} from "./thingModelTemplates";

const props = defineProps<{ open: boolean }>();

const emit = defineEmits<{
  (event: "update:open", value: boolean): void;
  (event: "apply", template: ThingModelTemplate): void;
}>();

const selected = ref("environment");

const visible = computed({
  get: () => props.open,
  set: (value: boolean) => emit("update:open", value),
});

const current = computed(
  () => THING_MODEL_TEMPLATES.find((item) => item.id === selected.value) ?? null,
);

function apply(): void {
  if (!current.value) return;
  emit("apply", current.value);
  visible.value = false;
}
</script>

<style scoped>
.dialog-hint {
  margin: 0 0 14px;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.6;
}

.template-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.template-card {
  display: grid;
  gap: 5px;
  padding: 12px 14px;
  border: 1px solid var(--line);
  border-radius: 10px;
  background: var(--card);
  text-align: left;
}

.template-card:hover {
  border-color: color-mix(in srgb, var(--blue) 35%, var(--line));
}

.template-card.is-selected {
  border-color: var(--blue);
  box-shadow: 0 0 0 1px color-mix(in srgb, var(--blue) 45%, transparent) inset;
}

.template-name {
  color: var(--ink);
  font-size: 13px;
  font-weight: 600;
}

.template-desc {
  color: var(--muted);
  font-size: 12px;
  line-height: 1.5;
}

.template-counts {
  color: var(--faint);
  font-size: 12px;
}

@media (max-width: 720px) {
  .template-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
