import {
  computed,
  getCurrentInstance,
  onBeforeUnmount,
  ref,
  toValue,
  watch,
  type ComputedRef,
  type MaybeRefOrGetter,
  type Ref,
} from "vue";
import { devicesApi } from "../api/d2";
import type { LatestReading, SeriesAgg, SeriesItem } from "../api/d2";
import { assetsApi } from "../api/d3";
import type { AssetAttribute } from "../api/d3";
import { dashboardsApi } from "../api/dashboards";
import { alarmsApi } from "../api/rules";
import type { AlarmStatus } from "../api/rules";
import { errorMessage, isAbortError } from "../api/errors";
import {
  useTelemetryStream,
  type StreamReading,
  type TelemetryStream,
} from "./useTelemetryStream";
import type {
  DashboardRange,
  DashboardVariable,
  DashboardWidget,
} from "../views/dashboards/types";

/**
 * One resolved data stream per point code. The array is replaced on every
 * fetch; live readings are appended in place and trimmed to LIVE_CAP so a
 * long-lived widget never grows without bound.
 */
export interface WidgetSeries {
  point_code: string;
  items: SeriesItem[];
}

export interface WidgetTableRow {
  device_id: number;
  point_code: string;
  point_name: string;
  value: number | string | null;
  unit: string | null;
  received_ts: string | null;
}

export interface WidgetAlarm {
  id: number;
  device_id: number;
  severity: string;
  status: string;
  message: string;
  last_triggered_at: string;
}

export type WidgetMode = "auth" | "public";

export interface WidgetData {
  loading: Ref<boolean>;
  error: Ref<string>;
  series: Ref<WidgetSeries[]>;
  latest: Ref<LatestReading[]>;
  rows: Ref<WidgetTableRow[]>;
  alarms: Ref<WidgetAlarm[]>;
  assetAttributes: Ref<AssetAttribute[]>;
  lastSeen: Ref<string | null>;
  resolution: Ref<string>;
  refresh: () => Promise<void>;
  /** True when the widget has no usable device/point binding (valid state). */
  notConfigured: ComputedRef<boolean>;
  /** Variables expanded out of the widget config. */
  config: ComputedRef<Record<string, unknown>>;
  /** Range actually used for time-series requests (dashboard or widget). */
  range: ComputedRef<string>;
}

const LIVE_CAP = 2000;
const PUBLIC_REFRESH_MS = 15_000;
const AUTO_LIMIT = 2000;

const RANGE_MS: Record<string, number> = {
  "1h": 60 * 60 * 1000,
  "24h": 24 * 60 * 60 * 1000,
  "7d": 7 * 24 * 60 * 60 * 1000,
  "30d": 30 * 24 * 60 * 60 * 1000,
};

const PLACEHOLDER_RE = /\$\{([a-z][a-z0-9_]*)\}/g;

/** Recursively expand `${key}` placeholders; unknown keys become empty. */
export function resolveVariables(
  value: unknown,
  variables: DashboardVariable[],
): unknown {
  if (typeof value === "string") {
    return value.replace(PLACEHOLDER_RE, (_match, key: string) => {
      const variable = variables.find((item) => item.key === key);
      return variable ? String(variable.default) : "";
    });
  }
  if (Array.isArray(value)) {
    return value.map((item) => resolveVariables(item, variables));
  }
  if (value !== null && typeof value === "object") {
    return Object.fromEntries(
      Object.entries(value).map(([key, item]) => [
        key,
        resolveVariables(item, variables),
      ]),
    );
  }
  return value;
}

export function asString(value: unknown): string {
  if (value === null || value === undefined) return "";
  return String(value).trim();
}

export function numericId(value: unknown): number | null {
  if (typeof value === "number" && Number.isInteger(value) && value > 0) {
    return value;
  }
  const text = asString(value);
  if (/^\d+$/.test(text)) {
    const parsed = Number(text);
    return parsed > 0 ? parsed : null;
  }
  return null;
}

export function numericIds(value: unknown): number[] {
  if (!Array.isArray(value)) return [];
  const seen = new Set<number>();
  const ids: number[] = [];
  for (const item of value) {
    const id = numericId(item);
    if (id !== null && !seen.has(id)) {
      seen.add(id);
      ids.push(id);
    }
  }
  return ids;
}

