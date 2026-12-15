import { computed, onBeforeUnmount, onMounted, reactive, ref } from "vue";
import { api } from "../../api/client";
import { errorMessage } from "../../api/errors";
import type {
  ApiList,
  AuditEvent,
  Device,
  DriverHealth,
  DriverInstance,
  LatestReading,
  OverviewPayload,
  PagedResponse,
  Point,
  SeriesItem,
  Site,
} from "../../api/client";
import { alarmsApi, type Alarm, type Severity } from "../../api/rules";

export type Tone = "online" | "offline" | "warning" | "error" | "neutral";

export interface StateLabel {
  label: string;
  tone: Tone;
}

export interface AlarmRow {
  alarm: Alarm;
  deviceLabel: string;
  deviceCode: string;
  severity: StateLabel;
  status: StateLabel;
  relative: string;
}

export interface SiteRow {
  key: string;
  label: string;
  code: string;
  count: number;
  width: number;
}

export type DriverCategory = "error" | "warning" | "unknown" | "running" | "stopped";

export interface DriverRow {
  instance: DriverInstance;
  health: DriverHealth | null;
  state: StateLabel;
  category: DriverCategory;
  interval: string | null;
}

export interface DeviceTableRow {
  device: Device;
  siteLabel: string;
  lifecycle: StateLabel;
  connectivity: StateLabel;
}

export interface AuditTableRow {
  event: AuditEvent;
  objectLabel: string;
  result: StateLabel;
  relative: string;
  absolute: string;
}

export interface SparkPoint {
  time: string;
  value: number;
}

export function formatCount(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "—";
  }
  return value.toLocaleString("zh-CN");
}

// Kept as a re-export so existing imports from this module stay stable.
export { errorMessage };

