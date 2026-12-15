<template>
  <div class="overview">
    <PageHeader title="总览" description="平台运行状态、实时遥测与最近告警。">
      <template #actions>
        <RouterLink class="guide-link" to="/overview?guide=1">
          开始使用
        </RouterLink>
        <span v-if="updatedLabel" class="updated-at" data-testid="overview-updated">
          更新于 {{ updatedLabel }}
        </span>
        <button type="button" class="refresh" :disabled="loading.overview" @click="loadAll">
          {{ loading.overview ? "刷新中…" : "刷新" }}
        </button>
      </template>
    </PageHeader>

    <DemoDataNotice />

    <GettingStartedCard />

    <div v-if="errors.overview" class="page-error" role="alert" data-testid="overview-error">
      <span>{{ errors.overview }}</span>
      <button type="button" class="retry" @click="loadAll">重试</button>
    </div>

    <section v-if="overview && !errors.overview" class="overview-kpis" data-testid="overview-summary" aria-label="平台概览">
      <div class="kpi">
        <span class="kpi-label">设备总数</span>
        <strong class="mono" data-testid="count-devices-total">{{ formatCount(totalCount) }}</strong>
        <span class="kpi-note">台</span>
      </div>
      <div class="kpi">
        <span class="kpi-label">在线</span>
        <strong class="mono online" data-testid="count-devices-online">{{ formatCount(onlineCount) }}</strong>
        <span class="kpi-note" data-testid="online-rate">{{ totalCount ? Math.round((onlineCount / totalCount) * 100) : 0 }}%</span>
      </div>
      <div class="kpi">
        <span class="kpi-label">离线</span>
        <strong class="mono offline" data-testid="count-devices-offline">{{ formatCount(offlineCount) }}</strong>
        <span class="kpi-note">台</span>
      </div>
      <div class="kpi">
        <span class="kpi-label">累计读数</span>
        <strong class="mono" data-testid="count-readings-total">{{ formatCount(readingsTotal) }}</strong>
        <span class="kpi-note">条</span>
      </div>
    </section>

    <BentoGrid>
      <TelemetrySection
        :devices="devices"
        :devices-loading="loading.devices"
        :devices-error="errors.devices"
        :selected-device-id="selectedDeviceId"
        :selected-device="selectedDevice"
        :latest-reading="latestReading"
        :latest-reading-is-numeric="latestReadingIsNumeric"
        :series-points="seriesPoints"
        :spark-label="sparkLabel"
        :telemetry-loading="telemetryCardLoading"
        :error="telemetryCardError"
        :series-error="seriesError"
        @select="onSelectDevice"
        @retry="reloadTelemetry"
        @retry-series="retrySeries"
      />

      <AlertsSection
        :rows="alertRows"
        :total="alertTotal"
        :critical-total="criticalAlertTotal"
        :loading="loading.alarms"
        :error="errors.alarms"
        :ready="alarmsReady"
        @retry="loadAll"
      />

      <DeviceTableSection
        :rows="deviceRows"
        :device-count="deviceRows.length"
        :loading="loading.devices"
        :error="errors.devices"
        :ready="devicesReady"
        @retry="loadAll"
      />

      <DriversSection
        :rows="visibleDriverRows"
        :summary="driverSummary"
        :instance-count="driverInstances.length"
        :hidden-count="Math.max(0, driverInstances.length - visibleDriverRows.length)"
        :loading="loading.drivers"
        :error="errors.drivers"
        @retry="loadAll"
      />

      <SitesSection
        :rows="siteRows"
        :hidden-count="hiddenSiteCount"
        :site-count="sites.length"
        :loading="loading.devices || loading.sites"
        :error="errors.sites || errors.devices"
        :ready="sitesReady"
        @retry="loadAll"
      />

      <AuditSection
        :rows="auditRows"
        :loading="loading.events"
        :error="errors.events"
        :ready="eventsReady"
        @retry="loadAll"
      />
    </BentoGrid>
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import BentoGrid from "../components/bento/BentoGrid.vue";
import PageHeader from "../components/common/PageHeader.vue";
import GettingStartedCard from "../components/overview/GettingStartedCard.vue";
import DemoDataNotice from "../components/overview/DemoDataNotice.vue";
import AlertsSection from "./overview/AlertsSection.vue";
import AuditSection from "./overview/AuditSection.vue";
import DeviceTableSection from "./overview/DeviceTableSection.vue";
import DriversSection from "./overview/DriversSection.vue";
import SitesSection from "./overview/SitesSection.vue";
import TelemetrySection from "./overview/TelemetrySection.vue";
import { formatCount, useOverviewData } from "./overview/useOverviewData";