function stringList(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  const seen = new Set<string>();
  const codes: string[] = [];
  for (const item of value) {
    const code = asString(item);
    if (code && !seen.has(code)) {
      seen.add(code);
      codes.push(code);
    }
  }
  return codes;
}

function seriesAgg(value: unknown): SeriesAgg {
  return value === "min" || value === "max" || value === "count"
    ? value
    : "avg";
}

function alarmStatus(value: unknown): AlarmStatus | null {
  return value === "active" ||
    value === "acknowledged" ||
    value === "silenced"
    ? value
    : null;
}

function alarmLimit(value: unknown): number {
  const parsed = Number(value);
  if (!Number.isFinite(parsed) || parsed <= 0) return 20;
  return Math.min(200, Math.max(1, Math.round(parsed)));
}

function rangeWindow(range: unknown): { start: string; end: string } {
  const span = RANGE_MS[asString(range)] ?? RANGE_MS["24h"];
  const end = new Date();
  return {
    start: new Date(end.getTime() - span).toISOString(),
    end: end.toISOString(),
  };
}

/** Backend timestamps are UTC; zone-less values are treated as UTC. */
export function parseTime(raw: string | null | undefined): number | null {
  if (!raw) return null;
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/.test(raw);
  const ms = new Date(hasZone ? raw : `${raw}Z`).getTime();
  return Number.isNaN(ms) ? null : ms;
}

function newestReceived(
  items: Array<{ received_ts: string | null }>,
): string | null {
  let best: string | null = null;
  let bestMs = Number.NEGATIVE_INFINITY;
  for (const item of items) {
    const ms = parseTime(item.received_ts);
    if (ms !== null && ms > bestMs) {
      bestMs = ms;
      best = item.received_ts;
    }
  }
  return best;
}

function isConfigured(
  type: DashboardWidget["type"],
  config: Record<string, unknown>,
): boolean {
  switch (type) {
    case "text":
    case "alarm-list":
    case "alarm-banner":
    case "pipe":
    case "connector":
      return true;
    case "command-button":
      return (
        numericId(config.device_id) !== null &&
        asString(config.service) !== ""
      );
    case "table":
      return numericIds(config.device_ids).length > 0;
    case "status":
      return numericId(config.device_id) !== null;
    case "asset-attributes":
      return numericId(config.asset_id) !== null;
    case "timeseries":
      return (
        numericId(config.device_id) !== null &&
        stringList(config.point_codes).length > 0
      );
    default:
      return (
        numericId(config.device_id) !== null &&
        asString(config.point_code) !== ""
      );
  }
}

interface SeriesFetch {
  items: SeriesItem[];
  resolution: string;
}

/**
 * Loads one widget's data and, for authenticated live widgets, follows the
 * telemetry SSE stream. Public dashboards poll every 15 seconds instead.
 *
 * Empty bindings are a valid "not configured" state: no request is made and
 * `error` stays empty so the frame can show its empty message.
 */
