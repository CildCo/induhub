<template>
  <div data-testid="device-tags">
    <div class="tab-sections">
      <BentoCard variant="section" title="设备标签">
        <template #actions>
          <span
            v-if="!loading && !error"
            class="count-chip"
            role="status"
            :aria-label="`标签数量 ${tags.length}`"
            data-testid="tags-count"
          >
            {{ tags.length }}
          </span>
        </template>

        <div
          v-if="loading"
          class="tags-skeleton"
          role="status"
          data-testid="tags-loading"
        >
          <span
            v-for="line in 4"
            :key="line"
            class="skeleton-bar"
            :style="{ width: ['88%', '72%', '80%', '60%'][line - 1] }"
          />
          <span class="sr-only">正在加载标签</span>
        </div>

        <div
          v-else-if="error"
          class="inline-error"
          role="alert"
          data-testid="tags-error"
        >
          <span>{{ error }}</span>
          <AppButton type="button" @click="$emit('retry')" size="md">
            重试
          </AppButton>
        </div>

        <template v-else>
          <form
            v-if="auth.can('device.tag.write')"
            class="tag-form"
            data-testid="tag-form"
            @submit.prevent="submitAdd"
          >
            <div class="form-field">
              <label class="control-label" for="tag-key">标签键</label>
              <el-input
                id="tag-key"
                v-model="form.key"
                class="tag-input mono"
                autocomplete="off"
                spellcheck="false"
                placeholder="例如 line"
                :aria-invalid="Boolean(formError)"
                :aria-describedby="formDescriptionIds"
                data-testid="tag-key"
                @input="formError = ''"
              />
            </div>
            <div class="form-field">
              <label class="control-label" for="tag-value">标签值</label>
              <el-input
                id="tag-value"
                v-model="form.value"
                class="tag-input"
                autocomplete="off"
                spellcheck="false"
                placeholder="例如 A"
                :aria-invalid="Boolean(formError)"
                :aria-describedby="formDescriptionIds"
                data-testid="tag-value"
                @input="formError = ''"
              />
            </div>
            <AppButton
              type="submit"
              data-testid="add-tag"
              :disabled="submitting || pending"
              variant="primary" size="md" class="add-button"
            >
              添加
            </AppButton>
          </form>

          <p
            v-if="auth.can('device.tag.write')"
            id="tag-form-hint"
            class="form-hint"
            data-testid="tag-form-hint"
          >
            标签键以字母开头，1–64 个字符，可包含字母、数字、下划线、点和短横线；标签值
            1–256 个字符。服务端为最终校验方。
          </p>

          <p
            v-if="formError"
            id="tag-form-error"
            class="form-error"
            role="alert"
            data-testid="tag-form-error"
          >
            {{ formError }}
          </p>

          <div v-if="actionError" class="inline-error" role="alert">
            <span>{{ actionError }}</span>
          </div>

          <p
            v-if="tags.length === 0"
            class="state-block"
            role="status"
            aria-live="polite"
            data-testid="tags-empty"
          >
            暂无标签
          </p>

          <div v-else class="table-scroll">
            <table class="data-table tag-table" data-testid="tag-table">
              <caption class="sr-only">设备标签</caption>
              <thead>
                <tr>
                  <th scope="col">键</th>
                  <th scope="col">值</th>
                  <th scope="col">创建时间</th>
                  <th scope="col">操作</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="tag in tags"
                  :key="tag.key"
                  data-testid="tag-row"
                >
                  <td class="key-cell mono" data-testid="tag-row-key">
                    {{ tag.key }}
                  </td>
                  <td class="value-cell" data-testid="tag-row-value">
                    {{ tag.value }}
                  </td>
                  <td class="muted">{{ formatReadingTime(tag.created_at) }}</td>
                  <td class="actions-cell">
                    <template v-if="auth.can('device.tag.write')">
                      <AppButton
                        type="button"
                        data-testid="edit-tag"
                        :disabled="submitting || pending"
                        @click="openEdit(tag)"
                        size="md"
                      >
                        编辑
                      </AppButton>
                      <AppButton
                        type="button"
                        data-testid="delete-tag"
                        :disabled="submitting || pending"
                        @click="confirmDelete(tag)"
                        variant="danger" size="md"
                      >
                        删除
                      </AppButton>
                    </template>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </template>
      </BentoCard>
    </div>

    <el-dialog
      v-model="editOpen"
      title="编辑标签"
      width="480px"
      :close-on-click-modal="false"
      data-testid="tag-edit-dialog"
    >
      <div class="edit-form">
        <div class="form-field">
          <span class="control-label">标签键</span>
          <p class="edit-key mono" data-testid="edit-tag-key">{{ editKey }}</p>
        </div>
        <div class="form-field">
          <label class="control-label" for="edit-tag-value">标签值</label>
          <el-input
            id="edit-tag-value"
            v-model="editValue"
            placeholder="标签值"
            data-testid="edit-tag-value"
            @input="editError = ''"
          />
        </div>
        <p v-if="editError" class="form-error" role="alert" data-testid="edit-tag-error">
          {{ editError }}
        </p>
      </div>

      <template #footer>
        <el-button :disabled="submitting" @click="editOpen = false">
          取消
        </el-button>
        <el-button
          type="primary"
          :loading="submitting"
          data-testid="save-tag-edit"
          @click="submitEdit"
        >
          保存
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { AppButton } from "../../../components/ui";
import { computed, onBeforeUnmount, reactive, ref, watch } from "vue";
import BentoCard from "../../../components/bento/BentoCard.vue";
import { confirmDestructive } from "../../../components/common/confirmAction";
import { useAuthStore } from "../../../stores/auth";
import type { Tag, TagInput } from "../../../api/d2";
import { formatReadingTime } from "../useDeviceDetail";