function isNumeric(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

function isNotFound(reason: unknown): boolean {
  const status = (reason as { response?: { status?: number } } | null)?.response
    ?.status;
  return status === 404;
}

function pickNumericPoint(
  pointList: Point[],
  readingList: LatestReading[],
): Point | null {
  const numericCodes = new Set(
    readingList.filter((item) => isNumeric(item.value)).map((item) => item.point_code),
  );
  const firstWithValue = pointList.find((point) => numericCodes.has(point.code));
  if (firstWithValue) return firstWithValue;
  const numericTypes = new Set([
    "number",
    "int",
    "integer",
    "float",
    "double",
    "decimal",
  ]);
  return (
    pointList.find((point) => numericTypes.has(point.data_type.toLowerCase())) ??
    null
  );
}

export function useOverviewData() {
  const overview = ref<OverviewPayload | null>(null);
  const devices = ref<Device[]>([]);
  const sites = ref<Site[]>([]);
  const events = ref<AuditEvent[]>([]);
  const driverInstances = ref<DriverInstance[]>([]);
  const driverHealth = ref<Record<number, DriverHealth | null>>({});
  const driverHealthErrors = ref<Record<number, string>>({});
  const activeAlarms = ref<Alarm[]>([]);
  const activeAlarmTotal = ref(0);
  const criticalAlarmTotal = ref(0);
  const updatedAt = ref<Date | null>(null);

  const loading = reactive({
    overview: true,
    devices: true,
    sites: true,
    events: true,
    drivers: true,
    alarms: true,
  });

  const errors = reactive({
    overview: "",
    devices: "",
    sites: "",
    events: "",
    drivers: "",
    alarms: "",
  });

  const selectedDeviceId = ref<number | null>(null);
  const points = ref<Point[]>([]);
  const latest = ref<LatestReading[]>([]);
  const series = ref<SeriesItem[]>([]);
  const telemetryLoading = ref(false);
  const selecting = ref(false);
  const telemetryError = ref("");
  const seriesError = ref("");
  const now = ref(Date.now());

  let pageController: AbortController | null = null;
  let deviceController: AbortController | null = null;
  let seriesController: AbortController | null = null;

  const totalCount = computed(() => overview.value?.devices_total ?? 0);
  const onlineCount = computed(() => overview.value?.devices_online ?? 0);
  const offlineCount = computed(() => overview.value?.devices_offline ?? 0);
  const readingsTotal = computed(() => overview.value?.readings_total ?? 0);

  const devicesReady = computed(() => !loading.devices && !errors.devices);
  const sitesReady = computed(
    () => devicesReady.value && !loading.sites && !errors.sites,
  );
  const eventsReady = computed(() => !loading.events && !errors.events);
  const driversReady = computed(() => !loading.drivers && !errors.drivers);
  const alarmsReady = computed(() => !loading.alarms && !errors.alarms);

  const selectedDevice = computed(
    () => devices.value.find((device) => device.id === selectedDeviceId.value) ?? null,
  );

  const telemetryCardError = computed(
    () => telemetryError.value || errors.devices,
  );

  const latestNumeric = computed<LatestReading | null>(() => {
    const numericByCode = new Map(
      latest.value
        .filter((item) => isNumeric(item.value))
        .map((item) => [item.point_code, item]),
    );
    for (const point of points.value) {
      const item = numericByCode.get(point.code);
      if (item) return item;
    }
    return latest.value.find((item) => isNumeric(item.value)) ?? null;
  });

  /**
   * Display value for the hero card. Numeric readings drive the sparkline;
   * when a device only reports boolean/string/enum/object values, fall back
   * to the first non-null reading instead of pretending there is no data.
   */
  const latestReading = computed<LatestReading | null>(
    () =>
      latestNumeric.value ??
      latest.value.find((item) => item.value !== null && item.value !== "") ??
      null,
  );

  const latestReadingIsNumeric = computed(() => {
    const item = latestReading.value;
    return item !== null && isNumeric(item.value);
  });

  const telemetryCardLoading = computed(
    () => telemetryLoading.value || selecting.value,
  );

  const seriesPoints = computed<SparkPoint[]>(() =>
    series.value
      .filter(
        (item): item is SeriesItem & { value: number } =>
          typeof item.value === "number" && Number.isFinite(item.value),
      )
      .map((item) => ({ time: item.time, value: item.value })),
  );

  const sparkLabel = computed(
    () => `近 1 小时 ${latestNumeric.value?.point_name ?? "遥测"}趋势`,
  );

  const alarmRows = computed<AlarmRow[]>(() => {
    const byId = new Map(devices.value.map((device) => [device.id, device]));
    const reference = now.value;
    return activeAlarms.value
      .map((alarm) => {
        const device = byId.get(alarm.device_id);
        return {
          alarm,
          deviceLabel:
            device?.name ?? alarm.asset_name ?? `设备 #${alarm.device_id}`,
          deviceCode: device?.code ?? "",
          severity: severityState(alarm.severity),
          status: alarmStatusState(alarm.status),
          relative: relativeTime(alarm.last_triggered_at, reference),
        };
      })
      .sort(
        (left, right) =>
          severityRank(left.alarm.severity) - severityRank(right.alarm.severity) ||
          Date.parse(right.alarm.last_triggered_at) -
            Date.parse(left.alarm.last_triggered_at),
      )
      .slice(0, 5);
  });
  const alertTotal = computed(() => activeAlarmTotal.value);
  const criticalAlertTotal = computed(() => criticalAlarmTotal.value);

  const siteById = computed(
    () => new Map(sites.value.map((site) => [site.id, site])),
  );

  const allSiteRows = computed<SiteRow[]>(() => {
    const counts = new Map<number, number>();
    let unassigned = 0;
    for (const device of devices.value) {
      if (device.site_id === null) {
        unassigned += 1;
      } else {
        counts.set(device.site_id, (counts.get(device.site_id) ?? 0) + 1);
      }
    }
    const rows: SiteRow[] = sites.value.map((site) => ({
      key: `site-${site.id}`,
      label: site.name,
      code: site.code,
      count: counts.get(site.id) ?? 0,
      width: 0,
    }));
    rows.sort(
      (left, right) =>
        right.count - left.count ||
        left.label.localeCompare(right.label, "zh-CN"),
    );
    if (unassigned > 0) {
      rows.unshift({
        key: "unassigned",
        label: "未分配站点",
        code: "",
        count: unassigned,
        width: 0,
      });
    }
    const total = devices.value.length;
    return rows.map((row) => ({
      ...row,
      width: total > 0 ? (row.count / total) * 100 : 0,
    }));
  });
  const siteRows = computed(() => allSiteRows.value.slice(0, 6));
  const hiddenSiteCount = computed(() =>
    Math.max(0, allSiteRows.value.length - 6),
  );

  const driverRows = computed<DriverRow[]>(() =>
    driverInstances.value.map((instance) => {
      const health = driverHealth.value[instance.id] ?? null;
      const healthError = driverHealthErrors.value[instance.id] ?? "";
      return {
        instance,
        health,
        state: driverState(health, healthError, instance.status),
        category: driverCategory(health, healthError, instance.status),
        interval: health ? metricInterval(health.metrics) : null,
      };
    }),
  );
  const driverSummary = computed(() => {
    const counts: Record<DriverCategory, number> = {
      error: 0,
      warning: 0,
      unknown: 0,
      running: 0,
      stopped: 0,
    };
    for (const row of driverRows.value) counts[row.category] += 1;
    return counts;
  });
  const visibleDriverRows = computed(() =>
    [...driverRows.value]
      .sort(
        (left, right) =>
          driverRank(left.category) - driverRank(right.category) ||
          left.instance.name.localeCompare(right.instance.name, "zh-CN"),
      )
      .slice(0, 5),
  );

  const deviceRows = computed<DeviceTableRow[]>(() =>
    devices.value
      .map((device) => ({
        device,
        siteLabel: siteName(device.site_id),
        lifecycle: {
          label: lifecycleLabel(device.lifecycle_status),
          tone: lifecycleTone(device.lifecycle_status),
        },
        connectivity: {
          label: connectivityLabel(device.connectivity_status),
          tone: connectivityTone(device.connectivity_status),
        },
      }))
      .sort(
        (left, right) =>
          deviceRank(left.device) - deviceRank(right.device) ||
          left.device.name.localeCompare(right.device.name, "zh-CN"),
      ),
  );

  const auditRows = computed<AuditTableRow[]>(() => {
    // `now` ticks once a minute so relative timestamps stay current.
    const reference = now.value;
    return events.value.map((event) => ({
      event,
      objectLabel: eventObject(event),
      result: eventResult(event.result),
      relative: relativeTime(event.time, reference),
      absolute: absoluteTime(event.time),
    }));
  });

  const clock = setInterval(() => {
    now.value = Date.now();
  }, 60_000);

  onMounted(() => {
    void loadAll();
  });

  onBeforeUnmount(() => {
    clearInterval(clock);
    pageController?.abort();
    deviceController?.abort();
    seriesController?.abort();
  });

  async function loadAll(): Promise<void> {
    pageController?.abort();
    const controller = new AbortController();
    pageController = controller;
    // A previous selection probe may have been aborted by this reload; never
    // let its state pin the telemetry card to the skeleton.
    selecting.value = false;

    errors.overview = "";
    errors.devices = "";
    errors.sites = "";
    errors.events = "";
    errors.drivers = "";
    errors.alarms = "";
    loading.overview = true;
    loading.devices = true;
    loading.sites = true;
    loading.events = true;
    loading.drivers = true;
    loading.alarms = true;

    const [
      overviewResult,
      devicesResult,
      sitesResult,
      eventsResult,
      driversResult,
      alarmsResult,
    ] = await Promise.allSettled([
      api.get<OverviewPayload>("/overview", { signal: controller.signal }),
      api.get<ApiList<Device>>("/devices", { signal: controller.signal }),
      api.get<ApiList<Site>>("/sites", { signal: controller.signal }),
      api.get<PagedResponse<AuditEvent>>("/audit-events", {
        params: { page: 1, page_size: 6 },
        signal: controller.signal,
      }),
      api.get<ApiList<DriverInstance>>("/driver-instances", {
        signal: controller.signal,
      }),
      loadAlarmSnapshot(controller.signal),
    ]);
    if (controller.signal.aborted) return;

    if (overviewResult.status === "fulfilled") {
      overview.value = overviewResult.value.data;
    } else {
      errors.overview = `总览数据加载失败：${errorMessage(overviewResult.reason)}`;
    }
    loading.overview = false;

    if (devicesResult.status === "fulfilled") {
      devices.value = devicesResult.value.data.items;
    } else {
      devices.value = [];
      errors.devices = `设备列表加载失败：${errorMessage(devicesResult.reason)}`;
    }
    loading.devices = false;

    // Start telemetry selection immediately; driver health can be slow and
    // must not leave the hero card blank while it loads.
    const selection =
      devicesResult.status === "fulfilled"
        ? ensureSelection(controller.signal)
        : Promise.resolve();
    if (devicesResult.status !== "fulfilled" || devices.value.length === 0) {
      // These paths never probe, so no selection loading state may remain.
      selecting.value = false;
    }

    if (sitesResult.status === "fulfilled") {
      sites.value = sitesResult.value.data.items;
    } else {
      sites.value = [];
      errors.sites = `站点加载失败：${errorMessage(sitesResult.reason)}`;
    }
    loading.sites = false;

    if (eventsResult.status === "fulfilled") {
      events.value = eventsResult.value.data.items;
    } else {
      events.value = [];
      errors.events = `审计事件加载失败：${errorMessage(eventsResult.reason)}`;
    }
    loading.events = false;

    if (driversResult.status === "fulfilled") {
      driverInstances.value = driversResult.value.data.items;
      await loadDriverHealth(driverInstances.value, controller.signal);
      if (controller.signal.aborted) return;
    } else {
      driverInstances.value = [];
      driverHealth.value = {};
      driverHealthErrors.value = {};
      errors.drivers = `驱动实例加载失败：${errorMessage(driversResult.reason)}`;
    }
    loading.drivers = false;

    if (alarmsResult.status === "fulfilled") {
      activeAlarms.value = alarmsResult.value.items;
      activeAlarmTotal.value = alarmsResult.value.total;
      criticalAlarmTotal.value = alarmsResult.value.criticalTotal;
    } else {
      activeAlarms.value = [];
      activeAlarmTotal.value = 0;
      criticalAlarmTotal.value = 0;
      errors.alarms = `活动告警加载失败：${errorMessage(alarmsResult.reason)}`;
    }
    loading.alarms = false;

    await selection;
    if (!controller.signal.aborted) updatedAt.value = new Date();
  }

  async function loadAlarmSnapshot(signal: AbortSignal): Promise<{
    items: Alarm[];
    total: number;
    criticalTotal: number;
  }> {
    const [criticalResult, activeResult] = await Promise.allSettled([
      alarmsApi.list(
        { status: "active", severity: "critical", limit: 5 },
        signal,
      ),
      alarmsApi.list({ status: "active", limit: 20 }, signal),
    ]);
    if (criticalResult.status === "rejected" && activeResult.status === "rejected") {
      throw criticalResult.reason;
    }
    const critical =
      criticalResult.status === "fulfilled" ? criticalResult.value : null;
    const active = activeResult.status === "fulfilled" ? activeResult.value : null;
    const items = [...(critical?.items ?? [])];
    for (const alarm of active?.items ?? []) {
      if (!items.some((item) => item.id === alarm.id)) items.push(alarm);
    }
    return {
      items,
      total: active?.total ?? critical?.total ?? 0,
      criticalTotal: critical?.total ?? 0,
    };
  }

  async function loadDriverHealth(
    instances: DriverInstance[],
    signal: AbortSignal,
  ): Promise<void> {
    driverHealth.value = {};
    driverHealthErrors.value = {};
    const tracked = instances.filter((instance) => instance.status !== "stopped");
    const results = await Promise.allSettled(
      tracked.map((instance) =>
        api.get<DriverHealth>(`/driver-instances/${instance.id}/health`, {
          signal,
        }),
      ),
    );
    if (signal.aborted) return;

    const health: Record<number, DriverHealth | null> = {};
    const healthErrors: Record<number, string> = {};
    tracked.forEach((instance, index) => {
      const result = results[index];
      if (result.status === "fulfilled") {
        health[instance.id] = result.value.data;
      } else if (isNotFound(result.reason)) {
        health[instance.id] = null;
      } else {
        health[instance.id] = null;
        healthErrors[instance.id] = `健康查询失败：${errorMessage(result.reason)}`;
      }
    });
    driverHealth.value = health;
    driverHealthErrors.value = healthErrors;
  }

  async function ensureSelection(signal: AbortSignal): Promise<void> {
    if (devices.value.length === 0) {
      selectedDeviceId.value = null;
      points.value = [];
      latest.value = [];
      series.value = [];
      return;
    }

    const current = selectedDeviceId.value;
    if (current !== null && devices.value.some((device) => device.id === current)) {
      await loadTelemetry(current, signal);
      return;
    }

    const candidates = candidateDevices();
    selecting.value = true;
    try {
      const probes = await Promise.allSettled(
        candidates.map((device) =>
          api.get<ApiList<LatestReading>>(`/devices/${device.id}/latest`, {
            signal,
          }),
        ),
      );
      if (signal.aborted) return;
      // A user can select a device while the initial probe is in flight; never
      // overwrite that explicit choice with the default.
      if (selectedDeviceId.value !== null && selectedDeviceId.value !== current) {
        return;
      }

      let chosenIndex = 0;
      for (let index = 0; index < candidates.length; index += 1) {
        const probe = probes[index];
        if (probe.status === "fulfilled" && probe.value.data.items.length > 0) {
          chosenIndex = index;
          break;
        }
      }

      const chosen = candidates[chosenIndex];
      const chosenProbe = probes[chosenIndex];
      const prefetchedLatest =
        chosenProbe.status === "fulfilled"
          ? chosenProbe.value.data.items
          : undefined;
      selectedDeviceId.value = chosen.id;
      await loadTelemetry(chosen.id, signal, prefetchedLatest);
    } finally {
      if (signal === pageController?.signal) selecting.value = false;
    }
  }

  function candidateDevices(): Device[] {
    const byId = new Map(devices.value.map((device) => [device.id, device]));
    const ordered: Device[] = [];
    for (const recent of overview.value?.recent_devices ?? []) {
      const device = byId.get(recent.id);
      if (device && !ordered.includes(device)) ordered.push(device);
      if (ordered.length >= 5) break;
    }
    for (const device of devices.value) {
      if (ordered.length >= 5) break;
      if (!ordered.includes(device)) ordered.push(device);
    }
    return ordered.slice(0, 5);
  }

  async function loadTelemetry(
    deviceId: number,
    pageSignal?: AbortSignal,
    prefetchedLatest?: LatestReading[],
  ): Promise<void> {
    deviceController?.abort();
    seriesController?.abort();
    const controller = new AbortController();
    deviceController = controller;
    if (pageSignal) {
      if (pageSignal.aborted) {
        controller.abort();
      } else {
        pageSignal.addEventListener("abort", () => controller.abort(), {
          once: true,
        });
      }
    }

    telemetryLoading.value = true;
    telemetryError.value = "";
    seriesError.value = "";
    points.value = [];
    latest.value = [];
    series.value = [];

    try {
      const latestRequest =
        prefetchedLatest !== undefined
          ? Promise.resolve(prefetchedLatest)
          : api
              .get<ApiList<LatestReading>>(`/devices/${deviceId}/latest`, {
                signal: controller.signal,
              })
              .then((response) => response.data.items);

      const [pointsResult, latestResult] = await Promise.allSettled([
        api
          .get<ApiList<Point>>(`/devices/${deviceId}/points`, {
            signal: controller.signal,
          })
          .then((response) => response.data.items),
        latestRequest,
      ]);
      if (controller.signal.aborted) return;

      if (pointsResult.status === "rejected") {
        telemetryError.value = `测点加载失败：${errorMessage(pointsResult.reason)}`;
        return;
      }
      if (latestResult.status === "rejected") {
        telemetryError.value = `最新读数加载失败：${errorMessage(latestResult.reason)}`;
        return;
      }

      points.value = pointsResult.value;
      latest.value = latestResult.value;

      const point = pickNumericPoint(points.value, latest.value);
      if (!point) return;

      await fetchSeries(deviceId, point.code, controller.signal);
    } finally {
      if (!controller.signal.aborted) telemetryLoading.value = false;
    }
  }

  async function fetchSeries(
    deviceId: number,
    pointCode: string,
    signal: AbortSignal,
  ): Promise<void> {
    seriesError.value = "";
    try {
      const end = new Date();
      const start = new Date(end.getTime() - 60 * 60 * 1000);
      const response = await api.get<ApiList<SeriesItem>>("/telemetry/series", {
        params: {
          device_id: deviceId,
          point_code: pointCode,
          start: start.toISOString(),
          end: end.toISOString(),
          limit: 500,
        },
        signal,
      });
      if (signal.aborted) return;
      series.value = response.data.items;
    } catch (reason) {
      if (signal.aborted) return;
      series.value = [];
      seriesError.value = `近 1 小时趋势加载失败：${errorMessage(reason)}`;
    }
  }

  async function retrySeries(): Promise<void> {
    const deviceId = selectedDeviceId.value;
    if (deviceId === null) return;
    const point = pickNumericPoint(points.value, latest.value);
    if (!point) return;

    seriesController?.abort();
    const controller = new AbortController();
    seriesController = controller;
    series.value = [];
    await fetchSeries(deviceId, point.code, controller.signal);
  }

  function onSelectDevice(deviceId: number): void {
    selectedDeviceId.value = deviceId;
    void loadTelemetry(deviceId);
  }

  function reloadTelemetry(): void {
    if (selectedDeviceId.value !== null) {
      void loadTelemetry(selectedDeviceId.value);
    } else {
      void loadAll();
    }
  }

  function siteName(siteId: number | null): string {
    if (siteId === null) return "未分配";
    return siteById.value.get(siteId)?.name ?? `站点 #${siteId}`;
  }

  return {
    overview,
    devices,
    sites,
    events,
    driverInstances,
    loading,
    errors,
    selectedDeviceId,
    selectedDevice,
    latestNumeric,
    latestReading,
    latestReadingIsNumeric,
    seriesPoints,
    sparkLabel,
    telemetryLoading,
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
    driversReady,
    alarmsReady,
    alertRows: alarmRows,
    alertTotal,
    criticalAlertTotal,
    updatedAt,
    siteRows,
    hiddenSiteCount,
    driverRows,
    driverSummary,
    visibleDriverRows,
    deviceRows,
    auditRows,
    loadAll,
    onSelectDevice,
    reloadTelemetry,
    retrySeries,
  };
}

function driverState(
  health: DriverHealth | null,
  healthError: string,
  instanceStatus: string,
): StateLabel {
  if (healthError) return { label: "健康查询失败", tone: "error" };
  if (instanceStatus === "stopped") return { label: "已停止", tone: "neutral" };
  if (!health) return { label: "暂无健康数据", tone: "offline" };
  switch (health.status) {
    case "connected":
    case "running":
      return { label: "运行中", tone: "online" };
    case "error":
      return { label: "异常", tone: "error" };
    case "stopped":
    case "inactive":
      return { label: "已停止", tone: "neutral" };
    default:
      return { label: health.status || "未知", tone: "warning" };
  }
}

function driverCategory(
  health: DriverHealth | null,
  healthError: string,
  instanceStatus: string,
): DriverCategory {
  if (healthError) return "error";
  if (instanceStatus === "stopped") return "stopped";
  if (!health) return "unknown";
  if (health.status === "error") return "error";
  if (health.status === "connected" || health.status === "running") return "running";
  if (health.status === "stopped" || health.status === "inactive") return "stopped";
  return "warning";
}

function driverRank(category: DriverCategory): number {
  return { error: 0, warning: 1, unknown: 2, running: 3, stopped: 4 }[category];
}

/** Keep operational problems above healthy and retired inventory. */
function deviceRank(device: Device): number {
  if (device.lifecycle_status === "retired") return 4;
  if (device.lifecycle_status === "disabled") return 3;
  if (device.connectivity_status !== "online") return 0;
  return 1;
}

function severityState(severity: Severity): StateLabel {
  if (severity === "critical") return { label: "严重", tone: "error" };
  if (severity === "warning") return { label: "警告", tone: "warning" };
  return { label: "提示", tone: "neutral" };
}

function severityRank(severity: Severity): number {
  return { critical: 0, warning: 1, info: 2 }[severity];
}

function alarmStatusState(status: Alarm["status"]): StateLabel {
  if (status === "active") return { label: "活动", tone: "error" };
  if (status === "acknowledged") return { label: "已确认", tone: "warning" };
  if (status === "silenced") return { label: "已静默", tone: "neutral" };
  return { label: "已解决", tone: "online" };
}

function metricInterval(metrics: Record<string, unknown>): string | null {
  for (const key of ["interval", "interval_ms", "poll_interval", "poll_ms"]) {
    const value = metrics[key];
    // The reference driver reports `interval` in seconds; only `_ms` keys
    // carry milliseconds.
    if (typeof value === "number" && Number.isFinite(value)) {
      return key.endsWith("_ms") ? `${value} ms` : `${value} 秒`;
    }
    if (typeof value === "string" && value.trim()) {
      return key.endsWith("_ms")
        ? `${value.trim()} ms`
        : `${value.trim()} 秒`;
    }
  }
  return null;
}

function lifecycleLabel(status: string): string {
  switch (status) {
    case "pre_registered":
      return "待激活";
    case "active":
      return "已激活";
    case "disabled":
      return "已停用";
    case "retired":
      return "已退役";
    default:
      return status || "未知";
  }
}

function lifecycleTone(status: string): Tone {
  switch (status) {
    case "active":
      return "online";
    case "pre_registered":
      return "warning";
    case "disabled":
      return "error";
    case "retired":
      return "offline";
    default:
      return "neutral";
  }
}

function connectivityLabel(status: string): string {
  switch (status) {
    case "online":
      return "在线";
    case "offline":
      return "离线";
    default:
      return status || "未知";
  }
}

function connectivityTone(status: string): Tone {
  return status === "online" ? "online" : "offline";
}

function eventObject(event: AuditEvent): string {
  if (!event.object_type) return "—";
  return event.object_id
    ? `${event.object_type} #${event.object_id}`
    : event.object_type;
}

function eventResult(result: string): StateLabel {
  switch (result) {
    case "success":
      return { label: "成功", tone: "online" };
    case "failure":
    case "failed":
    case "error":
      return { label: "失败", tone: "error" };
    default:
      return { label: result || "未知", tone: "neutral" };
  }
}

function parseApiTime(raw: string): Date | null {
  if (!raw) return null;
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/.test(raw);
  const date = new Date(hasZone ? raw : `${raw}Z`);
  return Number.isNaN(date.getTime()) ? null : date;
}

function relativeTime(raw: string, nowMs: number = Date.now()): string {
  const date = parseApiTime(raw);
  if (!date) return raw;
  const diff = nowMs - date.getTime();
  if (diff < 60_000) return "刚刚";
  if (diff < 3_600_000) return `${Math.floor(diff / 60_000)} 分钟前`;
  if (diff < 86_400_000) return `${Math.floor(diff / 3_600_000)} 小时前`;
  return `${Math.floor(diff / 86_400_000)} 天前`;
}

function absoluteTime(raw: string): string {
  const date = parseApiTime(raw);
  if (!date) return raw;
  return date.toLocaleString("zh-CN", { hour12: false });
}
