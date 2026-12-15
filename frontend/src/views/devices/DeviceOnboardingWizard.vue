<template>
  <el-dialog
    :model-value="modelValue"
    title="设备接入向导"
    width="640px"
    :close-on-click-modal="false"
    @update:model-value="onVisibility"
  >
    <div data-testid="device-onboarding-dialog">
      <el-steps :active="activeStep" finish-status="success" class="onboard-steps">
        <el-step
          v-for="step in steps"
          :key="step"
          :title="step"
        />
      </el-steps>

      <div
        v-if="activeStep === 0"
        class="step-panel"
        data-testid="device-onboard-step-basic"
      >
        <DeviceBasicFields
          :form="form"
          :products="products"
          :sites="sites"
          :code-error="codeError"
          :name-error="nameError"
          :product-error="productError"
          test-id-prefix="device-onboard"
          @clear-error="onClearError"
          @close="close"
        />
      </div>

      <div
        v-else-if="showCredentialStep && activeStep === 1"
        class="step-panel"
        data-testid="device-onboard-step-credentials"
      >
        <p class="step-note">
          凭据在最终提交后才创建，填写阶段不会请求服务器。也可以稍后在设备详情页补发。
        </p>
        <el-checkbox
          v-model="credentialEnabled"
          data-testid="device-onboard-credential-enabled"
        >
          创建默认凭据
        </el-checkbox>
        <el-form label-width="88px" class="credential-form">
          <el-form-item label="有效期（天）">
            <el-input-number
              v-model="expiryDays"
              :min="1"
              :max="3650"
              :controls="false"
              :disabled="!credentialEnabled"
              placeholder="可选，默认长期有效"
              data-testid="device-onboard-credential-expiry"
            />
          </el-form-item>
        </el-form>
      </div>

      <div
        v-else
        class="step-panel"
        data-testid="device-onboard-step-connectivity"
      >
        <template v-if="!createdDevice">
          <p class="step-note">
            确认后将创建设备。关闭向导不会创建设备，也不会签发凭据。
          </p>
          <dl class="review-list">
            <div class="review-row">
              <dt>编码</dt>
              <dd class="mono">{{ form.code.trim() || "—" }}</dd>
            </div>
            <div class="review-row">
              <dt>名称</dt>
              <dd>{{ form.name.trim() || "—" }}</dd>
            </div>
            <div class="review-row">
              <dt>产品</dt>
              <dd>{{ selectedProductName }}</dd>
            </div>
            <div class="review-row">
              <dt>站点</dt>
              <dd>{{ selectedSiteName }}</dd>
            </div>
            <div class="review-row">
              <dt>资产 ID</dt>
              <dd>{{ form.assetId ?? "—" }}</dd>
            </div>
            <div v-if="showCredentialStep" class="review-row">
              <dt>凭据</dt>
              <dd>
                {{
                  credentialEnabled
                    ? expiryDays
                      ? `创建默认凭据，${expiryDays} 天后过期`
                      : "创建默认凭据，长期有效"
                    : "暂不创建"
                }}
              </dd>
            </div>
          </dl>
          <p v-if="submitError" class="wizard-error" role="alert">
            {{ submitError }}
          </p>
        </template>

        <template v-else>
          <DeviceCredentialHandoff
            :device-code="createdDevice.code"
            :http-ingest="endpoints.httpIngest"
            :mqtt-topic="endpoints.mqttTopic"
            :secret="secret"
            :credential-error="credentialError"
            @ack="finish"
          />
          <p class="step-note">
            点击「我已保存」或下方按钮关闭向导并打开连接检查。
          </p>
        </template>
      </div>
    </div>

    <template #footer>
      <el-button @click="close">{{ createdDevice ? "关闭" : "取消" }}</el-button>
      <el-button
        v-if="!createdDevice && activeStep > 0"
        @click="goBack"
      >
        上一步
      </el-button>
      <el-button
        v-if="!createdDevice && activeStep < lastStep"
        type="primary"
        @click="goNext"
      >
        下一步
      </el-button>
      <el-button
        v-if="!createdDevice && activeStep === lastStep"
        type="primary"
        data-testid="device-onboard-submit"
        :loading="saving"
        :disabled="products.length === 0"
        @click="submit"
      >
        创建设备
      </el-button>
      <el-button
        v-if="createdDevice"
        type="primary"
        data-testid="device-onboard-open-connectivity"
        @click="finish"
      >
        打开连接检查
      </el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { apiErrorStatus, errorMessage } from "../../api/errors";
import {
  devicesApi,
  type CommissioningSummary,
  type Device,
  type DeviceCreateBody,
  type Product,
  type Site,
} from "../../api/d2";
import { useAuthStore } from "../../stores/auth";
import DeviceBasicFields from "./DeviceBasicFields.vue";
import DeviceCredentialHandoff from "./DeviceCredentialHandoff.vue";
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
  (event: "completed", device: Device): void;
}>();

const auth = useAuthStore();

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