const {
  overview,
  devices,
  sites,
  loading,
  errors,
  selectedDeviceId,
  selectedDevice,
  latestReading,
  latestReadingIsNumeric,
  seriesPoints,
  sparkLabel,
  telemetryCardLoading,
  telemetryCardError,
  seriesError,
  totalCount,
  onlineCount,
  offlineCount,
  readingsTotal,
  devicesReady,
  sitesReady,
  eventsReady,
  alarmsReady,
  alertRows,
  alertTotal,
  criticalAlertTotal,
  updatedAt,
  siteRows,
  hiddenSiteCount,
  driverSummary,
  visibleDriverRows,
  driverInstances,
  deviceRows,
  auditRows,
  loadAll,
  onSelectDevice,
  reloadTelemetry,
  retrySeries,
} = useOverviewData();

const updatedLabel = computed(() =>
  updatedAt.value
    ? updatedAt.value.toLocaleTimeString("zh-CN", { hour12: false })
    : "",
);
</script>

<style scoped>
.overview {
  display: flex;
  flex-direction: column;
  gap: var(--page-gap);
}

.overview-kpis {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--card);
}

.kpi {
  padding: 14px 18px;
  border-right: 1px solid var(--line-soft);
}

.kpi:last-child {
  border-right: 0;
}

.kpi-label {
  display: block;
  color: var(--muted);
  font-size: var(--text-xs);
}

.kpi strong {
  display: inline-block;
  margin-top: 5px;
  color: var(--ink);
  font-size: 22px;
  font-weight: 600;
  letter-spacing: -0.02em;
}

.kpi strong.online {
  color: var(--green);
}

.kpi strong.offline {
  color: var(--amber);
}

.kpi-note {
  margin-left: 6px;
  color: var(--faint);
  font-size: var(--text-xs);
}

.updated-at {
  color: var(--muted);
  font-size: 12px;
  white-space: nowrap;
}

.guide-link {
  padding: 6px 10px;
  border: 1px solid color-mix(in srgb, var(--blue) 35%, var(--line));
  border-radius: var(--radius-sm);
  color: var(--blue);
  font-size: 12px;
  font-weight: 550;
  white-space: nowrap;
}

.guide-link:hover {
  background: color-mix(in srgb, var(--blue) 8%, transparent);
}

.refresh {
  padding: 8px 13px;
  border: 1px solid var(--line);
  border-radius: 10px;
  background: var(--card);
  color: var(--ink);
  font-size: 12px;
}

.refresh:hover:not(:disabled) {
  border-color: color-mix(in srgb, var(--blue) 30%, var(--line));
  color: var(--blue);
}

.refresh:disabled {
  color: var(--muted);
}

.page-error {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  padding: 12px 14px;
  border: 1px solid color-mix(in srgb, var(--red) 26%, var(--line));
  border-radius: 12px;
  background: color-mix(in srgb, var(--red) 6%, #ffffff);
  color: var(--red);
  font-size: 12px;
}

.retry {
  padding: 3px 10px;
  border: 1px solid color-mix(in srgb, var(--red) 24%, var(--line));
  border-radius: 8px;
  background: var(--card);
  color: var(--red);
  font-size: 12px;
}

@media (max-width: 760px) {
  .page-head {
    flex-direction: column;
    align-items: flex-start;
  }
}
</style>
