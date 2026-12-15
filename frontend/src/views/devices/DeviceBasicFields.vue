<template>
  <el-form label-width="88px" @submit.prevent>
    <el-form-item label="编码" :error="codeError">
      <el-input
        v-model="form.code"
        placeholder="编码"
        :data-testid="fieldTestId('code')"
        @input="$emit('clear-error', 'code')"
      />
    </el-form-item>
    <el-form-item label="名称" :error="nameError">
      <el-input
        v-model="form.name"
        placeholder="名称"
        :data-testid="fieldTestId('name')"
        @input="$emit('clear-error', 'name')"
      />
    </el-form-item>
    <el-form-item label="产品" :error="productError">
      <el-select
        v-model="form.productId"
        placeholder="选择产品"
        :disabled="products.length === 0"
        :data-testid="fieldTestId('product')"
        @change="$emit('clear-error', 'product')"
      >
        <el-option
          v-for="product in products"
          :key="product.id"
          :label="product.name"
          :value="product.id"
        />
      </el-select>
    </el-form-item>
    <p v-if="activationHint" class="product-hint">
      {{ activationHint }}
    </p>
    <p v-if="products.length === 0" class="products-empty">
      请先创建产品，再注册设备。
      <RouterLink to="/products" @click="$emit('close')">前往产品页</RouterLink>
    </p>
    <el-form-item label="站点">
      <el-select
        v-model="form.siteId"
        placeholder="选择站点（可选）"
        :disabled="sites.length === 0"
        :data-testid="fieldTestId('site')"
      >
        <el-option label="不指定" :value="0" />
        <el-option
          v-for="site in sites"
          :key="site.id"
          :label="site.name"
          :value="site.id"
        />
      </el-select>
    </el-form-item>
    <el-form-item label="资产 ID">
      <el-input-number
        v-model="form.assetId"
        :min="1"
        :controls="false"
        placeholder="资产 ID（可选）"
        :data-testid="fieldTestId('asset')"
      />
    </el-form-item>
  </el-form>
</template>

<script setup lang="ts">
import { computed } from "vue";
import type { Product, Site } from "../../api/d2";
import type {
  DeviceBasicErrorField,
  DeviceFormState,
} from "./useDeviceBasicForm";

const props = withDefaults(
  defineProps<{
    form: DeviceFormState;
    products: Product[];
    sites: Site[];
    codeError?: string;
    nameError?: string;
    productError?: string;
    /** When set, every control gets `${prefix}-<field>` as its test id. */
    testIdPrefix?: string;
  }>(),
  {
    codeError: "",
    nameError: "",
    productError: "",
    testIdPrefix: "",
  },
);

defineEmits<{
  (event: "clear-error", field: DeviceBasicErrorField): void;
  (event: "close"): void;
}>();

const selectedProduct = computed(
  () =>
    props.products.find((product) => product.id === props.form.productId) ??
    null,
);

const activationHint = computed(() => {
  const product = selectedProduct.value;
  if (!product) return "";
  return product.auto_activate
    ? "保存后设备将自动激活为在用（不可删除）"
    : "保存后设备为待激活，可删除";
});

function fieldTestId(field: string): string | undefined {
  return props.testIdPrefix ? `${props.testIdPrefix}-${field}` : undefined;
}
</script>

<style scoped>
.product-hint {
  margin: -6px 0 14px 88px;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.5;
}

.products-empty {
  margin: 0 0 12px 88px;
  color: var(--amber);
  font-size: 12px;
  line-height: 1.5;
}

.products-empty a {
  color: var(--blue);
  font-weight: 600;
}

.products-empty a:hover {
  text-decoration: underline;
}

:deep(.el-input-number) {
  width: 100%;
}
</style>
