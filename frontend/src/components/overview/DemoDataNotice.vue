<template>
  <section v-if="present" class="demo-banner" data-testid="demo-data-banner">
    <span class="demo-text">
      当前包含示例数据：DEMO-001 / DEMO-002（模拟读数，不影响真实设备）。
    </span>
    <button
      type="button"
      class="demo-action"
      :disabled="clearing"
      @click="clear"
    >
      {{ clearing ? "清除中…" : "清除示例数据" }}
    </button>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from "vue";
import { ElMessage } from "element-plus";
import { demoApi } from "../../api/demo";
import { confirmDestructive } from "../common/confirmAction";

const present = ref(false);
const clearing = ref(false);

onMounted(async () => {
  try {
    present.value = (await demoApi.status()).present;
  } catch {
    present.value = false;
  }
});

async function clear(): Promise<void> {
  const confirmed = await confirmDestructive(
    "将删除示例站点、产品、设备、模拟读数和示例看板，真实数据不受影响。",
    "清除示例数据",
    { confirmButtonText: "清除", cancelButtonText: "取消" },
  );
  if (!confirmed) return;
  clearing.value = true;
  try {
    await demoApi.clear();
    ElMessage.success("示例数据已清除");
    window.location.reload();
  } catch {
    ElMessage.error("清除失败，请稍后再试");
  } finally {
    clearing.value = false;
  }
}
</script>

<style scoped>
.demo-banner {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  padding: 10px 14px;
  border: 1px solid color-mix(in srgb, var(--amber) 30%, var(--line));
  border-radius: var(--radius);
  background: color-mix(in srgb, var(--amber) 7%, var(--card));
}

.demo-text {
  min-width: 0;
  flex: 1;
  color: var(--ink);
  font-size: var(--text-sm);
}

.demo-action {
  flex: none;
  padding: 5px 12px;
  border: 1px solid color-mix(in srgb, var(--amber) 45%, var(--line));
  border-radius: var(--radius-sm);
  background: var(--card);
  color: var(--ink);
  font-size: var(--text-xs);
  font-weight: 550;
}

.demo-action:hover:not(:disabled) {
  background: color-mix(in srgb, var(--amber) 12%, var(--card));
}
</style>