export function useWidgetData(
  widgetSource: MaybeRefOrGetter<DashboardWidget | null | undefined>,
  variablesSource: MaybeRefOrGetter<DashboardVariable[]> = [],
  modeSource: MaybeRefOrGetter<WidgetMode> = "auth",
  publicTokenSource: MaybeRefOrGetter<string | undefined> = undefined,
  dashboardRangeSource: MaybeRefOrGetter<DashboardRange | undefined> = undefined,
): WidgetData {
  const loading = ref(false);
  const error = ref("");
  const series = ref<WidgetSeries[]>([]);
  const latest = ref<LatestReading[]>([]);
  const rows = ref<WidgetTableRow[]>([]);
  const alarms = ref<WidgetAlarm[]>([]);
  const assetAttributes = ref<AssetAttribute[]>([]);
  const lastSeen = ref<string | null>(null);
  const resolution = ref("");
  const loadedOnce = ref(false);

  const widget = computed(() => toValue(widgetSource) ?? null);
  const variables = computed(() => toValue(variablesSource) ?? []);
  const mode = computed<WidgetMode>(() => toValue(modeSource) ?? "auth");
  const publicToken = computed(() => toValue(publicTokenSource) ?? "");
  const dashboardRange = computed(
    () => toValue(dashboardRangeSource) ?? undefined,
  );

  const config = computed<Record<string, unknown>>(() => {
    const source = widget.value?.config;
    if (!source || typeof source !== "object") return {};
    const resolved = resolveVariables(
      source,
      variables.value,
    ) as Record<string, unknown>;
    // Ids are consumed by typed APIs: turn numeric strings produced by a
    // `${device}` variable back into numbers, while point codes stay strings.
    if ("device_id" in resolved) {
      const id = numericId(resolved.device_id);
      if (id !== null) resolved.device_id = id;
    }
    if (Array.isArray(resolved.device_ids)) {
      resolved.device_ids = numericIds(resolved.device_ids);
    }
    return resolved;
  });

  /**
   * The dashboard's shared time window wins over the widget's own range unless
   * the widget explicitly opts out with `use_dashboard_range: false`.
   */
  const range = computed<string>(() => {
    if (
      dashboardRange.value &&
      config.value.use_dashboard_range !== false
    ) {
      return dashboardRange.value;
    }
    return asString(config.value.range);
  });

  const notConfigured = computed(() => {
    const current = widget.value;
    return current ? !isConfigured(current.type, config.value) : false;
  });

  let controller: AbortController | null = null;
  let requestTicket = 0;
  let stream: TelemetryStream | null = null;
  let refreshTimer: ReturnType<typeof setInterval> | null = null;

  function resetData(): void {
    series.value = [];
    latest.value = [];
    rows.value = [];
    alarms.value = [];
    assetAttributes.value = [];
    lastSeen.value = null;
    resolution.value = "";
  }

  function updateLastSeen(raw: string | null): void {
    const ms = parseTime(raw);
    if (ms === null) return;
    const current = parseTime(lastSeen.value);
    if (current === null || ms > current) lastSeen.value = raw;
  }

  async function fetchSeries(
    deviceId: number,
    pointCode: string,
    start: string,
    end: string,
    agg: SeriesAgg,
    signal: AbortSignal,
  ): Promise<SeriesFetch> {
    if (mode.value === "public") {
      if (!publicToken.value) throw new Error("缺少分享令牌");
      const page = await dashboardsApi.publicSeries(
        publicToken.value,
        {
          device_id: deviceId,
          point_code: pointCode,
          start,
          end,
          limit: AUTO_LIMIT,
          resolution: "auto",
          agg,
        },
        signal,
      );
      return { items: page.items, resolution: page.resolution };
    }
    const page = await devicesApi.seriesPage(
      deviceId,
      pointCode,
      {
        start,
        end,
        limit: AUTO_LIMIT,
        resolution: "auto",
        agg,
      },
      signal,
    );
    return { items: page.items, resolution: page.resolution };
  }

  async function fetchLatest(
    deviceId: number,
    signal: AbortSignal,
  ): Promise<LatestReading[]> {
    if (mode.value === "public") {
      if (!publicToken.value) throw new Error("缺少分享令牌");
      const page = await dashboardsApi.publicLatest(
        publicToken.value,
        deviceId,
        signal,
      );
      return page.items;
    }
    return devicesApi.latest(deviceId, signal);
  }

  async function fetchAlarms(
    status: AlarmStatus | null,
    limit: number,
    signal: AbortSignal,
  ): Promise<WidgetAlarm[]> {
    if (mode.value === "public") {
      if (!publicToken.value) throw new Error("缺少分享令牌");
      // The public route treats an empty status as "all"; omitting it defaults
      // to active, so an explicit blank keeps the widget's "全部" choice.
      const page = await dashboardsApi.publicAlarms(
        publicToken.value,
        { status: status ?? "", limit },
        signal,
      );
      return page.items.map((item) => ({
        id: item.id,
        device_id: item.device_id,
        severity: item.severity,
        status: item.status,
        message: item.message,
        last_triggered_at: item.last_triggered_at,
      }));
    }
    const page = await alarmsApi.list(
      { status: status ?? undefined, limit },
      signal,
    );
    return page.items.map((item) => ({
      id: item.id,
      device_id: item.device_id,
      severity: item.severity,
      status: item.status,
      message: item.message,
      last_triggered_at: item.last_triggered_at,
    }));
  }

  async function load(): Promise<void> {
    const current = widget.value;
    const ticket = ++requestTicket;

    controller?.abort();
    const request = new AbortController();
    controller = request;
    error.value = "";

    if (!current || !isConfigured(current.type, config.value)) {
      resetData();
      loading.value = false;
      loadedOnce.value = true;
      return;
    }
    if (current.type === "text" || current.type === "command-button") {
      loading.value = false;
      loadedOnce.value = true;
      return;
    }

    if (!loadedOnce.value) loading.value = true;
    const signal = request.signal;

    try {
      switch (current.type) {
        case "timeseries": {
          const deviceId = numericId(config.value.device_id);
          const pointCodes = stringList(config.value.point_codes);
          if (deviceId === null || pointCodes.length === 0) return;
          const { start, end } = rangeWindow(range.value);
          const agg = seriesAgg(config.value.agg);
          const [pages, readings] = await Promise.all([
            Promise.all(
              pointCodes.map((code) =>
                fetchSeries(deviceId, code, start, end, agg, signal),
              ),
            ),
            fetchLatest(deviceId, signal).catch(() => [] as LatestReading[]),
          ]);
          if (ticket !== requestTicket || signal.aborted) return;
          series.value = pointCodes.map((code, index) => ({
            point_code: code,
            items: pages[index].items,
          }));
          resolution.value =
            pages.find((page) => page.resolution)?.resolution ?? "";
          latest.value = readings;
          lastSeen.value = newestReceived(readings);
          break;
        }
        case "table": {
          const deviceIds = numericIds(config.value.device_ids);
          if (deviceIds.length === 0) return;
          const pointCodes = stringList(config.value.point_codes);
          const results = await Promise.all(
            deviceIds.map(async (id) => ({
              id,
              items: await fetchLatest(id, signal),
            })),
          );
          if (ticket !== requestTicket || signal.aborted) return;
          const nextRows: WidgetTableRow[] = [];
          const allReadings: LatestReading[] = [];
          for (const result of results) {
            allReadings.push(...result.items);
            for (const item of result.items) {
              if (
                pointCodes.length > 0 &&
                !pointCodes.includes(item.point_code)
              ) {
                continue;
              }
              nextRows.push({
                device_id: result.id,
                point_code: item.point_code,
                point_name: item.point_name,
                value: item.value,
                unit: item.unit,
                received_ts: item.received_ts,
              });
            }
          }
          nextRows.sort(
            (left, right) =>
              left.device_id - right.device_id ||
              left.point_code.localeCompare(right.point_code),
          );
          rows.value = nextRows;
          latest.value = allReadings;
          lastSeen.value = newestReceived(allReadings);
          break;
        }
        case "alarm-list":
        case "alarm-banner": {
          alarms.value = await fetchAlarms(
            alarmStatus(config.value.status),
            alarmLimit(config.value.limit),
            signal,
          );
          if (ticket !== requestTicket || signal.aborted) return;
          break;
        }
        case "asset-attributes": {
          const assetId = numericId(config.value.asset_id);
          if (assetId === null) return;
          const items =
            mode.value === "public"
              ? publicToken.value
                ? await dashboardsApi.publicAssetAttributes(
                    publicToken.value,
                    assetId,
                    signal,
                  )
                : []
              : await assetsApi.attributes(assetId, signal);
          if (ticket !== requestTicket || signal.aborted) return;
          assetAttributes.value = items;
          lastSeen.value = newestReceived(items);
          break;
        }
        case "pipe":
        case "connector": {
          // A pipe/connector remains visible while unbound, so clear stale
          // readings and skip the request instead of marking it empty.
          const deviceId = numericId(config.value.device_id);
          const pointCode = asString(config.value.point_code);
          if (deviceId === null || pointCode === "") {
            resetData();
            break;
          }
          const readings = await fetchLatest(deviceId, signal);
          if (ticket !== requestTicket || signal.aborted) return;
          latest.value = readings;
          lastSeen.value = newestReceived(readings);
          break;
        }
        default: {
          const deviceId = numericId(config.value.device_id);
          if (deviceId === null) return;
          const readings = await fetchLatest(deviceId, signal);
          if (ticket !== requestTicket || signal.aborted) return;
          latest.value = readings;
          lastSeen.value = newestReceived(readings);
          break;
        }
      }
    } catch (reason) {
      if (isAbortError(reason) || request.signal.aborted) return;
      if (ticket === requestTicket) {
        error.value = `数据加载失败：${errorMessage(reason)}`;
      }
    } finally {
      if (ticket === requestTicket) {
        loading.value = false;
        loadedOnce.value = true;
      }
    }
  }

  function handleReading(reading: StreamReading): void {
    const current = widget.value;
    if (!current) return;
    if (reading.received_ts) updateLastSeen(reading.received_ts);

    if (current.type === "timeseries") {
      const pointCodes = stringList(config.value.point_codes);
      if (!pointCodes.includes(reading.point_code)) return;
      const entry = series.value.find(
        (item) => item.point_code === reading.point_code,
      );
      if (!entry) return;
      entry.items.push({
        time:
          reading.received_ts ??
          reading.device_ts ??
          new Date().toISOString(),
        value: reading.value,
        quality: reading.quality,
      });
      if (entry.items.length > LIVE_CAP) {
        entry.items.splice(0, entry.items.length - LIVE_CAP);
      }
      return;
    }

    if (current.type === "stat" || current.type === "gauge") {
      const pointCode = asString(config.value.point_code);
      if (pointCode && reading.point_code !== pointCode) return;
      const existing = latest.value.find(
        (item) => item.point_code === reading.point_code,
      );
      if (existing) {
        existing.value = reading.value;
        existing.quality = reading.quality;
        existing.device_ts = reading.device_ts;
        existing.received_ts = reading.received_ts;
      } else {
        latest.value.push({
          point_code: reading.point_code,
          point_name: reading.point_code,
          unit: null,
          value: reading.value,
          quality: reading.quality,
          device_ts: reading.device_ts,
          received_ts: reading.received_ts,
        });
      }
    }
  }

  const liveDeviceIds = computed<number[]>(() => {
    const current = widget.value;
    if (!current || mode.value !== "auth") return [];
    if (
      current.type !== "timeseries" &&
      current.type !== "stat" &&
      current.type !== "gauge"
    ) {
      return [];
    }
    if (config.value.live !== true) return [];
    const id = numericId(config.value.device_id);
    return id === null ? [] : [id];
  });

  function stopStream(): void {
    stream?.stop();
    stream = null;
  }

  watch(
    liveDeviceIds,
    (ids) => {
      stopStream();
      if (ids.length === 0) return;
      stream = useTelemetryStream({
        deviceIds: ids,
        onReading: handleReading,
      });
      stream.start();
    },
    { immediate: true, deep: true },
  );

  function stopRefreshTimer(): void {
    if (refreshTimer !== null) {
      clearInterval(refreshTimer);
      refreshTimer = null;
    }
  }

  watch(
    mode,
    (next) => {
      stopRefreshTimer();
      if (next !== "public") return;
      refreshTimer = setInterval(() => {
        void load();
      }, PUBLIC_REFRESH_MS);
    },
    { immediate: true },
  );

  const sourceKey = computed(() => {
    const current = widget.value;
    return JSON.stringify({
      id: current?.id ?? "",
      type: current?.type ?? "",
      config: config.value,
      mode: mode.value,
      token: publicToken.value,
      range: range.value,
    });
  });

  watch(
    sourceKey,
    () => {
      loadedOnce.value = false;
      void load();
    },
    { immediate: true },
  );

  if (getCurrentInstance()) {
    onBeforeUnmount(() => {
      controller?.abort();
      stopStream();
      stopRefreshTimer();
    });
  }

  return {
    loading,
    error,
    series,
    latest,
    rows,
    alarms,
    assetAttributes,
    lastSeen,
    resolution,
    refresh: load,
    notConfigured,
    config,
    range,
  };
}
