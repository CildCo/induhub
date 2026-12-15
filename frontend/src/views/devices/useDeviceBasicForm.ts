import { reactive, ref } from "vue";
import type { DeviceCreateBody } from "../../api/d2";

/**
 * Basic device fields shared by the fast-create dialog and the onboarding
 * wizard. Validation messages and payload shape live here so the two entry
 * points cannot drift apart.
 */
export interface DeviceFormState {
  code: string;
  name: string;
  productId: number | null;
  siteId: number;
  assetId: number | null;
}

export type DeviceBasicErrorField = "code" | "name" | "product";

export function useDeviceBasicForm() {
  const form = reactive<DeviceFormState>({
    code: "",
    name: "",
    productId: null,
    siteId: 0,
    assetId: null,
  });

  const codeError = ref("");
  const nameError = ref("");
  const productError = ref("");

  function clearError(field: DeviceBasicErrorField): void {
    if (field === "code") codeError.value = "";
    else if (field === "name") nameError.value = "";
    else productError.value = "";
  }

  function validate(): boolean {
    codeError.value = form.code.trim() ? "" : "请输入编码";
    nameError.value = form.name.trim() ? "" : "请输入名称";
    productError.value = form.productId === null ? "请选择产品" : "";
    return !codeError.value && !nameError.value && !productError.value;
  }

  function buildBody(): DeviceCreateBody | null {
    const productId = form.productId;
    if (productId === null) return null;
    return {
      code: form.code.trim(),
      name: form.name.trim(),
      product_id: productId,
      site_id: form.siteId === 0 ? null : form.siteId,
      asset_id: form.assetId ?? null,
    };
  }

  function reset(): void {
    form.code = "";
    form.name = "";
    form.productId = null;
    form.siteId = 0;
    form.assetId = null;
    codeError.value = "";
    nameError.value = "";
    productError.value = "";
  }

  return {
    form,
    codeError,
    nameError,
    productError,
    clearError,
    validate,
    buildBody,
    reset,
  };
}
