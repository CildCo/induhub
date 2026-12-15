<template>
  <div class="device-detail">
    <DetailHeader
      title="设备详情"
      :subtitle="subtitle"
      back-to="/devices"
      back-label="返回设备列表"
    >
      <template #status>
        <span
          v-if="device"
          class="detail-status"
          data-testid="device-status-pills"
        >
          <StatusPill
            :label="lifecycleLabel(device.lifecycle_status)"
            :tone="lifecycleTone(device.lifecycle_status)"
          />
          <StatusText
            :label="connectivityLabel(device.connectivity_status)"
            :tone="connectivityTone(device.connectivity_status) as any"
          />
        </span>
      </template>
    </DetailHeader>

    <nav
      v-if="device"
      class="detail-tab-groups"
      role="tablist"
      aria-label="设备详情分组"
    >
      <button
        v-for="group in DEVICE_TAB_GROUPS"
        :key="group.key"
        type="button"
        role="tab"
        class="group-tab"
        :class="{ 'is-active': activeGroup.key === group.key }"
        :aria-selected="activeGroup.key === group.key"
        :data-testid="`tab-group-${group.key}`"
        @click="selectGroup(group)"
      >
        {{ group.label }}
      </button>
    </nav>

    <nav
      v-if="device"
      class="detail-tabs"
      role="tablist"
      aria-label="设备详情分区"
    >
      <button
        v-for="(tab, index) in groupTabs"
        :key="tab.key"
        type="button"
        role="tab"
        class="tab-button"
        :class="{ 'is-active': activeTab === tab.key }"
        :id="`device-tab-${tab.key}`"
        :aria-controls="`device-panel-${tab.key}`"
        :aria-selected="activeTab === tab.key"
        :tabindex="activeTab === tab.key ? 0 : -1"
        :data-testid="`tab-${tab.key}`"
        @click="selectTab(tab.key)"
        @keydown="onTabKeydown($event)"
      >
        {{ tab.label }}
      </button>
    </nav>

    <div
      v-if="notFound || (loading && !device) || (error && !device)"
      class="surface state-surface"
    >
      <template v-if="notFound">
        <h2 class="state-title">设备不存在</h2>
        <p class="state-text">没有找到这个设备，它可能已被删除。</p>
        <RouterLink class="state-link" to="/devices">
          返回设备列表
        </RouterLink>
      </template>

      <p
        v-else-if="loading && !device"
        class="state-text"
        role="status"
      >
        正在加载设备…
      </p>

      <div v-else class="state-error" role="alert">
        <span>{{ error }}</span>
        <button type="button" class="state-action" @click="reload">
          重试
        </button>
      </div>
    </div>

    <template v-else-if="device">
      <!-- One panel per tab so every tab's aria-controls resolves; only the
           active panel mounts its content and only its data is fetched. -->
      <div
        v-for="tab in DETAIL_TABS"
        v-show="activeTab === tab.key"
        :key="tab.key"
        :id="`device-panel-${tab.key}`"
        class="tab-panel"
        role="tabpanel"
        :aria-labelledby="`device-tab-${tab.key}`"
        tabindex="0"
      >
        <DeviceOverviewTab
          v-if="activeTab === tab.key && tab.key === 'overview'"
          :device="device"
          :product="product"
          :site="site"
          :product-error="errors.product"
          :site-error="errors.site"
          :latest="latest"
          :latest-loading="latestLoading"
          :latest-error="errors.latest"
          :lifecycle-pending="lifecyclePending"
          :lifecycle-error="lifecycleError"
          @lifecycle="onLifecycle"
          @retry-latest="refreshLatest"
          @retry-product="reloadProduct"
          @retry-site="reloadSite"
        />

        <DeviceCommissioningTab
          v-else-if="activeTab === tab.key && tab.key === 'commissioning'"
          :summary="commissioning"
          :loading="commissioningLoading"
          :error="commissioningError"
          @retry="loadCommissioning"
          @refresh="refreshCommissioning"
        />

        <DeviceTelemetryTab
          v-else-if="activeTab === tab.key && tab.key === 'telemetry'"
          :device="device"
          :points="points"
          :latest="latest"
          :series="series"
          :range="range"
          :selected-point="selectedPoint"
          :resolution="seriesResolution"
          :loading="telemetryLoading"
          :error="errors.telemetry || errors.points"
          :latest-loading="latestLoading"
          :latest-error="errors.latest"
          :truncated="seriesTruncated"
          @select-point="selectPoint"
          @select-range="selectRange"
          @retry="retryTelemetry"
          @retry-latest="refreshLatest"
          @add-point="onAddPoint"
          @points-imported="reloadPoints"
        />

        <DeviceTimelineTab
          v-else-if="activeTab === tab.key && tab.key === 'timeline'"
          :items="timeline"
          :loading="timelineLoading"
          :error="timelineError"
          @retry="loadTimeline"
        />

        <DeviceEventsTab
          v-else-if="activeTab === tab.key && tab.key === 'events'"
          :events="events"
          :event-key="eventFilters.event_key"
          :range="eventFilters.range"
          :loading="eventsLoading"
          :error="eventsError"
          @change-key="applyEventKey"
          @select-range="selectEventRange"
          @retry="loadEvents"
        />

        <DeviceShadowTab
          v-else-if="activeTab === tab.key && tab.key === 'shadow'"
          :lifecycle-status="device.lifecycle_status"
          :shadow="shadow"
          :properties="modelProperties"
          :loading="shadowLoading"
          :error="shadowError"
          :saving="shadowSaving"
          @retry="loadShadow"
          @save="onSaveShadow"
        />

        <DeviceCommandsTab
          v-else-if="activeTab === tab.key && tab.key === 'commands'"
          :device-id="device.id"
          :lifecycle-status="device.lifecycle_status"
          :services="commandServices"
          :commands="commands"
          :loading="commandsLoading"
          :error="commandsError"
          :pending="commandPending"
          @create="onCreateCommand"
          @cancel="onCancelCommand"
          @retry="loadCommands"
        />

        <DeviceCredentialsTab
          v-else-if="activeTab === tab.key && tab.key === 'credentials'"
          :device-id="device.id"
          :lifecycle-status="device.lifecycle_status"
          :credentials="credentials"
          :loading="credentialsLoading"
          :error="credentialsError"
          :pending="credentialPending"
          @create="onCreateCredential"
          @revoke="onRevokeCredential"
          @retry="loadCredentials"
        />

        <DeviceCertificatesTab
          v-else-if="activeTab === tab.key && tab.key === 'certificates'"
          :device-id="device.id"
          :lifecycle-status="device.lifecycle_status"
          :certificates="certificates"
          :loading="certificatesLoading"
          :error="certificatesError"
          :pending="certificatePending"
          @issue="onIssueCertificate"
          @rotate="onRotateCertificate"
          @revoke="onRevokeCertificate"
          @download-ca="onDownloadCa"
          @retry="loadCertificates"
        />

        <DeviceOtaTab
          v-else-if="activeTab === tab.key && tab.key === 'ota'"
          :jobs="otaJobs"
          :total="otaTotal"
          :loading="otaLoading"
          :error="otaError"
          @retry="loadOtaJobs"
        />

        <DeviceTagsTab
          v-else-if="activeTab === tab.key && tab.key === 'tags'"
          :device-id="device.id"
          :tags="tags"
          :loading="tagsLoading"
          :error="tagsError"
          :pending="tagPending"
          @add="onAddTag"
          @update="onUpdateTag"
          @remove="onRemoveTag"
          @retry="loadTags"
        />
      </div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, watch } from "vue";
