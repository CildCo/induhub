<template>
  <section class="surface product-overview" data-testid="product-overview">
    <header class="section-head">
      <h2>产品概览</h2>
      <button
        v-if="auth.can('product.product.write')"
        type="button"
        class="edit-button"
        @click="openEdit"
      >
        编辑
      </button>
    </header>

    <dl class="identity">
      <div class="identity-row">
        <dt>编码</dt>
        <dd class="mono">{{ product.code }}</dd>
      </div>
      <div class="identity-row">
        <dt>名称</dt>
        <dd>{{ product.name }}</dd>
      </div>
      <div class="identity-row">
        <dt>分类</dt>
        <dd>{{ product.category || "未分类" }}</dd>
      </div>
      <div class="identity-row">
        <dt>自动激活</dt>
        <dd>
          <StatusText
            :label="product.auto_activate ? '开启' : '关闭'"
            :tone="product.auto_activate ? 'online' : 'neutral'"
          />
        </dd>
      </div>
      <div class="identity-row">
        <dt>当前模型版本</dt>
        <dd
          class="mono"
          :title="versionTitle"
        >
          {{ versionLabel }}
        </dd>
      </div>
    </dl>

    <el-dialog
      v-model="dialogOpen"
      title="编辑产品"
      width="560px"
      append-to-body
      :close-on-click-modal="!saving"
      @open="emit('reset')"
      @closed="emit('reset')"
    >
      <el-form label-width="96px" @submit.prevent>
        <el-form-item label="名称" :error="nameError">
          <el-input
            v-model="form.name"
            placeholder="名称"
            @input="nameError = ''"
          />
        </el-form-item>
        <el-form-item label="分类">
          <el-input v-model="form.category" placeholder="分类（可选）" />
        </el-form-item>
        <el-form-item label="自动激活">
          <div class="switch-field">
            <el-switch v-model="form.auto_activate" />
            <span class="switch-hint">
              {{ form.auto_activate ? "设备注册后立即激活" : "设备注册后保持待激活" }}
            </span>
          </div>
        </el-form-item>
        <el-form-item label="Profile">
          <JsonEditor
            v-model="profileText"
            label="Profile（JSON 对象）"
            :rows="7"
            :invalid="Boolean(profileError)"
            @parse-error="onProfileParseError"
          />
        </el-form-item>
      </el-form>
      <p v-if="profileError" class="dialog-error" role="alert">
        {{ profileError }}
      </p>
      <p v-if="saveError" class="dialog-error" role="alert">{{ saveError }}</p>
      <template #footer>
        <el-button :disabled="saving" @click="dialogOpen = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>
  </section>
</template>

<script setup lang="ts">
import { computed, reactive, ref } from "vue";
import StatusText from "../../components/common/StatusText.vue";
import JsonEditor from "../../components/common/JsonEditor.vue";
import { useAuthStore } from "../../stores/auth";
import type { Product, ProductUpdateBody } from "../../api/d2";

const props = withDefaults(
  defineProps<{
    product: Product;
    /** Version number matching `current_model_version_id`, when loaded. */
    currentVersion?: number | null;
    saving?: boolean;
    saveError?: string;
  }>(),
  { currentVersion: null, saving: false, saveError: "" },
);

const emit = defineEmits<{
  (event: "edit", payload: ProductUpdateBody): void;
  (event: "reset"): void;
}>();

const dialogOpen = ref(false);
const nameError = ref("");
const profileError = ref("");
const profileText = ref("{}");
const auth = useAuthStore();
const form = reactive({
  name: "",
  category: "",
  auto_activate: true,
});

const versionLabel = computed(() => {
  if (props.currentVersion !== null && props.currentVersion !== undefined) {
    return `v${props.currentVersion}`;
  }
  return props.product.current_model_version_id === null ? "未发布" : "已发布";
});

const versionTitle = computed(() => {
  // Only claim the number is unknown when a published version id exists but
  // the versions list has not reported its number.
  return props.currentVersion === null &&
    props.product.current_model_version_id !== null
    ? "版本列表未返回版本号"
    : undefined;
});

function openEdit(): void {
  form.name = props.product.name;
  form.category = props.product.category ?? "";
  form.auto_activate = props.product.auto_activate;
  profileText.value = JSON.stringify(props.product.profile ?? {}, null, 2);
  nameError.value = "";
  profileError.value = "";
  dialogOpen.value = true;
}

function closeEdit(): void {
  dialogOpen.value = false;
}

function onProfileParseError(message: string): void {
  // JsonEditor reports syntax problems as the user types; only show them once
  // the field was explicitly submitted.
  if (!message) profileError.value = "";
}

function save(): void {
  if (props.saving) return;

  nameError.value = form.name.trim() ? "" : "请输入名称";

  let profile: Record<string, unknown>;
  try {
    const parsed: unknown = JSON.parse(profileText.value);
    if (
      parsed === null ||
      typeof parsed !== "object" ||
      Array.isArray(parsed)
    ) {
      throw new Error("Profile 必须是 JSON 对象");
    }
    profile = parsed as Record<string, unknown>;
  } catch (reason) {
    const detail =
      reason instanceof Error ? reason.message : "无法解析 Profile";
    profileError.value = detail.startsWith("Profile")
      ? detail
      : `JSON 语法错误：${detail}`;
    return;
  }

  profileError.value = "";
  if (nameError.value) return;

  emit("edit", {
    name: form.name.trim(),
    category: form.category.trim() || null,
    profile,
    auto_activate: form.auto_activate,
  });
}

defineExpose({ closeEdit });
</script>

<style scoped>
.product-overview {
  padding: 14px;
}

.section-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 12px;
}

.section-head h2 {
  margin: 0;
  color: var(--ink);
  font-size: var(--text-base);
  font-weight: 650;
}

.identity {
  display: grid;
  gap: 0;
  margin: 0;
}

.identity-row {
  display: grid;
  grid-template-columns: minmax(80px, 104px) minmax(0, 1fr);
  align-items: baseline;
  gap: 12px;
  padding: 8px 0;
  border-bottom: 1px solid var(--line-soft);
}

.identity-row:last-child {
  border-bottom: 0;
}

.identity-row dt {
  color: var(--muted);
  font-size: 12px;
}

.identity-row dd {
  min-width: 0;
  margin: 0;
  color: var(--ink);
  font-size: 13px;
  overflow-wrap: anywhere;
}

.edit-button {
  padding: 5px 12px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--card);
  color: var(--ink);
  font-size: 12px;
  font-weight: 600;
}

.edit-button:hover {
  border-color: color-mix(in srgb, var(--blue) 30%, var(--line));
  color: var(--blue);
}

.switch-field {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

.switch-hint {
  color: var(--muted);
  font-size: 12px;
}

.dialog-error {
  margin: 0 0 12px;
  padding: 8px 11px;
  border: 1px solid color-mix(in srgb, var(--red) 26%, var(--line));
  border-radius: 8px;
  background: color-mix(in srgb, var(--red) 6%, var(--card));
  color: var(--red);
  font-size: 12px;
  line-height: 1.5;
}

@media (max-width: 760px) {
  .identity-row {
    grid-template-columns: minmax(0, 1fr);
    gap: 2px;
  }
}
</style>
