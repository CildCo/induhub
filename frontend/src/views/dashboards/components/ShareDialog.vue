<template>
  <el-dialog
    v-model="visible"
    title="分享看板"
    width="560px"
    :close-on-click-modal="false"
    data-testid="dashboard-share-dialog"
    @closed="reset"
  >
    <div class="share-body">
      <p v-if="error" class="form-error" role="alert">{{ error }}</p>
      <p class="dialog-hint">
        看板「{{ dashboardName }}」将通过只读链接对外展示。
      </p>

      <template v-if="link">
        <label class="field">
          <span class="field-label">分享链接</span>
          <div class="share-row">
            <el-input
              :model-value="link"
              readonly
              data-testid="dashboard-share-link"
            />
            <AppButton
              type="button"
              data-testid="dashboard-share-copy"
              @click="copyLink"
              variant="primary" size="md"
            >
              复制
            </AppButton>
          </div>
        </label>
        <p class="dialog-hint warning">
          警告：任何持有该链接的人都可以只读查看此看板，并且只能读取看板引用的设备数据。
        </p>
        <p v-if="copyNotice" class="copy-note" role="status">
          {{ copyNotice }}
        </p>
      </template>

      <p v-else-if="shared" class="dialog-hint">
        该看板已开启分享。为安全起见，链接仅在生成时显示一次；重新生成会使旧链接立即失效。
      </p>
      <p v-else-if="busy" class="dialog-hint" role="status">
        正在生成分享链接…
      </p>
      <p v-else class="dialog-hint">
        生成链接后即可复制发送。未分享的看板不会对外暴露。
      </p>
    </div>

    <template #footer>
      <AppButton
        v-if="shared"
        type="button"
        data-testid="dashboard-share-revoke"
        :disabled="busy"
        @click="revoke"
        variant="danger" size="md"
      >
        撤销分享
      </AppButton>
      <AppButton
        type="button"
        data-testid="dashboard-share-regenerate"
        :disabled="busy"
        @click="generate"
        size="md"
      >
        {{ shared ? "重新生成链接" : "生成链接" }}
      </AppButton>
      <el-button data-testid="dashboard-share-close" @click="visible = false">
        关闭
      </el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { AppButton } from "../../../components/ui";
import { computed, ref, watch } from "vue";
import { confirmDestructive } from "../../../components/common/confirmAction";
import { dashboardsApi } from "../../../api/dashboards";
import { errorMessage } from "../../../api/errors";

/**
 * Reusable share dialog: one place owns token generation, the absolute link,
 * copying and revocation. The parent only tracks the dashboard and its public
 * flag.
 */
const props = defineProps<{
  modelValue: boolean;
  dashboardId: number;
  dashboardName: string;
  isPublic: boolean;
}>();

const emit = defineEmits<{
  (e: "update:modelValue", value: boolean): void;
  (e: "updated", isPublic: boolean): void;
}>();

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit("update:modelValue", value),
});

const link = ref("");
const shared = ref(props.isPublic);
const busy = ref(false);
const error = ref("");
const copyNotice = ref("");

watch(
  () => props.isPublic,
  (value) => {
    shared.value = value;
  },
);

watch(
  () => props.modelValue,
  (open) => {
    if (!open) return;
    link.value = "";
    error.value = "";
    copyNotice.value = "";
    busy.value = false;
    shared.value = props.isPublic;
  },
);

async function generate(): Promise<void> {
  if (busy.value) return;
  if (!Number.isInteger(props.dashboardId) || props.dashboardId <= 0) {
    error.value = "无效的看板 ID。";
    return;
  }
  busy.value = true;
  error.value = "";
  copyNotice.value = "";
  try {
    const result = await dashboardsApi.share(props.dashboardId);
    link.value = `${window.location.origin}${result.url_path}`;
    shared.value = true;
    emit("updated", true);
  } catch (reason) {
    error.value = `生成分享链接失败：${errorMessage(reason)}`;
  } finally {
    busy.value = false;
  }
}

async function revoke(): Promise<void> {
  if (busy.value) return;
  const confirmed = await confirmDestructive(
    `撤销看板「${props.dashboardName}」的分享？已发出的链接将立即失效。`,
    "撤销分享",
    { confirmButtonText: "撤销", cancelButtonText: "取消" },
  );
  if (!confirmed) return;
  busy.value = true;
  error.value = "";
  try {
    await dashboardsApi.revoke(props.dashboardId);
    link.value = "";
    copyNotice.value = "";
    shared.value = false;
    emit("updated", false);
  } catch (reason) {
    error.value = `撤销分享失败：${errorMessage(reason)}`;
  } finally {
    busy.value = false;
  }
}

async function copyLink(): Promise<void> {
  try {
    await navigator.clipboard.writeText(link.value);
    copyNotice.value = "已复制到剪贴板";
  } catch {
    copyNotice.value = "复制失败，请手动选择链接复制";
  }
}

function reset(): void {
  link.value = "";
  error.value = "";
  copyNotice.value = "";
  busy.value = false;
  shared.value = props.isPublic;
}
</script>

<style scoped>
.share-body {
  display: grid;
  gap: 11px;
}

.field {
  display: grid;
  gap: 6px;
}

.field-label {
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
}

.dialog-hint {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.55;
}

.dialog-hint.warning {
  color: color-mix(in srgb, var(--amber) 82%, var(--ink));
}

.form-error {
  margin: 0;
  color: var(--red);
  font-size: 12px;
}

.copy-note {
  margin: 0;
  color: var(--green);
  font-size: 12px;
}

.share-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.share-row :deep(.el-input) {
  min-width: 0;
  flex: 1;
}
</style>
