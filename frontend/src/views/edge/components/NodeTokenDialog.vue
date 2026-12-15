<template>
  <OneTimeSecretDialog
    :model-value="modelValue"
    :title="title"
    :secret="token"
    :warning="warning"
    @update:model-value="emit('update:modelValue', $event)"
    @closed="emit('closed')"
  />
</template>

<script setup lang="ts">
import { computed } from "vue";
import OneTimeSecretDialog from "../../../components/common/OneTimeSecretDialog.vue";

/**
 * One-time edge node token. The parent owns the token ref and clears it when
 * the dialog closes; this wrapper only adds node-specific wording.
 */
const props = withDefaults(
  defineProps<{
    modelValue: boolean;
    token: string;
    nodeCode?: string;
    action?: "created" | "rotated";
  }>(),
  { nodeCode: "", action: "created" },
);

const emit = defineEmits<{
  (event: "update:modelValue", value: boolean): void;
  (event: "closed"): void;
}>();

const title = computed(() => {
  const suffix = props.nodeCode ? ` · ${props.nodeCode}` : "";
  return props.action === "rotated"
    ? `节点令牌已轮换${suffix}`
    : `边缘节点已创建${suffix}`;
});

const warning = computed(() =>
  props.action === "rotated"
    ? "旧令牌已立即失效。新令牌仅显示一次，请立即更新边缘代理配置，关闭后无法再次查看。"
    : "节点令牌仅显示一次，请立即保存并配置到边缘代理，关闭后无法再次查看。",
);
</script>