const activeStep = ref(0);
const showCredentialStep = computed(() =>
  auth.can("device.credential.write"),
);
const steps = computed(() =>
  showCredentialStep.value
    ? ["基本信息", "凭据", "确认接入"]
    : ["基本信息", "确认接入"],
);
const lastStep = computed(() => steps.value.length - 1);

const credentialEnabled = ref(false);
const expiryDays = ref<number | null>(null);
const saving = ref(false);
const submitError = ref("");
const credentialError = ref("");
const createdDevice = ref<Device | null>(null);
const secret = ref("");
const endpoints = ref({ httpIngest: "", mqttTopic: "" });

const selectedProductName = computed(
  () =>
    props.products.find((product) => product.id === form.productId)?.name ??
    "—",
);
const selectedSiteName = computed(() => {
  if (form.siteId === 0) return "不指定";
  return props.sites.find((site) => site.id === form.siteId)?.name ?? "—";
});

watch(
  () => props.modelValue,
  (open) => {
    if (open) resetWizard();
    else secret.value = "";
  },
);

function resetWizard(): void {
  activeStep.value = 0;
  reset();
  credentialEnabled.value = false;
  expiryDays.value = null;
  submitError.value = "";
  credentialError.value = "";
  createdDevice.value = null;
  secret.value = "";
  endpoints.value = { httpIngest: "", mqttTopic: "" };
}

function onVisibility(value: boolean): void {
  if (!value) close();
}

function close(): void {
  emit("update:modelValue", false);
}

function onClearError(field: DeviceBasicErrorField): void {
  clearError(field);
}

function goNext(): void {
  if (activeStep.value === 0) {
    if (!validate()) return;
    // A user without credential permission goes straight to review; no empty
    // credential step is shown.
    activeStep.value = showCredentialStep.value ? 1 : lastStep.value;
    return;
  }
  if (activeStep.value === 1) activeStep.value = lastStep.value;
}

function goBack(): void {
  activeStep.value = Math.max(0, activeStep.value - 1);
}

function credentialExpiresAt(): string | null {
  const days = expiryDays.value;
  if (!credentialEnabled.value || days === null || days <= 0) return null;
  return new Date(Date.now() + days * 24 * 60 * 60 * 1000).toISOString();
}

async function submit(): Promise<void> {
  if (saving.value || createdDevice.value) return;
  if (!validate()) {
    activeStep.value = 0;
    return;
  }
  const body = buildBody();
  if (!body) return;

  submitError.value = "";
  credentialError.value = "";
  saving.value = true;
  try {
    const device = props.create
      ? await props.create(body)
      : await devicesApi.create(body);
    createdDevice.value = device;

    if (showCredentialStep.value && credentialEnabled.value) {
      try {
        const issued = await devicesApi.createCredential(device.id, {
          name: "default",
          expires_at: credentialExpiresAt(),
        });
        secret.value = issued.secret;
      } catch (reason) {
        // The device exists now, so keep the handoff usable and report the
        // credential failure beside it instead of retrying the whole create.
        credentialError.value = `凭据创建失败：${errorMessage(reason)}`;
      }
    }

    try {
      const summary: CommissioningSummary = await devicesApi.commissioning(
        device.id,
      );
      endpoints.value = {
        httpIngest: summary.endpoints.http_ingest,
        mqttTopic: summary.endpoints.mqtt_topic,
      };
    } catch {
      // The device and optional secret are still valid; the handoff simply
      // shows placeholders and the connectivity drawer can retry.
    }
  } catch (reason) {
    if (apiErrorStatus(reason) === 409) {
      codeError.value = errorMessage(reason);
      activeStep.value = 0;
    } else {
      submitError.value = `创建失败：${errorMessage(reason)}`;
    }
  } finally {
    saving.value = false;
  }
}

function finish(): void {
  const device = createdDevice.value;
  if (!device) return;
  // Clear the one-time secret before the parent opens the drawer.
  secret.value = "";
  emit("completed", device);
  emit("update:modelValue", false);
}
</script>

<style scoped>
.onboard-steps {
  margin-bottom: var(--space-5);
}

.step-panel {
  display: grid;
  gap: var(--space-3);
}

.step-note {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.6;
}

.credential-form {
  margin-top: var(--space-2);
}

.review-list {
  display: grid;
  gap: 0;
  margin: 0;
}

.review-row {
  display: grid;
  grid-template-columns: 100px minmax(0, 1fr);
  gap: 12px;
  align-items: center;
  padding: 8px 0;
  border-bottom: 1px solid var(--line-soft);
}

.review-row:last-child {
  border-bottom: 0;
}

.review-row dt {
  color: var(--muted);
  font-size: 12px;
}

.review-row dd {
  margin: 0;
  color: var(--ink);
  font-size: 12px;
  overflow-wrap: anywhere;
}

.wizard-error {
  margin: 0;
  padding: 8px 11px;
  border: 1px solid color-mix(in srgb, var(--red) 25%, var(--line));
  border-radius: var(--radius-sm);
  background: color-mix(in srgb, var(--red) 5%, var(--card));
  color: var(--red);
  font-size: 12px;
  line-height: 1.5;
}

.mono {
  font-family: var(--font-mono);
}
</style>