import { useRoute } from "vue-router";
import { useWorkspaceStore } from "../../stores/workspace";
import StatusPill from "../../components/bento/StatusPill.vue";
import DetailHeader from "../../components/common/DetailHeader.vue";
import StatusText from "../../components/common/StatusText.vue";
import type {
  Command,
  CommandCreateBody,
  CreatedCredential,
  Credential,
  CredentialCreateBody,
  LifecycleAction,
  PointCreateBody,
  TagInput,
} from "../../api/d2";
import type {
  Certificate,
  CertificateIssueBody,
  CertificateRotateBody,
  IssuedCertificate,
} from "../../api/certificates";
import { errorMessage, isAbortError } from "../../api/errors";
import DeviceOverviewTab from "./detail/DeviceOverviewTab.vue";
import DeviceCommissioningTab from "./detail/DeviceCommissioningTab.vue";
import DeviceTelemetryTab from "./detail/DeviceTelemetryTab.vue";
import DeviceTimelineTab from "./detail/DeviceTimelineTab.vue";
import DeviceEventsTab from "./detail/DeviceEventsTab.vue";
import DeviceShadowTab from "./detail/DeviceShadowTab.vue";
import DeviceCommandsTab from "./detail/DeviceCommandsTab.vue";
import DeviceCredentialsTab from "./detail/DeviceCredentialsTab.vue";
import DeviceCertificatesTab from "./detail/DeviceCertificatesTab.vue";
import DeviceOtaTab from "./detail/DeviceOtaTab.vue";
import DeviceTagsTab from "./detail/DeviceTagsTab.vue";
import {
  connectivityLabel,
  connectivityTone,
  lifecycleLabel,
  lifecycleTone,
} from "./useDevices";
import {
  DETAIL_TABS,
  DEVICE_TAB_GROUPS,
  thingModelProperties,
  thingModelServices,
  useDeviceDetail,
  type DeviceTabGroup,
  type DetailTabKey,
} from "./useDeviceDetail";

