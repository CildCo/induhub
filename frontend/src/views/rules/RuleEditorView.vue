<template>
  <div class="rule-editor-page">
    <p v-if="loading" class="state" role="status">正在加载规则…</p>
    <p v-else-if="error" class="state is-error" role="alert">
      {{ error }}
      <RouterLink class="back-link" to="/rules">返回规则列表</RouterLink>
    </p>
    <RuleBuilderDialog
      v-else
      inline
      :open="true"
      :rule="rule"
      :channels="channels"
      :groups="groups"
      :channels-error="channelsError"
      @update:open="onOpenChange"
      @saved="onSaved"
    />
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";
import { deviceGroupsApi, type DeviceGroup } from "../../api/d3";
import {
  channelsApi,
  rulesApi,
  type Channel,
  type Rule,
} from "../../api/rules";
import { errorMessage, isAbortError } from "../../api/errors";
import RuleBuilderDialog from "./RuleBuilderDialog.vue";

const route = useRoute();
const router = useRouter();

const rule = ref<Rule | null>(null);
const channels = ref<Channel[]>([]);
const groups = ref<DeviceGroup[]>([]);
const channelsError = ref("");
const loading = ref(true);
const error = ref("");

function onOpenChange(open: boolean): void {
  if (!open) void router.push("/rules");
}

function onSaved(saved: Rule): void {
  rule.value = saved;
  void router.push("/rules");
}

async function load(): Promise<void> {
  const idText = route.params.id;
  const id = typeof idText === "string" ? Number(idText) : null;
  loading.value = true;
  error.value = "";
  try {
    const [channelPage, groupList] = await Promise.all([
      channelsApi.list({ page: 1, limit: 200 }).catch((reason: unknown) => {
        channelsError.value = `渠道加载失败：${errorMessage(reason)}`;
        return { items: [] as Channel[] };
      }),
      deviceGroupsApi.list().catch(() => [] as DeviceGroup[]),
    ]);
    channels.value = channelPage.items;
    groups.value = groupList;
    if (id !== null && Number.isInteger(id) && id > 0) {
      rule.value = await rulesApi.get(id);
    }
  } catch (reason) {
    if (isAbortError(reason)) return;
    error.value = `规则加载失败：${errorMessage(reason)}`;
  } finally {
    loading.value = false;
  }
}

onMounted(load);
</script>

<style scoped>
.rule-editor-page {
  min-height: 100%;
  background: var(--bg);
}

.state {
  margin: 0;
  padding: 24px;
  color: var(--muted);
  font-size: var(--text-base);
}

.state.is-error {
  color: var(--red);
}

.back-link {
  margin-left: 10px;
  color: var(--blue);
  font-weight: 600;
}
</style>