const props = withDefaults(
  defineProps<{
    deviceId: number;
    tags: Tag[];
    loading?: boolean;
    error?: string;
    pending?: boolean;
  }>(),
  { loading: false, error: "", pending: false },
);

const emit = defineEmits<{
  (event: "add", body: TagInput, done: (error: string) => void): void;
  (
    event: "update",
    key: string,
    value: string,
    done: (error: string) => void,
  ): void;
  (event: "remove", key: string, done: (error: string) => void): void;
  (event: "retry"): void;
}>();

const form = reactive({ key: "", value: "" });
const formError = ref("");
const actionError = ref("");
const submitting = ref(false);
const auth = useAuthStore();

const editOpen = ref(false);
const editKey = ref("");
const editValue = ref("");
const editError = ref("");

/** Both add inputs point at the shared hint plus the error when one exists. */
const formDescriptionIds = computed(() =>
  formError.value ? "tag-form-hint tag-form-error" : "tag-form-hint",
);

/** Ignore late mutation callbacks once this component no longer exists. */
let disposed = false;

watch(
  () => props.deviceId,
  () => resetLocalState(),
);

onBeforeUnmount(() => {
  disposed = true;
});

function resetLocalState(): void {
  form.key = "";
  form.value = "";
  formError.value = "";
  actionError.value = "";
  submitting.value = false;
  editOpen.value = false;
  editKey.value = "";
  editValue.value = "";
  editError.value = "";
}

/**
 * Element Plus focuses the confirm button by default; the shared helper pins
 * focus to the safe cancel action instead.
 */
function submitAdd(): void {
  if (submitting.value || props.pending) return;
  const key = form.key.trim();
  const value = form.value.trim();
  if (!key) {
    formError.value = "请输入标签键";
    return;
  }
  if (key.length > 64) {
    formError.value = "标签键不能超过 64 个字符";
    return;
  }
  if (!value) {
    formError.value = "请输入标签值";
    return;
  }
  if (value.length > 256) {
    formError.value = "标签值不能超过 256 个字符";
    return;
  }

  formError.value = "";
  actionError.value = "";
  submitting.value = true;
  // Bind this attempt to the device it was started for: a late callback after
  // a param-only navigation must not write into another device's form.
  const submitDeviceId = props.deviceId;
  emit("add", { key, value }, (error: string) => {
    if (disposed || props.deviceId !== submitDeviceId) return;
    submitting.value = false;
    if (error) {
      // The server is authoritative (e.g. a duplicate key comes back as 409).
      formError.value = error;
      return;
    }
    form.key = "";
    form.value = "";
  });
}

function openEdit(tag: Tag): void {
  if (submitting.value || props.pending) return;
  editKey.value = tag.key;
  editValue.value = tag.value;
  editError.value = "";
  actionError.value = "";
  editOpen.value = true;
}

