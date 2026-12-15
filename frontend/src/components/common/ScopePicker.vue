<template>
  <div class="scope-picker">
    <div class="scope-type-row">
      <label class="field-label" :for="typeId">授权范围</label>
      <select
        :id="typeId"
        class="scope-select"
        :value="modelValue.scope_type"
        :disabled="disabled"
        aria-label="授权范围类型"
        @change="onTypeChange"
      >
        <option
          v-for="option in scopeTypes"
          :key="option.value"
          :value="option.value"
        >
          {{ option.label }}
        </option>
      </select>
    </div>

    <p v-if="modelValue.scope_type === 'tenant'" class="scope-hint">
      租户级授权覆盖整个租户，不需要选择对象。
    </p>

    <template v-else-if="modelValue.scope_type === 'asset'">
      <label class="field-label" :for="assetId">资产 ID</label>
      <input
        :id="assetId"
        class="scope-input mono"
        :value="modelValue.scope_id ?? ''"
        type="number"
        min="1"
        step="1"
        inputmode="numeric"
        placeholder="资产 ID"
        required
        aria-required="true"
        :disabled="disabled"
        aria-describedby="scope-asset-hint"
        @input="onAssetIdInput"
      />
      <p id="scope-asset-hint" class="scope-hint">
        必填，ID 见资产详情。
      </p>
    </template>

    <template v-else>
      <label class="field-label" :for="objectId">授权对象</label>

      <p
        v-if="loadingType === modelValue.scope_type"
        class="scope-status"
        role="status"
      >
        正在加载对象…
      </p>

      <div v-else-if="optionsError" class="scope-error" role="alert">
        <span>{{ optionsError }}</span>
        <button type="button" class="retry" @click="retry">重试</button>
      </div>

      <p v-else-if="currentOptionsEmpty" class="scope-hint" role="status">
        {{ emptyText }}
      </p>

      <select
        v-else
        :id="objectId"
        class="scope-select"
        :value="modelValue.scope_id ?? ''"
        :disabled="disabled"
        @change="onObjectChange"
      >
        <option value="">请选择对象</option>
        <option
          v-for="option in currentOptions"
          :key="option.id"
          :value="option.id"
        >
          {{ option.label }}
        </option>
      </select>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, useId, watch } from "vue";
import { deviceGroupsApi, sitesApi } from "../../api/d3";
import type {
  DeviceGroup,
  PermissionScope,
  ScopeValue,
  Site,
} from "../../api/d3";
import { devicesApi } from "../../api/d2";
import type { Device } from "../../api/d2";
import { errorMessage, isAbortError } from "../../api/errors";

/**
 * Scope binding picker shared by role assignment and similar forms.
 *
 * Tenant scope has no object; site/device-group/device options are loaded
 * lazily the first time that scope type is selected; asset scope is a plain
 * numeric id because the backend exposes no asset lookup list.
 */
const props = withDefaults(
  defineProps<{
    modelValue: ScopeValue;
    disabled?: boolean;
  }>(),
  { disabled: false },
);

const emit = defineEmits<{
  (event: "update:modelValue", value: ScopeValue): void;
}>();

const scopeTypes: { value: PermissionScope; label: string }[] = [
  { value: "tenant", label: "租户" },
  { value: "site", label: "站点" },
  { value: "asset", label: "资产" },
  { value: "device", label: "设备" },
  { value: "device_group", label: "设备分组" },
];

const typeId = useId();
const objectId = useId();
const assetId = useId();

const sites = ref<Site[]>([]);
const deviceGroups = ref<DeviceGroup[]>([]);
const devices = ref<Device[]>([]);

const sitesLoaded = ref(false);
const groupsLoaded = ref(false);
const devicesLoaded = ref(false);

const loadingType = ref<PermissionScope | null>(null);
const optionsError = ref("");
const errorType = ref<PermissionScope | null>(null);

const controllers: Partial<Record<PermissionScope, AbortController>> = {};

interface ScopeOption {
  id: number;
  label: string;
}

const currentOptions = computed<ScopeOption[]>(() => {
  if (props.modelValue.scope_type === "site") {
    return sites.value.map((site) => ({
      id: site.id,
      label: `${site.code} · ${site.name}`,
    }));
  }
  if (props.modelValue.scope_type === "device_group") {
    return deviceGroups.value.map((group) => ({
      id: group.id,
      label: `${group.code} · ${group.name}`,
    }));
  }
  if (props.modelValue.scope_type === "device") {
    return devices.value.map((device) => ({
      id: device.id,
      label: `${device.code} · ${device.name}`,
    }));
  }
  return [];
});

const currentLoaded = computed(() => {
  if (props.modelValue.scope_type === "site") return sitesLoaded.value;
  if (props.modelValue.scope_type === "device_group") return groupsLoaded.value;
  if (props.modelValue.scope_type === "device") return devicesLoaded.value;
  return false;
});

const currentOptionsEmpty = computed(
  () => currentLoaded.value && currentOptions.value.length === 0,
);

