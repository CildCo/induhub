<template>
  <div class="permission-picker">
    <div class="picker-head">
      <p class="field-label">权限</p>
      <span class="count-chip" data-testid="permission-count">
        已选 {{ modelValue.length }} 项
      </span>
    </div>

    <div class="groups">
      <fieldset
        v-for="group in catalog"
        :key="group.label"
        class="permission-group"
      >
        <legend>{{ group.label }}</legend>
        <div class="checkbox-grid">
          <label
            v-for="permission in group.permissions"
            :key="permission"
            class="permission-option"
          >
            <input
              type="checkbox"
              :checked="modelValue.includes(permission)"
              @change="onToggle(permission, $event)"
            />
            <code class="mono">{{ permission }}</code>
          </label>
        </div>
      </fieldset>
    </div>

    <div class="custom-section">
      <label class="field-label" :for="customId">自定义权限</label>
      <div class="custom-row">
        <input
          :id="customId"
          v-model="customInput"
          class="custom-input mono"
          type="text"
          placeholder="例如 iam.* 或 product.product.read"
          autocomplete="off"
          autocapitalize="off"
          spellcheck="false"
          @keydown.enter.prevent="addCustom"
        />
        <button type="button" class="add-button" @click="addCustom">
          添加
        </button>
      </div>
      <p v-if="customError" class="custom-error" role="alert">
        {{ customError }}
      </p>

      <div v-if="customPermissions.length" class="custom-chips">
        <span
          v-for="permission in customPermissions"
          :key="permission"
          class="custom-chip"
        >
          <code class="mono">{{ permission }}</code>
          <button
            type="button"
            class="chip-remove"
            :aria-label="`移除 ${permission}`"
            @click="removePermission(permission)"
          >
            ×
          </button>
        </span>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, useId } from "vue";

interface PermissionGroup {
  label: string;
  permissions: string[];
}

/**
 * Exact permission strings in use on the backend, grouped for the role and
 * API-key forms. Wildcards (`*`, `iam.*`) are matched server-side, so the
 * free-text add covers them without pretending the catalog is exhaustive.
 */
const catalog: PermissionGroup[] = [
  {
    label: "站点与资产",
    permissions: [
      "site.site.read",
      "site.site.write",
      "site.asset.read",
      "site.asset.write",
    ],
  },
  {
    label: "设备",
    permissions: [
      "device.device.read",
      "device.device.write",
      "device.point.read",
      "device.point.write",
      "device.telemetry.read",
      "device.event.read",
      "device.command.read",
      "device.command.write",
      "device.credential.write",
      "device.certificate.read",
      "device.certificate.write",
      "device.ota.read",
      "device.ota.write",
      "device.tag.read",
      "device.tag.write",
    ],
  },
  {
    label: "设备分组",
    permissions: ["device.group.read", "device.group.write"],
  },
  {
    label: "产品",
    permissions: ["product.product.read", "product.product.write"],
  },
  {
    label: "驱动",
    permissions: ["driver.driver.read", "driver.driver.write"],
  },
  {
    label: "边缘",
    permissions: [
      "edge.node.read",
      "edge.node.write",
      "edge.task.read",
      "edge.task.write",
    ],
  },
  {
    label: "看板",
    permissions: [
      "dashboard.dashboard.read",
      "dashboard.dashboard.write",
      "dashboard.dashboard.share",
    ],
  },
  {
    label: "报表",
    permissions: ["report.report.read", "report.report.write"],
  },
  {
    label: "审批",
    permissions: [
      "operation.approval.read",
      "operation.approval.decide",
    ],
  },
  {
    label: "身份与权限",
    permissions: [
      "iam.user.read",
      "iam.user.write",
      "iam.role.read",
      "iam.role.write",
      "iam.group.read",
      "iam.group.write",
      "iam.api_key.read",
      "iam.api_key.write",
    ],
  },
  {
    label: "规则与告警",
    permissions: [
      "rule.rule.read",
      "rule.rule.write",
      "alarm.alarm.read",
      "alarm.alarm.write",
    ],
  },
  {
    label: "通知渠道",
    permissions: [
      "notification.channel.read",
      "notification.channel.write",
    ],
  },
  {
    label: "审计与平台",
    permissions: [
      "audit.event.read",
      "overview.overview.read",
      "quota.quota.read",
      "system.settings.read",
      "system.settings.write",
      "tenant.admin",
    ],
  },
];