const {
  device,
  product,
  site,
  points,
  latest,
  loading,
  error,
  errors,
  notFound,
  tab: activeTab,
  selectTab,
  reload,
  lifecycle,
  lifecyclePending,
  lifecycleError,
  latestLoading,
  commissioning,
  commissioningLoading,
  commissioningError,
  loadCommissioning,
  refreshCommissioning,
  selectedPoint,
  range,
  series,
  telemetryLoading,
  seriesTruncated,
  seriesResolution,
  selectPoint,
  selectRange,
  retryTelemetry,
  refreshLatest,
  reloadProduct,
  reloadSite,
  addPoint,
  reloadPoints,
  events,
  eventFilters,
  eventsLoading,
  eventsError,
  loadEvents,
  applyEventKey,
  selectEventRange,
  timeline,
  timelineLoading,
  timelineError,
  loadTimeline,
  shadow,
  shadowLoading,
  shadowError,
  shadowSaving,
  loadShadow,
  saveShadow,
  commands,
  commandsLoading,
  commandsError,
  commandPending,
  loadCommands,
  createCommand,
  cancelCommand,
  credentials,
  credentialsLoading,
  credentialsError,
  credentialPending,
  loadCredentials,
  createCredential,
  revokeCredential,
  certificates,
  certificatesLoading,
  certificatesError,
  certificatePending,
  loadCertificates,
  issueCertificate,
  rotateCertificate,
  revokeCertificate,
  downloadCaCertificate,
  otaJobs,
  otaTotal,
  otaLoading,
  otaError,
  loadOtaJobs,
  tags,
  tagsLoading,
  tagsError,
  tagPending,
  loadTags,
  addTag,
  updateTag,
  removeTag,
} = useDeviceDetail();

const subtitle = computed(() => {
  const current = device.value;
  if (!current) return "";
  const productLabel = product.value?.name ?? `产品 #${current.product_id}`;
  const siteLabel =
    current.site_id === null
      ? ""
      : site.value?.name ?? `站点 #${current.site_id}`;
  return [current.name, current.code, productLabel, siteLabel].filter(Boolean).join(" · ");
});

const route = useRoute();
const workspace = useWorkspaceStore();
watch(
  () => device.value?.name,
  (name) => {
    if (name) workspace.rename(route.path, `设备 · ${name}`);
  },
  { immediate: true },
);

/** Only services the current product model declares are offered as options. */
const commandServices = computed(() =>
  thingModelServices(product.value?.thing_model ?? null),
);

