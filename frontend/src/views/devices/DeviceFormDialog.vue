<template>
  <el-dialog
    :model-value="modelValue"
    title="注册设备"
    width="480px"
    @update:model-value="onVisibility"
  >
    <DeviceBasicFields
      :form="form"
      :products="products"
      :sites="sites"
      :code-error="codeError"
      :name-error="nameError"
      :product-error="productError"
      @clear-error="onClearError"
      @close="close"
    />

    <p v-if="submitError" class="dialog-error" role="alert">
      {{ submitError }}
    </p>

    <template #footer>
      <el-button :disabled="saving" @click="close">取消</el-button>
      <el-button
        type="primary"
        :loading="saving"
        :disabled="products.length === 0"
        @click="save"
      >
        保存
      </el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { ref, watch } from "vue";
import { apiErrorStatus, errorMessage } from "../../api/errors";
import {
  devicesApi,
  type Device,
  type DeviceCreateBody,
  type Product,
  type Site,
} from "../../api/d2";
import DeviceBasicFields from "./DeviceBasicFields.vue";
import {
  useDeviceBasicForm,
  type DeviceBasicErrorField,
} from "./useDeviceBasicForm";

const props = defineProps<{
  modelValue: boolean;
  products: Product[];
  sites: Site[];
  /** Injected by the list so there is a single create path. */
  create?: (body: DeviceCreateBody) => Promise<Device>;
}>();

const emit = defineEmits<{
  (event: "update:modelValue", value: boolean): void;
  (event: "saved", device: Device): void;
}>();

const {
  form,
  codeError,
  nameError,
  productError,
  clearError,
  validate,
  buildBody,
  reset,
} = useDeviceBasicForm();

const saving = ref(false);
const submitError = ref("");

watch(
  () => props.modelValue,
  (open) => {
    if (open) {
      reset();
      submitError.value = "";
    }
  },
);

function close(): void {
  emit("update:modelValue", false);
}

function onVisibility(value: boolean): void {
  if (!value) close();
}

function onClearError(field: DeviceBasicErrorField): void {
  clearError(field);
}

async function save(): Promise<void> {
  if (saving.value) return;
  if (!validate()) return;

  const body = buildBody();
  if (!body) return;

  submitError.value = "";
  saving.value = true;
  try {
    const device = props.create
      ? await props.create(body)
      : await devicesApi.create(body);
    emit("saved", device);
    close();
  } catch (reason) {
    // Duplicate codes come back as 409; keep the message on the code field so
    // the user sees exactly what to change.
    if (apiErrorStatus(reason) === 409) {
      codeError.value = errorMessage(reason);
    } else {
      submitError.value = `保存失败：${errorMessage(reason)}`;
    }
  } finally {
    saving.value = false;
  }
}
</script>

<style scoped>
.dialog-error {
  margin: 0 0 12px;
  padding: 8px 11px;
  border: 1px solid color-mix(in srgb, var(--red) 26%, var(--line));
  border-radius: 8px;
  background: color-mix(in srgb, var(--red) 6%, #ffffff);
  color: var(--red);
  font-size: 12px;
  line-height: 1.5;
}
</style>