function submitEdit(): void {
  if (submitting.value || props.pending) return;
  const value = editValue.value.trim();
  if (!value) {
    editError.value = "请输入标签值";
    return;
  }
  if (value.length > 256) {
    editError.value = "标签值不能超过 256 个字符";
    return;
  }

  const key = editKey.value;
  const editDeviceId = props.deviceId;
  editError.value = "";
  submitting.value = true;
  emit("update", key, value, (error: string) => {
    if (disposed || props.deviceId !== editDeviceId) return;
    submitting.value = false;
    if (error) {
      editError.value = error;
      return;
    }
    editOpen.value = false;
  });
}

async function confirmDelete(tag: Tag): Promise<void> {
  if (submitting.value || props.pending) return;
  const deleteDeviceId = props.deviceId;
  const confirmed = await confirmDestructive(
    `确定删除标签「${tag.key}」？删除后不可恢复。`,
    "删除标签",
    {
      confirmButtonText: "删除",
      cancelButtonText: "取消",
    },
  );
  if (!confirmed) return;
  // The confirmation is async; the device may have changed while it was open.
  if (disposed || props.deviceId !== deleteDeviceId) return;
  actionError.value = "";
  submitting.value = true;
  const key = tag.key;
  emit("remove", key, (error: string) => {
    if (disposed || props.deviceId !== deleteDeviceId) return;
    submitting.value = false;
    if (error) actionError.value = error;
  });
}
</script>

<style scoped>
.tab-sections {
  display: grid;
  gap: var(--space-4);
}

.count-chip {
  padding: 2px 8px;
  border-radius: var(--radius-sm);
  background: var(--surface-muted);
  color: var(--muted);
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  white-space: nowrap;
}

.tags-skeleton {
  display: grid;
  gap: 10px;
  padding: 4px 0;
}

.skeleton-bar {
  display: block;
  height: 14px;
  border-radius: 7px;
  background: var(--surface-muted);
}

.tag-form {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1.4fr) auto;
  gap: 10px;
  align-items: end;
}

.form-field {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 4px;
}

.control-label {
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
}

.tag-input {
  min-width: 0;
  padding: 7px 11px;
  border: 1px solid var(--line);
  border-radius: 9px;
  background: var(--card);
  color: var(--ink);
  font-size: 12px;
}

.tag-input:focus {
  border-color: color-mix(in srgb, var(--blue) 45%, var(--line));
  outline: none;
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--blue) 12%, transparent);
}

.add-button {
  padding: 8px 18px;
}

.form-hint {
  margin: 8px 0 0;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.55;
}

.form-error {
  margin: 10px 0 0;
  padding: 8px 11px;
  border: 1px solid color-mix(in srgb, var(--red) 25%, var(--line));
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--red) 5%, var(--card));
  color: var(--red);
  font-size: 12px;
  line-height: 1.5;
}

.inline-error {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-top: 12px;
  padding: 10px 12px;
  border: 1px solid color-mix(in srgb, var(--red) 25%, var(--line));
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--red) 5%, var(--card));
  color: var(--red);
  font-size: 12px;
  line-height: 1.5;
}

.state-block {
  margin: 0;
  padding: 26px 0;
  color: var(--muted);
  font-size: 12px;
  text-align: center;
}

.table-scroll {
  margin-top: 14px;
  overflow-x: auto;
}

.tag-table {
  min-width: 560px;
}

.tag-table td {
  height: auto;
  padding: 9px 14px;
  vertical-align: top;
}

.key-cell {
  color: var(--ink);
  font-weight: 600;
  white-space: nowrap;
}

.value-cell {
  color: var(--ink);
  overflow-wrap: anywhere;
}

.actions-cell {
  white-space: nowrap;
}

.edit-form {
  display: grid;
  gap: 12px;
}

.edit-key {
  margin: 0;
  padding: 7px 11px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--surface-muted);
  color: var(--ink);
  font-size: 12px;
  overflow-wrap: anywhere;
}

.mono {
  font-family: var(--font-mono);
}

.muted {
  color: var(--muted);
  white-space: nowrap;
}

.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  white-space: nowrap;
  border: 0;
  clip: rect(0 0 0 0);
  clip-path: inset(50%);
}

@media (max-width: 760px) {
  .tag-form {
    grid-template-columns: minmax(0, 1fr);
  }

  .add-button {
    width: 100%;
  }
}

.app-button + .app-button { margin-left: 6px; }
</style>
