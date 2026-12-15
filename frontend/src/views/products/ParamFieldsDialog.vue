<template>
  <el-dialog
    v-model="visible"
    :title="title"
    width="720px"
    class="model-dialog"
    append-to-body
    destroy-on-close
    data-testid="param-dialog"
    @open="reset"
  >
    <ParamFieldsEditor
      v-if="draft"
      :rows="draft"
      :show-required="showRequired"
    />
    <p v-if="error" class="dialog-error" role="alert">{{ error }}</p>
    <template #footer>
      <el-button @click="close">取消</el-button>
      <el-button
        type="primary"
        data-testid="param-save"
        :disabled="!draft"
        @click="save"
      >
        保存参数
      </el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import ParamFieldsEditor from "./ParamFieldsEditor.vue";
import { cloneRows, validateFieldRows, type PropertyRow } from "./modelTypes";

const props = defineProps<{
  open: boolean;
  title: string;
  rows: PropertyRow[];
  showRequired?: boolean;
}>();

const emit = defineEmits<{
  (event: "update:open", value: boolean): void;
  (event: "save", rows: PropertyRow[]): void;
}>();

const draft = ref<PropertyRow[] | null>(null);
const error = ref("");

const visible = computed({
  get: () => props.open,
  set: (value: boolean) => emit("update:open", value),
});

watch(
  () => props.open,
  (open) => {
    if (open) reset();
  },
);

function reset(): void {
  draft.value = cloneRows(props.rows ?? []);
  error.value = "";
}

function close(): void {
  visible.value = false;
}

function save(): void {
  if (!draft.value) return;
  const issues = validateFieldRows(draft.value, "参数");
  if (issues.length > 0) {
    error.value = issues[0];
    return;
  }
  emit("save", cloneRows(draft.value));
  visible.value = false;
}
</script>

<style scoped>
.dialog-error {
  margin: 10px 0 0;
  color: var(--red);
  font-size: 12px;
  line-height: 1.5;
}
</style>
