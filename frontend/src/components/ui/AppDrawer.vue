<template>
  <el-drawer
    v-model="visible"
    :title="title"
    :size="width"
    direction="rtl"
    destroy-on-close
    :before-close="handleBeforeClose"
  >
    <div class="drawer-body">
      <slot />
    </div>
    <template v-if="$slots.footer" #footer>
      <div class="drawer-footer">
        <slot name="footer" />
      </div>
    </template>
  </el-drawer>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { confirmDestructive } from "../common/confirmAction";

const props = withDefaults(
  defineProps<{
    modelValue: boolean;
    title: string;
    size?: "sm" | "md" | "lg";
    dirty?: boolean;
    dirtyMessage?: string;
  }>(),
  {
    size: "md",
    dirty: false,
    dirtyMessage: "有未保存的修改，确定关闭吗？",
  },
);

const emit = defineEmits<{
  (event: "update:modelValue", value: boolean): void;
}>();

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit("update:modelValue", value),
});

const width = computed(() => {
  if (props.size === "lg") return "720px";
  if (props.size === "sm") return "480px";
  return "640px";
});

async function handleBeforeClose(done: () => void): Promise<void> {
  if (!props.dirty) {
    done();
    return;
  }
  const confirmed = await confirmDestructive(
    props.dirtyMessage,
    "关闭",
    { confirmButtonText: "放弃修改", cancelButtonText: "继续编辑" },
  );
  if (confirmed) done();
}
</script>

<style scoped>
.drawer-body {
  padding: 0 2px;
}

.drawer-footer {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  padding: 12px 20px;
  border-top: 1px solid var(--line-soft);
}
</style>