const emptyText = computed(() => {
  if (props.modelValue.scope_type === "site") {
    return "暂无站点，请先创建站点。";
  }
  if (props.modelValue.scope_type === "device_group") {
    return "暂无设备分组，请先创建设备分组。";
  }
  return "暂无设备，请先创建设备。";
});

watch(
  () => props.modelValue.scope_type,
  (type) => {
    // A different scope type must never inherit the previous type's error.
    optionsError.value = "";
    errorType.value = null;
    void ensureOptions(type);
  },
  { immediate: true },
);

onBeforeUnmount(() => {
  Object.values(controllers).forEach((controller) => controller?.abort());
});

function isScopeType(value: string): value is PermissionScope {
  return scopeTypes.some((option) => option.value === value);
}

async function ensureOptions(
  type: PermissionScope,
  force = false,
): Promise<void> {
  // Clear the error before the cache check: a cached type must never show an
  // error left behind by another scope type.
  optionsError.value = "";
  if (type === "tenant" || type === "asset") {
    errorType.value = null;
    return;
  }

  const loaded =
    type === "site"
      ? sitesLoaded.value
      : type === "device_group"
        ? groupsLoaded.value
        : devicesLoaded.value;
  if (loaded && !force) return;

  controllers[type]?.abort();
  const controller = new AbortController();
  controllers[type] = controller;
  loadingType.value = type;
  optionsError.value = "";

  try {
    if (type === "site") {
      sites.value = await sitesApi.list(controller.signal);
      sitesLoaded.value = true;
    } else if (type === "device_group") {
      deviceGroups.value = await deviceGroupsApi.list(controller.signal);
      groupsLoaded.value = true;
    } else if (type === "device") {
      devices.value = await devicesApi.list({}, controller.signal);
      devicesLoaded.value = true;
    }
    if (errorType.value === type) errorType.value = null;
  } catch (error) {
    if (isAbortError(error)) return;
    // A stale request from a previously selected scope type must not paint an
    // error over the controls the user is looking at now.
    if (props.modelValue.scope_type === type) {
      optionsError.value = errorMessage(error);
      errorType.value = type;
      // Do not leave a stale list behind the error; retry starts clean.
      if (type === "site") {
        sites.value = [];
        sitesLoaded.value = false;
      } else if (type === "device_group") {
        deviceGroups.value = [];
        groupsLoaded.value = false;
      } else if (type === "device") {
        devices.value = [];
        devicesLoaded.value = false;
      }
    }
  } finally {
    if (loadingType.value === type) loadingType.value = null;
  }
}

function retry(): void {
  // A failed load must actually refetch, even if this type once had a cached
  // list before the failure.
  void ensureOptions(props.modelValue.scope_type, true);
}

function emitScope(scopeId: number | null): void {
  emit("update:modelValue", {
    scope_type: props.modelValue.scope_type,
    scope_id: scopeId,
  });
}

function onTypeChange(event: Event): void {
  const target = event.target;
  if (!(target instanceof HTMLSelectElement)) return;
  if (!isScopeType(target.value)) return;
  emit("update:modelValue", {
    scope_type: target.value,
    scope_id: null,
  });
}

function onObjectChange(event: Event): void {
  const target = event.target;
  if (!(target instanceof HTMLSelectElement)) return;
  if (target.value === "") {
    emitScope(null);
    return;
  }
  const value = Number(target.value);
  if (!Number.isFinite(value)) return;
  emitScope(value);
}

function onAssetIdInput(event: Event): void {
  const target = event.target;
  if (!(target instanceof HTMLInputElement)) return;
  const value = target.value.trim();
  if (value === "") {
    emitScope(null);
    return;
  }
  const parsed = Number(value);
  if (!Number.isFinite(parsed) || parsed <= 0) return;
  emitScope(Math.trunc(parsed));
}
</script>

<style scoped>
.scope-picker {
  display: grid;
  gap: var(--space-2);
  min-width: 0;
}

.scope-type-row {
  display: grid;
  gap: var(--space-1);
}

.field-label {
  margin: 0;
  color: var(--ink);
  font-size: 12px;
  font-weight: 600;
}

.scope-select,
.scope-input {
  width: 100%;
  padding: 7px 10px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--card);
  color: var(--ink);
  font-size: 12px;
}

.scope-select:disabled,
.scope-input:disabled {
  cursor: not-allowed;
  opacity: 0.65;
}

.scope-input:focus-visible,
.scope-select:focus-visible {
  outline: 2px solid var(--blue);
  outline-offset: 1px;
}

.scope-hint {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.5;
}

.scope-status {
  margin: 0;
  color: var(--muted);
  font-size: 12px;
}

.scope-error {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  color: var(--red);
  font-size: 12px;
}

.retry {
  padding: 3px 10px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--card);
  color: var(--ink);
  font-size: 12px;
}

.retry:hover {
  border-color: color-mix(in srgb, var(--blue) 30%, var(--line));
  color: var(--blue);
}

.mono {
  font-family: var(--font-mono);
}
</style>