const modelProperties = computed(() =>
  thingModelProperties(product.value?.thing_model ?? null),
);

/** WAI-ARIA tabs: Left/Right wrap, Home/End jump to the ends. */
const activeGroup = computed<DeviceTabGroup>(() => {
  const current = activeTab.value;
  return (
    DEVICE_TAB_GROUPS.find((group) => group.tabs.includes(current)) ??
    DEVICE_TAB_GROUPS[0]
  );
});

const TAB_BY_KEY = new Map(DETAIL_TABS.map((tab) => [tab.key, tab]));

/** Group order drives the tab order; the global list only supplies labels. */
const groupTabs = computed(() =>
  activeGroup.value.tabs
    .map((key) => TAB_BY_KEY.get(key))
    .filter((tab): tab is (typeof DETAIL_TABS)[number] => Boolean(tab)),
);

function selectGroup(group: DeviceTabGroup): void {
  if (group.tabs.includes(activeTab.value)) return;
  selectTab(group.tabs[0] as DetailTabKey);
}

function onTabKeydown(event: KeyboardEvent): void {
  let nextIndex = -1;
  const tabs = groupTabs.value;
  const currentIndex = Math.max(
    0,
    tabs.findIndex((tab) => tab.key === activeTab.value),
  );
  if (event.key === "ArrowRight") {
    nextIndex = (currentIndex + 1) % tabs.length;
  } else if (event.key === "ArrowLeft") {
    nextIndex = (currentIndex - 1 + tabs.length) % tabs.length;
  } else if (event.key === "Home") {
    nextIndex = 0;
  } else if (event.key === "End") {
    nextIndex = tabs.length - 1;
  } else {
    return;
  }
  event.preventDefault();
  const tab = tabs[nextIndex];
  selectTab(tab.key);
  void nextTick(() => {
    document.getElementById(`device-tab-${tab.key}`)?.focus();
  });
}

async function onLifecycle(action: LifecycleAction): Promise<void> {
  await lifecycle(action);
}

async function onAddPoint(
  body: PointCreateBody,
  done: (error: string) => void,
): Promise<void> {
  try {
    await addPoint(body);
    done("");
  } catch (reason) {
    if (isAbortError(reason)) {
      done("");
      return;
    }
    done(errorMessage(reason));
  }
}

async function onSaveShadow(
  desired: Record<string, unknown>,
): Promise<void> {
  await saveShadow(desired);
}

async function onCreateCommand(
  body: CommandCreateBody,
  idempotencyKey: string,
  done: (error: string) => void,
): Promise<void> {
  try {
    await createCommand(body, idempotencyKey);
    done("");
  } catch (reason) {
    // A device switch or unmount aborts the request; that is not a failure.
    if (isAbortError(reason)) {
      done("");
      return;
    }
    done(`下发失败：${errorMessage(reason)}`);
  }
}

async function onCancelCommand(
  command: Command,
  done: (error: string) => void,
): Promise<void> {
  try {
    await cancelCommand(command.id);
    done("");
  } catch (reason) {
    if (isAbortError(reason)) {
      done("");
      return;
    }
    done(`取消失败：${errorMessage(reason)}`);
  }
}

async function onCreateCredential(
  body: CredentialCreateBody,
  done: (error: string, result?: CreatedCredential) => void,
): Promise<void> {
  try {
    const created = await createCredential(body);
    done("", created);
  } catch (reason) {
    // No result on an abort: the tab settles silently instead of showing a
    // bogus network error for a navigation the user initiated.
    if (isAbortError(reason)) {
      done("");
      return;
    }
    done(`签发失败：${errorMessage(reason)}`);
  }
}

async function onRevokeCredential(
  credential: Credential,
  done: (error: string) => void,
): Promise<void> {
  try {
    await revokeCredential(credential.id);
    done("");
  } catch (reason) {
    if (isAbortError(reason)) {
      done("");
      return;
    }
    done(`撤销失败：${errorMessage(reason)}`);
  }
}

