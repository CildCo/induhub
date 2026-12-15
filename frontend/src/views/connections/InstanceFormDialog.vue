<template>
  <el-dialog
    v-model="visible"
    title="新建驱动实例"
    width="560px"
    destroy-on-close
  >
    <el-form label-width="88px" @submit.prevent>
      <el-form-item label="驱动" :error="driverError">
        <el-select
          v-model="driverId"
          class="full-width"
          placeholder="选择驱动包"
          filterable
          :disabled="saving || drivers.length === 0"
          @change="driverError = ''"
        >
          <el-option
            v-for="driver in drivers"
            :key="driver.id"
            :label="`${driver.name}（${driver.code}@${driver.version}）`"
            :value="driver.id"
          />
        </el-select>
        <p v-if="drivers.length === 0" class="field-hint">
          请先注册驱动包
        </p>
      </el-form-item>
      <el-form-item label="站点" :error="siteError">
        <el-select
          v-model="siteId"
          class="full-width"
          placeholder="不指定站点（可选）"
          clearable
          :disabled="saving"
          @change="siteError = ''"
        >
          <el-option
            v-for="site in sites"
            :key="site.id"
            :label="`${site.name}（${site.code}）`"
            :value="site.id"
          />
        </el-select>
      </el-form-item>
      <el-form-item label="名称" :error="nameError">
        <el-input
          v-model="name"
          placeholder="实例名称"
          :disabled="saving"
          @input="nameError = ''"
        />
      </el-form-item>
      <el-form-item label="配置">
        <JsonEditor
          v-model="configText"
          label="config（对象）"
          :rows="8"
          :invalid="Boolean(configError)"
          :disabled="saving"
          placeholder="实例配置 JSON"
        />
        <p v-if="configError" class="field-error" role="alert">
          {{ configError }}
        </p>
      </el-form-item>
      <p v-if="formError" class="form-error" role="alert">
        {{ formError }}
      </p>
    </el-form>
    <template #footer>
      <el-button :disabled="saving" @click="visible = false">取消</el-button>
      <el-button
        type="primary"
        :loading="saving"
        :disabled="drivers.length === 0"
        @click="save"
      >
        保存
      </el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import JsonEditor from "../../components/common/JsonEditor.vue";
import type { Driver, DriverInstance, Site } from "../../api/d3";
import { driversApi } from "../../api/d3";
import {
  apiErrorDetails,
  apiErrorStatus,
  errorMessage,
} from "../../api/errors";

const props = defineProps<{
  modelValue: boolean;
  drivers: Driver[];
  sites: Site[];
}>();

const emit = defineEmits<{
  (event: "update:modelValue", value: boolean): void;
  (event: "created", instance: DriverInstance): void;
}>();

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit("update:modelValue", value),
});

const driverId = ref<number | null>(null);
const siteId = ref<number | null>(null);
const name = ref("");
const configText = ref("{}");
const saving = ref(false);
const driverError = ref("");
const siteError = ref("");
const nameError = ref("");
const configError = ref("");
const formError = ref("");

function reset(): void {
  driverId.value = props.drivers[0]?.id ?? null;
  siteId.value = null;
  name.value = "";
  configText.value = "{}";
  driverError.value = "";
  siteError.value = "";
  nameError.value = "";
  configError.value = "";
  formError.value = "";
}

watch(
  () => props.modelValue,
  (open) => {
    if (open) reset();
  },
);

// Editing the instance config must clear the previous parse/validation error.
watch(configText, () => {
  if (configError.value) configError.value = "";
  if (formError.value) formError.value = "";
});

function parseConfig(text: string): {
  value: Record<string, unknown> | null;
  error: string;
} {
  if (!text.trim()) {
    return { value: null, error: "实例配置不能为空" };
  }
  let parsed: unknown;
  try {
    parsed = JSON.parse(text);
  } catch {
    return { value: null, error: "实例配置无法解析，请修正可解析的 JSON 后再提交" };
  }
  if (
    typeof parsed !== "object" ||
    parsed === null ||
    Array.isArray(parsed)
  ) {
    return { value: null, error: "实例配置必须是 JSON 对象" };
  }
  return { value: parsed as Record<string, unknown>, error: "" };
}

async function save(): Promise<void> {
  driverError.value = "";
  siteError.value = "";
  nameError.value = "";
  configError.value = "";
  formError.value = "";

  if (driverId.value === null) {
    driverError.value = "请选择驱动";
    return;
  }
  if (!name.value.trim()) {
    nameError.value = "请输入实例名称";
    return;
  }
  const parsed = parseConfig(configText.value);
  if (!parsed.value) {
    configError.value = parsed.error;
    return;
  }

  saving.value = true;
  try {
    const instance = await driversApi.createInstance({
      driver_id: driverId.value,
      site_id: siteId.value,
      name: name.value.trim(),
      config: parsed.value,
    });
    emit("created", instance);
    visible.value = false;
  } catch (reason) {
    const status = apiErrorStatus(reason);
    const details = apiErrorDetails(reason);
    if (status === 422 && details?.field === "config") {
      configError.value = `实例配置：${errorMessage(reason)}`;
    } else if (status === 422 && details?.field === "site_id") {
      siteError.value = errorMessage(reason);
    } else if (status === 409) {
      nameError.value = errorMessage(reason);
    } else {
      formError.value = `保存失败：${errorMessage(reason)}`;
    }
  } finally {
    saving.value = false;
  }
}
</script>

<style scoped>
.full-width {
  width: 100%;
}

.field-error {
  width: 100%;
  margin: 4px 0 0;
  color: var(--red);
  font-size: 12px;
  line-height: 1.5;
}

.field-hint {
  width: 100%;
  margin: 4px 0 0;
  color: var(--muted);
  font-size: 12px;
}

.form-error {
  margin: 4px 0 0;
  color: var(--red);
  font-size: 12px;
}
</style>