const props = defineProps<{
  modelValue: string[];
}>();

const emit = defineEmits<{
  (event: "update:modelValue", value: string[]): void;
}>();

const customId = useId();
const customInput = ref("");
const customError = ref("");

const catalogPermissions = new Set(
  catalog.flatMap((group) => group.permissions),
);

const customPermissions = computed(() =>
  props.modelValue.filter((permission) => !catalogPermissions.has(permission)),
);

function onToggle(permission: string, event: Event): void {
  const target = event.target;
  if (!(target instanceof HTMLInputElement)) return;
  if (target.checked) {
    if (props.modelValue.includes(permission)) return;
    emit("update:modelValue", [...props.modelValue, permission]);
  } else {
    removePermission(permission);
  }
}

function removePermission(permission: string): void {
  emit(
    "update:modelValue",
    props.modelValue.filter((item) => item !== permission),
  );
}

function addCustom(): void {
  const value = customInput.value.trim();
  if (!value) {
    customError.value = "请输入权限字符串";
    return;
  }
  if (/\s/.test(value)) {
    customError.value = "权限字符串不能包含空格";
    return;
  }
  if (props.modelValue.includes(value)) {
    customError.value = "该权限已添加";
    return;
  }
  emit("update:modelValue", [...props.modelValue, value]);
  customInput.value = "";
  customError.value = "";
}
</script>

<style scoped>
.permission-picker {
  display: grid;
  gap: var(--space-3);
  min-width: 0;
}

.picker-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
}

.field-label {
  margin: 0;
  color: var(--ink);
  font-size: 12px;
  font-weight: 600;
}

.count-chip {
  padding: 2px 9px;
  border: 1px solid var(--line);
  border-radius: 999px;
  background: color-mix(in srgb, var(--blue) 7%, var(--card));
  color: var(--blue);
  font-family: var(--font-mono);
  font-size: 12px;
}

.groups {
  display: grid;
  gap: var(--space-2);
  max-height: 320px;
  overflow-y: auto;
  padding-right: 4px;
}

.permission-group {
  margin: 0;
  padding: var(--space-2) var(--space-3) var(--space-3);
  border: 1px solid var(--line);
  border-radius: 10px;
}

.permission-group legend {
  padding: 0 5px;
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
}

.checkbox-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(210px, 1fr));
  gap: 4px 10px;
}

.permission-option {
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 3px 4px;
  border-radius: 6px;
  cursor: pointer;
}

.permission-option:hover {
  background: color-mix(in srgb, var(--blue) 5%, transparent);
}

.permission-option input {
  margin: 0;
  accent-color: var(--blue);
}

.permission-option code {
  color: var(--ink);
  font-size: 12px;
}

.custom-section {
  display: grid;
  gap: var(--space-2);
  padding-top: var(--space-2);
  border-top: 1px solid var(--line);
}

.custom-row {
  display: flex;
  gap: var(--space-2);
}

.custom-input {
  flex: 1;
  min-width: 0;
  padding: 7px 10px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--card);
  color: var(--ink);
  font-size: 12px;
}

.custom-input:focus-visible {
  outline: 2px solid var(--blue);
  outline-offset: 1px;
}

.add-button {
  padding: 6px 14px;
  border: 1px solid color-mix(in srgb, var(--blue) 35%, var(--line));
  border-radius: 8px;
  background: color-mix(in srgb, var(--blue) 7%, var(--card));
  color: var(--blue);
  font-size: 12px;
}

.add-button:hover {
  background: color-mix(in srgb, var(--blue) 12%, var(--card));
}

.custom-error {
  margin: 0;
  color: var(--red);
  font-size: 12px;
}

.custom-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.custom-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 4px 3px 9px;
  border: 1px solid var(--line);
  border-radius: 999px;
  background: var(--card);
}

.custom-chip code {
  font-size: 12px;
}

.chip-remove {
  display: grid;
  width: 18px;
  height: 18px;
  padding: 0;
  place-items: center;
  border: 0;
  border-radius: 999px;
  background: color-mix(in srgb, var(--muted) 10%, transparent);
  color: var(--muted);
  font-size: 13px;
  line-height: 1;
}

.chip-remove:hover {
  background: color-mix(in srgb, var(--red) 12%, transparent);
  color: var(--red);
}

.mono {
  font-family: var(--font-mono);
}
</style>