async function onIssueCertificate(
  body: CertificateIssueBody,
  done: (error: string, result?: IssuedCertificate) => void,
): Promise<void> {
  try {
    const issued = await issueCertificate(body);
    done("", issued);
  } catch (reason) {
    // An aborted attempt settles silently; switching devices is not a failure.
    if (isAbortError(reason)) {
      done("");
      return;
    }
    done(`签发失败：${errorMessage(reason)}`);
  }
}

async function onRotateCertificate(
  certificateId: number,
  body: CertificateRotateBody,
  done: (error: string, result?: IssuedCertificate) => void,
): Promise<void> {
  try {
    const issued = await rotateCertificate(certificateId, body);
    done("", issued);
  } catch (reason) {
    if (isAbortError(reason)) {
      done("");
      return;
    }
    done(`轮换失败：${errorMessage(reason)}`);
  }
}

async function onRevokeCertificate(
  certificate: Certificate,
  reason: string | undefined,
  done: (error: string) => void,
): Promise<void> {
  try {
    await revokeCertificate(certificate.id, reason);
    done("");
  } catch (failure) {
    if (isAbortError(failure)) {
      done("");
      return;
    }
    done(`吊销失败：${errorMessage(failure)}`);
  }
}

async function onDownloadCa(
  done: (error: string, pem?: string) => void,
): Promise<void> {
  try {
    const pem = await downloadCaCertificate();
    done("", pem);
  } catch (reason) {
    if (isAbortError(reason)) {
      done("");
      return;
    }
    done(`下载失败：${errorMessage(reason)}`);
  }
}

async function onAddTag(
  body: TagInput,
  done: (error: string) => void,
): Promise<void> {
  try {
    await addTag(body);
    done("");
  } catch (reason) {
    if (isAbortError(reason)) {
      done("");
      return;
    }
    done(`添加失败：${errorMessage(reason)}`);
  }
}

async function onUpdateTag(
  key: string,
  value: string,
  done: (error: string) => void,
): Promise<void> {
  try {
    await updateTag(key, value);
    done("");
  } catch (reason) {
    if (isAbortError(reason)) {
      done("");
      return;
    }
    done(`保存失败：${errorMessage(reason)}`);
  }
}

async function onRemoveTag(
  key: string,
  done: (error: string) => void,
): Promise<void> {
  try {
    await removeTag(key);
    done("");
  } catch (reason) {
    if (isAbortError(reason)) {
      done("");
      return;
    }
    done(`删除失败：${errorMessage(reason)}`);
  }
}
</script>

<style scoped>
.device-detail {
  display: flex;
  flex-direction: column;
  gap: var(--space-4);
}

.detail-status {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

.mono {
  font-family: var(--font-mono);
}

.detail-tab-groups {
  display: flex;
  width: fit-content;
  flex-wrap: wrap;
  gap: 4px;
  padding: 4px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface-muted);
}

.group-tab {
  height: var(--control-sm);
  padding: 0 12px;
  border: 0;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--muted);
  font: inherit;
  font-size: var(--text-xs);
  font-weight: 500;
}

.group-tab:hover {
  color: var(--ink);
}

.group-tab.is-active {
  background: var(--card);
  color: var(--ink);
  font-weight: 650;
  box-shadow: 0 1px 2px rgba(16, 24, 40, 0.08);
}

.state-surface {
  padding: 18px;
}

.state-title {
  margin: 0 0 8px;
  color: var(--ink);
  font-size: var(--text-lg);
  font-weight: 650;
}

.state-text {
  margin: 0;
  color: var(--muted);
  font-size: var(--text-sm);
  line-height: 1.6;
}

.state-link {
  display: inline-block;
  margin-top: 10px;
  color: var(--blue);
  font-size: var(--text-sm);
  font-weight: 600;
}

.state-link:hover {
  text-decoration: underline;
}

.state-error {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  color: var(--red);
  font-size: var(--text-sm);
}

.state-action {
  padding: 3px 10px;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  background: var(--card);
  color: var(--ink);
  font-size: var(--text-xs);
}

.state-action:hover {
  border-color: var(--blue);
  color: var(--blue);
}
</style>
