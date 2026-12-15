import {
  computed,
  onBeforeUnmount,
  onMounted,
  reactive,
  ref,
  watch,
} from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  devicesApi,
  productsApi,
  sitesApi,
  TIMELINE_LIMIT,
  type Command,
  type CommandCreateBody,
  type CommissioningSummary,
  type CreatedCredential,
  type Credential,
  type CredentialCreateBody,
  type Device,
  type DeviceEvent,
  type EventQuery,
  type LatestReading,
  type LifecycleAction,
  type Point,
  type PointCreateBody,
  type Product,
  type ResolvedResolution,
  type SeriesItem,
  type Shadow,
  type Site,
  type Tag,
  type TagInput,
  type TimelineEntry,
  type TimelineKind,
} from "../../api/d2";
import { apiErrorStatus, errorMessage } from "../../api/errors";
import { otaApi } from "../../api/ota";
import {
  getCaCertificate,
  issueCertificate as apiIssueCertificate,
  listCertificates,
  revokeCertificate as apiRevokeCertificate,
  rotateCertificate as apiRotateCertificate,
  type Certificate,
  type CertificateIssueBody,
  type CertificateRotateBody,
  type IssuedCertificate,
} from "../../api/certificates";

export const DETAIL_TABS = [
  { key: "overview", label: "概览" },
  { key: "commissioning", label: "接入" },
  { key: "timeline", label: "数据流" },
  { key: "telemetry", label: "遥测" },
  { key: "events", label: "事件" },
  { key: "shadow", label: "影子" },
  { key: "commands", label: "命令" },
  { key: "credentials", label: "凭证" },
  { key: "certificates", label: "证书" },
  { key: "ota", label: "OTA" },
  { key: "tags", label: "标签" },
] as const;

export type DetailTabKey = (typeof DETAIL_TABS)[number]["key"];

export interface DeviceTabGroup {
  key: string;
  label: string;
  tabs: readonly DetailTabKey[];
}

export const DEVICE_TAB_GROUPS: DeviceTabGroup[] = [
  { key: "overview", label: "总览", tabs: ["overview"] },
  { key: "data", label: "数据", tabs: ["telemetry", "events", "timeline"] },
  { key: "control", label: "控制", tabs: ["commands", "shadow"] },
  {
    key: "identity",
    label: "身份",
    tabs: ["credentials", "certificates", "tags"],
  },
  { key: "maintenance", label: "维护", tabs: ["ota", "commissioning"] },
];

/** One server job target that belongs to the device currently on screen. */
export interface DeviceOtaJobView {
  job_id: number;
  job_name: string;
  package: {
    id?: number;
    name: string;
    version: string;
    file_name: string;
    size_bytes: number;
    sha256: string;
    signature: string;
  } | null;
  job_status: string;
  status: string;
  progress: number;
  error: string | null;
  updated_at: string;
}

export const TELEMETRY_RANGES = [
  { key: "1h", label: "最近 1 小时", durationMs: 60 * 60 * 1000 },
  { key: "24h", label: "最近 24 小时", durationMs: 24 * 60 * 60 * 1000 },
  {
    key: "7d",
    label: "最近 7 天",
    durationMs: 7 * 24 * 60 * 60 * 1000,
  },
] as const;

export type TelemetryRange = (typeof TELEMETRY_RANGES)[number]["key"];

/** Event range buttons mirror the telemetry ones; the API filters device_ts. */
export const EVENT_RANGES = [
  { key: "1h", label: "最近 1 小时", durationMs: 60 * 60 * 1000 },
  { key: "24h", label: "最近 24 小时", durationMs: 24 * 60 * 60 * 1000 },
  {
    key: "7d",
    label: "最近 7 天",
    durationMs: 7 * 24 * 60 * 60 * 1000,
  },
] as const;

export type EventRange = (typeof EVENT_RANGES)[number]["key"];

/** The backend caps `limit` at 500; the UI asks for a readable 100 rows. */
export const EVENT_LIMIT = 100;

/** The command list endpoint returns the newest 100 rows (newest first). */
export const COMMAND_LIMIT = 100;

export const COMMAND_STATUS_LABELS: Record<string, string> = {
  pending: "等待",
  sent: "已发送",
  success: "成功",
  failed: "失败",
  cancelled: "已取消",
  timeout: "超时",
};

const COMMAND_STATUS_TONES: Record<string, StatusTone> = {
  pending: "warning",
  sent: "neutral",
  success: "online",
  failed: "error",
  cancelled: "offline",
  timeout: "error",
};

/** Unknown statuses are shown literally instead of being guessed. */
export function commandStatusLabel(status: string): string {
  return COMMAND_STATUS_LABELS[status] ?? status;
}

export function commandStatusTone(status: string): StatusTone {
  return COMMAND_STATUS_TONES[status] ?? "neutral";
}

/** A command can only be cancelled while it is still active. */
export function canCancelCommand(status: string): boolean {
  return status === "pending" || status === "sent";
}

export interface CommandInputField {
  key: string;
  name: string;
  type: string;
  unit?: string;
  required?: boolean;
  values?: string[];
  min?: number;
  max?: number;
}

export interface CommandServiceOption {
  key: string;
  name: string;
  inputs: CommandInputField[];
}

export interface ModelPropertyField {
  key: string;
  name: string;
  type: string;
  unit?: string;
  values?: string[];
  min?: number;
  max?: number;
}

function modelFields(raw: unknown): CommandInputField[] {
  if (!Array.isArray(raw)) return [];
  const fields: CommandInputField[] = [];
  for (const entry of raw) {
    if (entry === null || typeof entry !== "object") continue;
    const record = entry as Record<string, unknown>;
    const key = record.key;
    if (typeof key !== "string" || !key) continue;
    const type = typeof record.type === "string" ? record.type : "string";
    fields.push({
      key,
      name:
        typeof record.name === "string" && record.name ? record.name : key,
      type,
      unit: typeof record.unit === "string" ? record.unit : undefined,
      required: record.required === true,
      values: Array.isArray(record.values)
        ? record.values.filter((item): item is string => typeof item === "string")
        : undefined,
      min: typeof record.min === "number" ? record.min : undefined,
      max: typeof record.max === "number" ? record.max : undefined,
    });
  }
  return fields;
}

/**
 * Extract the service definitions from a product thing model.
 *
 * The command form only offers services the device's model actually declares;
 * when none are present the form falls back to a free-text service name.
 * Input definitions drive the generated parameter form.
 */
export function thingModelServices(
  model: Record<string, unknown> | null | undefined,
): CommandServiceOption[] {
  const raw = model?.services;
  if (!Array.isArray(raw)) return [];
  const services: CommandServiceOption[] = [];
  for (const item of raw) {
    if (item === null || typeof item !== "object") continue;
    const record = item as Record<string, unknown>;
    const key = record.key;
    if (typeof key !== "string" || !key) continue;
    const name = record.name;
    services.push({
      key,
      name: typeof name === "string" && name ? name : key,
      inputs: modelFields(record.input),
    });
  }
  return services;
}

export function thingModelProperties(
  model: Record<string, unknown> | null | undefined,
): ModelPropertyField[] {
  const raw = model?.properties;
  if (!Array.isArray(raw)) return [];
  const fields: ModelPropertyField[] = [];
  for (const entry of raw) {
    if (entry === null || typeof entry !== "object") continue;
    const record = entry as Record<string, unknown>;
    const key = record.key;
    if (typeof key !== "string" || !key) continue;
    fields.push({
      key,
      name:
        typeof record.name === "string" && record.name ? record.name : key,
      type: typeof record.type === "string" ? record.type : "string",
      unit: typeof record.unit === "string" ? record.unit : undefined,
      values: Array.isArray(record.values)
        ? record.values.filter((item): item is string => typeof item === "string")
        : undefined,
      min: typeof record.min === "number" ? record.min : undefined,
      max: typeof record.max === "number" ? record.max : undefined,
    });
  }
  return fields;
}

export type CredentialStatus = "active" | "expired" | "revoked";

const CREDENTIAL_STATUS_TEXT: Record<CredentialStatus, string> = {
  active: "有效",
  expired: "已过期",
  revoked: "已撤销",
};

const CREDENTIAL_STATUS_TONE: Record<
  CredentialStatus,
  "online" | "offline" | "warning"
> = {
  active: "online",
  expired: "warning",
  revoked: "offline",
};

/** Parse a backend timestamp, treating a zone-less value as UTC. */
export function parseBackendTime(raw: string): Date {
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/.test(raw);
  return new Date(hasZone ? raw : `${raw}Z`);
}

/**
 * A credential is expired when it is not revoked and its expiry has passed.
 * Revocation stays the dominant, irreversible state.
 */
export function credentialStatus(
  credential: Credential,
  now: number = Date.now(),
): CredentialStatus {
  if (credential.revoked) return "revoked";
  if (credential.expires_at) {
    const expiry = parseBackendTime(credential.expires_at);
    if (!Number.isNaN(expiry.getTime()) && expiry.getTime() <= now) {
      return "expired";
    }
  }
  return "active";
}

export function credentialStatusLabel(credential: Credential): string {
  return CREDENTIAL_STATUS_TEXT[credentialStatus(credential)];
}

export function credentialStatusTone(
  credential: Credential,
): "online" | "offline" | "warning" {
  return CREDENTIAL_STATUS_TONE[credentialStatus(credential)];
}

const CERTIFICATE_STATUS_TEXT: Record<string, string> = {
  active: "有效",
  pending: "待生效",
  revoked: "已吊销",
  expired: "已过期",
};

const CERTIFICATE_STATUS_TONE: Record<string, StatusTone> = {
  active: "online",
  pending: "warning",
  revoked: "offline",
  expired: "warning",
};

/** Unknown statuses are shown literally instead of being guessed. */
export function certificateStatusLabel(status: string): string {
  return CERTIFICATE_STATUS_TEXT[status] ?? status;
}

export function certificateStatusTone(status: string): StatusTone {
  return CERTIFICATE_STATUS_TONE[status] ?? "neutral";
}

/**
 * Active and pending rows can be rotated. Revoked rows are terminal; expired
 * rows stay revocable so the history can be made explicit.
 */
export function canRotateCertificate(status: string): boolean {
  return status === "active" || status === "pending";
}

export function canRevokeCertificate(status: string): boolean {
  return (
    status === "active" || status === "pending" || status === "expired"
  );
}

/** Certificate validity needs the year; the overview helper omits it. */
export function formatCertificateTime(raw: string | null): string {
  if (!raw) return "—";
  const date = parseBackendTime(raw);
  if (Number.isNaN(date.getTime())) return raw;
  const pad = (value: number): string => String(value).padStart(2, "0");
  return (
    `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}` +
    ` ${pad(date.getHours())}:${pad(date.getMinutes())}`
  );
}

export interface EventFilterState {
  event_key: string;
  range: EventRange;
}

const EVENT_LEVEL_LABELS: Record<string, string> = {
  info: "信息",
  warning: "警告",
  critical: "严重",
};

const EVENT_LEVEL_TONES: Record<string, StatusTone> = {
  info: "neutral",
  warning: "warning",
  critical: "error",
};

/** Unknown levels are shown literally rather than guessed into a tone. */
export function eventLevelLabel(level: string): string {
  return EVENT_LEVEL_LABELS[level] ?? level;
}

export function eventLevelTone(level: string): StatusTone {
  return EVENT_LEVEL_TONES[level] ?? "neutral";
}

export function prettyJson(value: unknown): string {
  if (value === undefined) return "{}";
  return JSON.stringify(value, null, 2);
}

/** Matches the series query limit; a full page means the range was capped. */
export const SERIES_LIMIT = 2000;

export const LIFECYCLE_ACTION_LABELS: Record<LifecycleAction, string> = {
  activate: "激活",
  disable: "停用",
  retire: "退役",
};

export interface DeviceDetailErrors {
  device: string;
  product: string;
  site: string;
  points: string;
  latest: string;
  telemetry: string;
}

type StatusTone = "online" | "offline" | "warning" | "error" | "neutral";

/**
 * The backend ingest layer maps string qualities to small integers
 * (`QUALITY = {"GOOD": 0, "BAD": 1, "UNCERTAIN": 2, "STALE": 3}`). Unknown
 * codes are shown as their literal number instead of being guessed.
 */
export function qualityLabel(quality: number): string {
  switch (quality) {
    case 0:
      return "优（GOOD）";
    case 1:
      return "差（BAD）";
    case 2:
      return "不确定（UNCERTAIN）";
    case 3:
      return "陈旧（STALE）";
    default:
      return `质量 ${quality}`;
  }
}

export function qualityTone(quality: number): StatusTone {
  switch (quality) {
    case 0:
      return "online";
    case 1:
      return "error";
    case 2:
      return "warning";
    case 3:
      return "offline";
    default:
      return "neutral";
  }
}

/** Latest/telemetry values are numeric or text; never coerce text to a number. */
export function formatReadingValue(value: number | string | null): string {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "number") {
    return value.toLocaleString("zh-CN", { maximumFractionDigits: 2 });
  }
  return value;
}

/** Backend timestamps are UTC; accept the zone-less form used elsewhere. */
export function formatReadingTime(raw: string | null): string {
  if (!raw) return "—";
  const date = parseBackendTime(raw);
  if (Number.isNaN(date.getTime())) return raw;
  return date.toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  });
}

const TIMELINE_KIND_LABELS: Record<TimelineKind, string> = {
  telemetry: "遥测",
  event: "事件",
  shadow: "影子",
  command: "命令",
  alarm: "告警",
  rule: "规则",
  delivery: "通知",
  ota: "OTA",
  certificate: "证书",
};

/** Unknown kinds are shown literally instead of being guessed. */
export function timelineKindLabel(kind: string): string {
  return TIMELINE_KIND_LABELS[kind as TimelineKind] ?? kind;
}

const TIMELINE_STATUS_TONES: Record<string, StatusTone> = {
  ok: "online",
  success: "online",
  sent: "online",
  matched: "online",
  resolved: "online",
  info: "neutral",
  active: "warning",
  acknowledged: "neutral",
  silenced: "neutral",
  pending: "warning",
  warning: "warning",
  uncertain: "warning",
  failed: "error",
  error: "error",
  critical: "error",
  timeout: "error",
  no_match: "neutral",
};

/** Unknown statuses fall back to a neutral pill rather than a wrong tone. */
export function timelineStatusTone(status: string): StatusTone {
  if (status.startsWith("quality:")) {
    return status === "quality:0" ? "online" : "warning";
  }
  return TIMELINE_STATUS_TONES[status] ?? "neutral";
}

function isDetailTab(value: unknown): value is DetailTabKey {
  return (
    typeof value === "string" &&
    DETAIL_TABS.some((tab) => tab.key === value)
  );
}

/**
 * Device detail state.
 *
 * The shell load fetches the device, the product/site reference lists, points
 * and the latest snapshot in parallel. Every request owns an AbortController:
 * a route-id change, a tab/range/point change or an unmount can never leave a
 * stale response writing another device's data. Only the telemetry series is
 * lazy — it starts when the telemetry tab is first shown.
 */
export function useDeviceDetail() {
  const route = useRoute();
  const router = useRouter();

  const device = ref<Device | null>(null);
  const product = ref<Product | null>(null);
  const site = ref<Site | null>(null);
  const points = ref<Point[]>([]);
  const latest = ref<LatestReading[]>([]);
  const loading = ref(true);
  const notFound = ref(false);
  const errors = reactive<DeviceDetailErrors>({
    device: "",
    product: "",
    site: "",
    points: "",
    latest: "",
    telemetry: "",
  });

  const lifecyclePending = ref(false);
  const lifecycleError = ref("");
  const latestLoading = ref(false);

  const commissioning = ref<CommissioningSummary | null>(null);
  const commissioningLoading = ref(false);
  const commissioningError = ref("");
  const commissioningLoaded = ref(false);

  const selectedPoint = ref("");
  const range = ref<TelemetryRange>("1h");
  const series = ref<SeriesItem[]>([]);
  const telemetryLoading = ref(false);
  const telemetryLoaded = ref(false);
  const seriesTruncated = ref(false);
  /** The resolution the server actually used for the last series answer. */
  const seriesResolution = ref<ResolvedResolution>("raw");

  const events = ref<DeviceEvent[]>([]);
  const eventFilters = reactive<EventFilterState>({
    event_key: "",
    range: "1h",
  });
  const eventsLoading = ref(false);
  const eventsError = ref("");
  const eventsLoaded = ref(false);

  const timeline = ref<TimelineEntry[]>([]);
  const timelineLoading = ref(false);
  const timelineError = ref("");
  const timelineLoaded = ref(false);

  const shadow = ref<Shadow | null>(null);
  const shadowLoading = ref(false);
  const shadowError = ref("");
  const shadowSaving = ref(false);
  const shadowLoaded = ref(false);

  const commands = ref<Command[]>([]);
  const commandsLoading = ref(false);
  const commandsError = ref("");
  const commandsLoaded = ref(false);
  const commandPending = ref(false);

  const credentials = ref<Credential[]>([]);
  const credentialsLoading = ref(false);
  const credentialsError = ref("");
  const credentialsLoaded = ref(false);
  const credentialPending = ref(false);

  const certificates = ref<Certificate[]>([]);
  const certificatesLoading = ref(false);
  const certificatesError = ref("");
  const certificatesLoaded = ref(false);
  const certificatePending = ref(false);

  const otaJobs = ref<DeviceOtaJobView[]>([]);
  const otaTotal = ref(0);
  const otaLoading = ref(false);
  const otaError = ref("");
  const otaLoaded = ref(false);

  const tags = ref<Tag[]>([]);
  const tagsLoading = ref(false);
  const tagsError = ref("");
  const tagsLoaded = ref(false);
  const tagPending = ref(false);

  let pageController: AbortController | null = null;
  let seriesController: AbortController | null = null;
  let latestController: AbortController | null = null;
  let commissionController: AbortController | null = null;
  let pointsController: AbortController | null = null;
  let mutationController: AbortController | null = null;
  let addPointController: AbortController | null = null;
  let productController: AbortController | null = null;
  let siteController: AbortController | null = null;
  let eventsController: AbortController | null = null;
  let timelineController: AbortController | null = null;
  let shadowController: AbortController | null = null;
  let shadowSaveController: AbortController | null = null;
  let commandsController: AbortController | null = null;
  let commandMutationController: AbortController | null = null;
  let credentialsController: AbortController | null = null;
  let credentialMutationController: AbortController | null = null;
  let certificatesController: AbortController | null = null;
  let certificateMutationController: AbortController | null = null;
  let caController: AbortController | null = null;
  let otaController: AbortController | null = null;
  let tagsController: AbortController | null = null;
  let tagMutationController: AbortController | null = null;
  let disposed = false;

  const deviceId = computed(() => {
    const raw = route.params.id;
    const value = Array.isArray(raw) ? raw[0] : raw;
    return Number(value);
  });

  const activeTab = computed<DetailTabKey>(() => {
    const raw = route.query.tab;
    const value = Array.isArray(raw) ? raw[0] : raw;
    return isDetailTab(value) ? value : "overview";
  });

  const error = computed(
    () => errors.device || errors.points || errors.latest,
  );

  function selectTab(tab: DetailTabKey): void {
    if (activeTab.value === tab) return;
    void router.replace({ query: { ...route.query, tab } });
  }

  function resetTelemetry(): void {
    seriesController?.abort();
    selectedPoint.value = "";
    series.value = [];
    telemetryLoading.value = false;
    telemetryLoaded.value = false;
    seriesTruncated.value = false;
    seriesResolution.value = "raw";
    errors.telemetry = "";
  }

  function resetCommissioning(): void {
    commissionController?.abort();
    commissioning.value = null;
    commissioningLoading.value = false;
    commissioningError.value = "";
    commissioningLoaded.value = false;
  }

  function resetEvents(): void {
    eventsController?.abort();
    events.value = [];
    eventFilters.event_key = "";
    eventFilters.range = "1h";
    eventsLoading.value = false;
    eventsError.value = "";
    eventsLoaded.value = false;
  }

  function resetTimeline(): void {
    timelineController?.abort();
    timeline.value = [];
    timelineLoading.value = false;
    timelineError.value = "";
    timelineLoaded.value = false;
  }

  function resetShadow(): void {
    shadowController?.abort();
    shadowSaveController?.abort();
    shadow.value = null;
    shadowLoading.value = false;
    shadowError.value = "";
    shadowSaving.value = false;
    shadowLoaded.value = false;
  }

  function resetCommands(): void {
    commandsController?.abort();
    commandMutationController?.abort();
    commands.value = [];
    commandsLoading.value = false;
    commandsError.value = "";
    commandsLoaded.value = false;
    commandPending.value = false;
  }

  function resetCredentials(): void {
    credentialsController?.abort();
    credentialMutationController?.abort();
    credentials.value = [];
    credentialsLoading.value = false;
    credentialsError.value = "";
    credentialsLoaded.value = false;
    credentialPending.value = false;
  }

  function resetCertificates(): void {
    certificatesController?.abort();
    certificateMutationController?.abort();
    caController?.abort();
    certificates.value = [];
    certificatesLoading.value = false;
    certificatesError.value = "";
    certificatesLoaded.value = false;
    certificatePending.value = false;
  }

  function resetTags(): void {
    tagsController?.abort();
    tagMutationController?.abort();
    tags.value = [];
    tagsLoading.value = false;
    tagsError.value = "";
    tagsLoaded.value = false;
    tagPending.value = false;
  }

  function resetOta(): void {
    otaController?.abort();
    otaJobs.value = [];
    otaTotal.value = 0;
    otaLoading.value = false;
    otaError.value = "";
    otaLoaded.value = false;
  }

  function clearDeviceData(): void {
    device.value = null;
    product.value = null;
    site.value = null;
    points.value = [];
    latest.value = [];
    notFound.value = false;
    lifecycleError.value = "";
    lifecyclePending.value = false;
    latestLoading.value = false;
    for (const key of Object.keys(errors) as Array<keyof DeviceDetailErrors>) {
      errors[key] = "";
    }
    resetTelemetry();
    resetCommissioning();
    resetEvents();
    resetTimeline();
    resetShadow();
    resetCommands();
    resetCredentials();
    resetCertificates();
    resetTags();
    resetOta();
  }

  async function load(): Promise<void> {
    pageController?.abort();
    pointsController?.abort();
    latestController?.abort();
    commissionController?.abort();
    seriesController?.abort();
    mutationController?.abort();
    addPointController?.abort();
    productController?.abort();
    siteController?.abort();
    eventsController?.abort();
    timelineController?.abort();
    shadowController?.abort();
    shadowSaveController?.abort();
    commandsController?.abort();
    commandMutationController?.abort();
    credentialsController?.abort();
    credentialMutationController?.abort();
    certificatesController?.abort();
    certificateMutationController?.abort();
    caController?.abort();
    tagsController?.abort();
    tagMutationController?.abort();
    otaController?.abort();
    const controller = new AbortController();
    pageController = controller;

    clearDeviceData();

    const id = deviceId.value;
    if (!Number.isInteger(id) || id <= 0) {
      notFound.value = true;
      loading.value = false;
      return;
    }

    loading.value = true;
    const [deviceResult, productsResult, sitesResult, pointsResult, latestResult] =
      await Promise.allSettled([
        devicesApi.get(id, controller.signal),
        productsApi.list(controller.signal),
        sitesApi.list(controller.signal),
        devicesApi.points(id, controller.signal),
        devicesApi.latest(id, controller.signal),
      ]);
    if (controller.signal.aborted) return;

    if (deviceResult.status === "fulfilled") {
      device.value = deviceResult.value;
    } else if (apiErrorStatus(deviceResult.reason) === 404) {
      notFound.value = true;
    } else {
      errors.device = `设备加载失败：${errorMessage(deviceResult.reason)}`;
    }
    loading.value = false;

    if (!device.value) return;

    if (productsResult.status === "fulfilled") {
      product.value =
        productsResult.value.find(
          (item) => item.id === device.value?.product_id,
        ) ?? null;
    } else {
      errors.product = `产品信息加载失败：${errorMessage(productsResult.reason)}`;
    }

    if (sitesResult.status === "fulfilled") {
      const siteId = device.value.site_id;
      site.value =
        siteId === null
          ? null
          : sitesResult.value.find((item) => item.id === siteId) ?? null;
    } else {
      // A device without a site has nothing to reference; a failed site list
      // must not advertise an error for a field the page does not use.
      errors.site =
        device.value.site_id === null
          ? ""
          : `站点信息加载失败：${errorMessage(sitesResult.reason)}`;
    }

    if (pointsResult.status === "fulfilled") {
      points.value = pointsResult.value;
    } else {
      points.value = [];
      errors.points = `测点加载失败：${errorMessage(pointsResult.reason)}`;
    }

    if (latestResult.status === "fulfilled") {
      latest.value = latestResult.value;
    } else {
      latest.value = [];
      errors.latest = `最新读数加载失败：${errorMessage(latestResult.reason)}`;
    }

    if (activeTab.value === "commissioning") {
      await loadCommissioning();
    } else if (activeTab.value === "telemetry") {
      await loadTelemetry();
    } else if (activeTab.value === "timeline") {
      await loadTimeline();
    } else if (activeTab.value === "events") {
      await loadEvents();
    } else if (activeTab.value === "shadow") {
      await loadShadow();
    } else if (activeTab.value === "commands") {
      await loadCommands();
    } else if (activeTab.value === "credentials") {
      await loadCredentials();
    } else if (activeTab.value === "certificates") {
      await loadCertificates();
    } else if (activeTab.value === "ota") {
      await loadOtaJobs();
    } else if (activeTab.value === "tags") {
      await loadTags();
    }
  }

  async function reloadPoints(): Promise<void> {
    if (!device.value || disposed) return;
    pointsController?.abort();
    const controller = new AbortController();
    pointsController = controller;
    errors.points = "";
    try {
      const items = await devicesApi.points(device.value.id, controller.signal);
      if (controller.signal.aborted) return;
      points.value = items;
    } catch (reason) {
      if (controller.signal.aborted) return;
      points.value = [];
      errors.points = `测点加载失败：${errorMessage(reason)}`;
    }
  }

  /**
   * Load the commissioning card for the current device. It is lazy like the
   * other tab feeds and owns an AbortController, so a deep link, a retry or a
   * device switch can never let a stale summary overwrite the new device.
   */
  async function loadCommissioning(keepExisting = false): Promise<void> {
    if (!device.value || disposed) return;
    const id = device.value.id;
    commissionController?.abort();
    const controller = new AbortController();
    commissionController = controller;
    commissioningLoading.value = true;
    commissioningError.value = "";
    if (!keepExisting) commissioningLoaded.value = false;
    try {
      const summary = await devicesApi.commissioning(id, controller.signal);
      if (
        controller.signal.aborted ||
        disposed ||
        device.value?.id !== id
      ) {
        return;
      }
      commissioning.value = summary;
      commissioningLoaded.value = true;
    } catch (reason) {
      if (
        controller.signal.aborted ||
        disposed ||
        device.value?.id !== id
      ) {
        return;
      }
      if (keepExisting && commissioning.value) {
        commissioningError.value = `刷新失败：${errorMessage(reason)}`;
        return;
      }
      commissioning.value = null;
      commissioningLoaded.value = false;
      commissioningError.value = `接入检查加载失败：${errorMessage(reason)}`;
    } finally {
      if (commissionController === controller) {
        commissioningLoading.value = false;
      }
    }
  }

  function refreshCommissioning(): void {
    void loadCommissioning(true);
  }

  async function refreshLatest(): Promise<void> {    if (!device.value || disposed) return;
    latestController?.abort();
    const controller = new AbortController();
    latestController = controller;
    latestLoading.value = true;
    errors.latest = "";
    try {
      const items = await devicesApi.latest(
        device.value.id,
        controller.signal,
      );
      if (controller.signal.aborted) return;
      latest.value = items;
    } catch (reason) {
      if (controller.signal.aborted) return;
      latest.value = [];
      errors.latest = `最新读数加载失败：${errorMessage(reason)}`;
    } finally {
      if (latestController === controller) latestLoading.value = false;
    }
  }

  /**
   * Retry one auxiliary reference only. The device itself is already loaded;
   * a failed product/site list must not block the page or leave the fallback
   * `#id` label unexplained.
   *
   * Product and site retries own separate controllers: a quick second retry
   * in one panel must not silently cancel the first.
   */
  async function reloadReference(kind: "product" | "site"): Promise<void> {
    if (!device.value || disposed) return;
    if (kind === "site" && device.value.site_id === null) return;
    const id = device.value.id;
    const controller = new AbortController();
    if (kind === "product") {
      productController?.abort();
      productController = controller;
    } else {
      siteController?.abort();
      siteController = controller;
    }
    errors[kind] = "";
    try {
      if (kind === "product") {
        const items = await productsApi.list(controller.signal);
        if (
          controller.signal.aborted ||
          disposed ||
          device.value?.id !== id
        ) {
          return;
        }
        product.value =
          items.find((item) => item.id === device.value?.product_id) ?? null;
      } else {
        const items = await sitesApi.list(controller.signal);
        if (
          controller.signal.aborted ||
          disposed ||
          device.value?.id !== id
        ) {
          return;
        }
        const siteId = device.value.site_id;
        site.value =
          siteId === null
            ? null
            : items.find((item) => item.id === siteId) ?? null;
      }
    } catch (reason) {
      if (controller.signal.aborted || disposed || device.value?.id !== id) {
        return;
      }
      if (kind === "site" && device.value.site_id === null) return;
      errors[kind] = `${kind === "product" ? "产品" : "站点"}信息加载失败：${errorMessage(reason)}`;
    } finally {
      if (kind === "product" && productController === controller) {
        productController = null;
      }
      if (kind === "site" && siteController === controller) {
        siteController = null;
      }
    }
  }

  function reloadProduct(): void {
    void reloadReference("product");
  }

  function reloadSite(): void {
    void reloadReference("site");
  }

  async function loadSeries(): Promise<void> {
    if (!device.value || disposed) return;
    const id = device.value.id;
    const point = points.value.find(
      (item) => item.code === selectedPoint.value,
    );
    if (!point) {
      series.value = [];
      seriesTruncated.value = false;
      errors.telemetry = "";
      telemetryLoading.value = false;
      telemetryLoaded.value = true;
      return;
    }

    seriesController?.abort();
    const controller = new AbortController();
    seriesController = controller;
    telemetryLoading.value = true;
    errors.telemetry = "";
    const end = new Date();
    const start = new Date(
      end.getTime() -
        (TELEMETRY_RANGES.find((item) => item.key === range.value)?.durationMs ??
          TELEMETRY_RANGES[0].durationMs),
    );
    try {
      const page = await devicesApi.seriesPage(
        id,
        point.code,
        { start, end, limit: SERIES_LIMIT, resolution: "auto" },
        controller.signal,
      );
      if (
        controller.signal.aborted ||
        disposed ||
        device.value?.id !== id
      ) {
        return;
      }
      series.value = page.items;
      seriesResolution.value = page.resolution;
      // The backend caps at `limit`, so a full page means the newest readings
      // may have been cut off for this range.
      seriesTruncated.value = page.items.length >= SERIES_LIMIT;
      telemetryLoaded.value = true;
    } catch (reason) {
      if (
        controller.signal.aborted ||
        disposed ||
        device.value?.id !== id
      ) {
        return;
      }
      series.value = [];
      seriesTruncated.value = false;
      errors.telemetry = `遥测数据加载失败：${errorMessage(reason)}`;
      telemetryLoaded.value = true;
    } finally {
      if (seriesController === controller) telemetryLoading.value = false;
    }
  }

  async function loadTelemetry(): Promise<void> {
    if (!device.value || disposed) return;
    if (errors.points) await reloadPoints();
    if (selectedPoint.value === "") {
      selectedPoint.value = points.value[0]?.code ?? "";
    }
    if (selectedPoint.value === "") {
      series.value = [];
      telemetryLoaded.value = true;
      return;
    }
    if (telemetryLoaded.value) return;
    await loadSeries();
  }

  function selectPoint(code: string): void {
    if (selectedPoint.value === code) return;
    selectedPoint.value = code;
    void loadSeries();
  }

  function selectRange(next: TelemetryRange): void {
    if (range.value === next) return;
    range.value = next;
    void loadSeries();
  }

  function retryTelemetry(): void {
    if (errors.points) {
      // A failed point list blocks the whole tab; retry it before the series.
      telemetryLoaded.value = false;
      void loadTelemetry();
      return;
    }
    void loadSeries();
  }

  /**
   * Load the event feed for the current device/filter. The backend filters
   * `device_ts` by the range and returns newest first, capped at `limit`.
   * Leaving the tab or changing the device aborts the request; an aborted
   * response can never write another device's rows.
   */
  async function loadEvents(): Promise<void> {
    if (!device.value || disposed) return;
    const id = device.value.id;
    eventsController?.abort();
    const controller = new AbortController();
    eventsController = controller;
    eventsLoading.value = true;
    eventsError.value = "";
    // Until this request settles, the current filter has no loaded result.
    eventsLoaded.value = false;

    const end = new Date();
    const duration =
      EVENT_RANGES.find((item) => item.key === eventFilters.range)
        ?.durationMs ?? EVENT_RANGES[0].durationMs;
    const start = new Date(end.getTime() - duration);
    const query: EventQuery = { start, end, limit: EVENT_LIMIT };
    const key = eventFilters.event_key.trim();
    if (key) query.event_key = key;

    try {
      const items = await devicesApi.events(id, query, controller.signal);
      if (
        controller.signal.aborted ||
        disposed ||
        device.value?.id !== id
      ) {
        return;
      }
      events.value = items;
      eventsLoaded.value = true;
    } catch (reason) {
      if (
        controller.signal.aborted ||
        disposed ||
        device.value?.id !== id
      ) {
        return;
      }
      events.value = [];
      eventsError.value = `设备事件加载失败：${errorMessage(reason)}`;
    } finally {
      if (eventsController === controller) eventsLoading.value = false;
    }
  }

  /**
   * Load the merged data-flow timeline. The server returns already-sorted
   * rows, newest first and capped at the requested limit. Leaving the tab or
   * changing the device aborts the request, so a stale response can never
   * write another device's rows.
   */
  async function loadTimeline(): Promise<void> {
    if (!device.value || disposed) return;
    const id = device.value.id;
    timelineController?.abort();
    const controller = new AbortController();
    timelineController = controller;
    timelineLoading.value = true;
    timelineError.value = "";
    // Until this request settles the current device has no loaded timeline.
    timelineLoaded.value = false;
    try {
      const items = await devicesApi.timeline(
        id,
        TIMELINE_LIMIT,
        controller.signal,
      );
      if (
        controller.signal.aborted ||
        disposed ||
        device.value?.id !== id
      ) {
        return;
      }
      timeline.value = items;
      timelineLoaded.value = true;
    } catch (reason) {
      if (
        controller.signal.aborted ||
        disposed ||
        device.value?.id !== id
      ) {
        return;
      }
      timeline.value = [];
      timelineError.value = `数据流加载失败：${errorMessage(reason)}`;
    } finally {
      if (timelineController === controller) timelineLoading.value = false;
    }
  }

  /** Apply an event_key text filter on change; an unchanged value is a no-op. */
  function applyEventKey(value: string): void {
    const next = value.trim();
    if (eventFilters.event_key === next) return;
    eventFilters.event_key = next;
    void loadEvents();
  }

  function selectEventRange(next: EventRange): void {
    if (eventFilters.range === next) return;
    eventFilters.range = next;
    void loadEvents();
  }

  /**
   * Load the shadow. `keepExisting` is used after a successful PATCH: the
   * authoritative patch echo stays on screen if this follow-up refresh fails,
   * and the failure is reported as a non-blocking refresh note.
   */
  async function loadShadow(keepExisting = false): Promise<void> {
    if (!device.value || disposed) return;
    const id = device.value.id;
    shadowController?.abort();
    const controller = new AbortController();
    shadowController = controller;
    shadowLoading.value = true;
    shadowError.value = "";
    if (!keepExisting) shadowLoaded.value = false;
    try {
      const state = await devicesApi.shadow(id, controller.signal);
      if (
        controller.signal.aborted ||
        disposed ||
        device.value?.id !== id
      ) {
        return;
      }
      shadow.value = state;
      shadowLoaded.value = true;
    } catch (reason) {
      if (
        controller.signal.aborted ||
        disposed ||
        device.value?.id !== id
      ) {
        return;
      }
      if (keepExisting && shadow.value) {
        shadowError.value = `刷新失败：${errorMessage(reason)}`;
        return;
      }
      shadow.value = null;
      shadowLoaded.value = false;
      shadowError.value = `影子数据加载失败：${errorMessage(reason)}`;
    } finally {
      if (shadowController === controller) shadowLoading.value = false;
    }
  }

  /**
   * Merge a desired patch (RFC 7396) and adopt the authoritative PATCH
   * response. The device id and controller are re-checked after the request
   * exactly like the lifecycle mutation, so device A's patch can never land
   * on device B after a param-only route change.
   */
  async function saveShadow(desired: Record<string, unknown>): Promise<void> {
    if (!device.value || shadowSaving.value) return;
    const id = device.value.id;
    shadowSaveController?.abort();
    const controller = new AbortController();
    shadowSaveController = controller;
    shadowSaving.value = true;
    shadowError.value = "";
    try {
      const state = await devicesApi.patchShadow(
        id,
        desired,
        controller.signal,
      );
      if (
        controller.signal.aborted ||
        disposed ||
        device.value?.id !== id
      ) {
        return;
      }
      shadow.value = state;
      shadowLoaded.value = true;
      // Re-read the shadow so the panels and editor reflect the server state
      // after the merge, not just the patch echo.
      await loadShadow(true);
    } catch (reason) {
      if (
        controller.signal.aborted ||
        disposed ||
        device.value?.id !== id
      ) {
        return;
      }
      shadowError.value = `保存期望值失败：${errorMessage(reason)}`;
    } finally {
      if (shadowSaveController === controller) {
        shadowSaveController = null;
        shadowSaving.value = false;
      }
    }
  }

  async function addPoint(body: PointCreateBody): Promise<Point> {
    if (!device.value) throw new Error("设备尚未加载");
    const id = device.value.id;
    addPointController?.abort();
    const controller = new AbortController();
    addPointController = controller;
    try {
      const point = await devicesApi.addPoint(id, body, controller.signal);
      // A param-only route change replaces the device while the POST is in
      // flight. Its continuation must never touch the new device's point
      // selection, series or errors.
      if (
        controller.signal.aborted ||
        disposed ||
        device.value?.id !== id
      ) {
        return point;
      }
      await reloadPoints();
      if (
        controller.signal.aborted ||
        disposed ||
        device.value?.id !== id
      ) {
        return point;
      }
      selectedPoint.value = point.code;
      await loadSeries();
      return point;
    } finally {
      if (addPointController === controller) addPointController = null;
    }
  }

  /**
   * Load the newest commands for the current device. The backend returns the
   * newest 100 rows (newest first). A route/tab change aborts the request, and
   * an aborted response can never write another device's rows.
   */
  async function loadCommands(): Promise<void> {
    if (!device.value || disposed) return;
    const id = device.value.id;
    commandsController?.abort();
    const controller = new AbortController();
    commandsController = controller;
    commandsLoading.value = true;
    commandsError.value = "";
    commandsLoaded.value = false;
    try {
      const items = await devicesApi.commands(id, controller.signal);
      if (
        controller.signal.aborted ||
        disposed ||
        device.value?.id !== id
      ) {
        return;
      }
      commands.value = items;
      commandsLoaded.value = true;
    } catch (reason) {
      if (
        controller.signal.aborted ||
        disposed ||
        device.value?.id !== id
      ) {
        return;
      }
      commands.value = [];
      commandsError.value = `命令加载失败：${errorMessage(reason)}`;
    } finally {
      if (commandsController === controller) commandsLoading.value = false;
    }
  }

  /**
   * Create a pending command and refresh the list so the new row appears.
   *
   * The idempotency key is owned by the caller: one key per submit attempt so
   * a retried attempt never reuses (or silently replaces) a previous key. The
   * device id is re-checked after the request, exactly like the lifecycle
   * mutation, so device A's command can never land on device B.
   */
  async function createCommand(
    body: CommandCreateBody,
    idempotencyKey: string,
  ): Promise<Command> {
    if (!device.value) throw new Error("设备尚未加载");
    if (commandPending.value) throw new Error("命令正在提交，请稍候");
    const id = device.value.id;
    commandMutationController?.abort();
    const controller = new AbortController();
    commandMutationController = controller;
    commandPending.value = true;
    try {
      const created = await devicesApi.createCommand(
        id,
        body,
        idempotencyKey,
        controller.signal,
      );
      if (
        controller.signal.aborted ||
        disposed ||
        device.value?.id !== id
      ) {
        return created;
      }
      await loadCommands();
      return created;
    } finally {
      if (commandMutationController === controller) {
        commandMutationController = null;
        commandPending.value = false;
      }
    }
  }

  /** Cancel an active command and replace its row with the server's answer. */
  async function cancelCommand(commandId: number): Promise<Command> {
    if (!device.value) throw new Error("设备尚未加载");
    if (commandPending.value) throw new Error("命令正在处理，请稍候");
    const id = device.value.id;
    commandMutationController?.abort();
    const controller = new AbortController();
    commandMutationController = controller;
    commandPending.value = true;
    try {
      const updated = await devicesApi.cancelCommand(
        commandId,
        controller.signal,
      );
      if (
        controller.signal.aborted ||
        disposed ||
        device.value?.id !== id
      ) {
        return updated;
      }
      const index = commands.value.findIndex((item) => item.id === updated.id);
      if (index >= 0) {
        commands.value[index] = updated;
      } else {
        await loadCommands();
      }
      return updated;
    } finally {
      if (commandMutationController === controller) {
        commandMutationController = null;
        commandPending.value = false;
      }
    }
  }

  async function loadCredentials(): Promise<void> {
    if (!device.value || disposed) return;
    const id = device.value.id;
    credentialsController?.abort();
    const controller = new AbortController();
    credentialsController = controller;
    credentialsLoading.value = true;
    credentialsError.value = "";
    credentialsLoaded.value = false;
    try {
      const items = await devicesApi.credentials(id, controller.signal);
      if (
        controller.signal.aborted ||
        disposed ||
        device.value?.id !== id
      ) {
        return;
      }
      credentials.value = items;
      credentialsLoaded.value = true;
    } catch (reason) {
      if (
        controller.signal.aborted ||
        disposed ||
        device.value?.id !== id
      ) {
        return;
      }
      credentials.value = [];
      credentialsError.value = `凭据加载失败：${errorMessage(reason)}`;
    } finally {
      if (credentialsController === controller) {
        credentialsLoading.value = false;
      }
    }
  }

  /**
   * Issue a credential. The plaintext secret exists only in the returned value;
   * it is never stored in this hook, Pinia or browser storage. The caller must
   * show it once and drop it when the modal closes.
   *
   * The create response is returned immediately. The list refresh is started
   * in the background so a slow reload can neither delay the once-only secret
   * nor run its completion after the user has switched devices. The tab still
   * re-checks the device id before touching its own state.
   */
  async function createCredential(
    body: CredentialCreateBody,
  ): Promise<CreatedCredential> {
    if (!device.value) throw new Error("设备尚未加载");
    if (credentialPending.value) throw new Error("凭据正在签发，请稍候");
    const id = device.value.id;
    credentialMutationController?.abort();
    const controller = new AbortController();
    credentialMutationController = controller;
    credentialPending.value = true;
    try {
      const created = await devicesApi.createCredential(
        id,
        body,
        controller.signal,
      );
      if (
        controller.signal.aborted ||
        disposed ||
        device.value?.id !== id
      ) {
        return created;
      }
      // Do not await: the secret must reach the tab before this reload (and
      // before any navigation it might race) can resolve.
      void loadCredentials();
      return created;
    } finally {
      if (credentialMutationController === controller) {
        credentialMutationController = null;
        credentialPending.value = false;
      }
    }
  }

  async function revokeCredential(credentialId: number): Promise<void> {
    if (!device.value) throw new Error("设备尚未加载");
    if (credentialPending.value) throw new Error("凭据正在处理，请稍候");
    const id = device.value.id;
    credentialMutationController?.abort();
    const controller = new AbortController();
    credentialMutationController = controller;
    credentialPending.value = true;
    try {
      await devicesApi.revokeCredential(id, credentialId, controller.signal);
      if (
        controller.signal.aborted ||
        disposed ||
        device.value?.id !== id
      ) {
        return;
      }
      await loadCredentials();
    } finally {
      if (credentialMutationController === controller) {
        credentialMutationController = null;
        credentialPending.value = false;
      }
    }
  }

  async function loadCertificates(): Promise<void> {
    if (!device.value || disposed) return;
    const id = device.value.id;
    certificatesController?.abort();
    const controller = new AbortController();
    certificatesController = controller;
    certificatesLoading.value = true;
    certificatesError.value = "";
    certificatesLoaded.value = false;
    try {
      const items = await listCertificates(id, controller.signal);
      if (
        controller.signal.aborted ||
        disposed ||
        device.value?.id !== id
      ) {
        return;
      }
      certificates.value = items;
      certificatesLoaded.value = true;
    } catch (reason) {
      if (
        controller.signal.aborted ||
        disposed ||
        device.value?.id !== id
      ) {
        return;
      }
      certificates.value = [];
      certificatesError.value = `证书加载失败：${errorMessage(reason)}`;
    } finally {
      if (certificatesController === controller) {
        certificatesLoading.value = false;
      }
    }
  }

  /**
   * Load the OTA target rows for the current device in one scoped request.
   *
   * The tenant device endpoint joins job and package summaries server-side, so
   * this tab never fans out one job-detail request per job.
   */
  async function loadOtaJobs(): Promise<void> {
    if (!device.value || disposed) return;
    const id = device.value.id;
    otaController?.abort();
    const controller = new AbortController();
    otaController = controller;
    otaLoading.value = true;
    otaError.value = "";
    otaLoaded.value = false;
    try {
      const page = await otaApi.listDeviceJobs(
        id,
        { limit: 500 },
        controller.signal,
      );
      if (
        controller.signal.aborted ||
        disposed ||
        device.value?.id !== id
      ) {
        return;
      }
      otaJobs.value = page.items.map((item) => ({
        job_id: item.job_id,
        job_name: item.job_name,
        package: item.package,
        job_status: item.job_status,
        status: item.status,
        progress: item.progress,
        error: item.error,
        updated_at: item.updated_at,
      }));
      otaTotal.value = page.total;
      otaLoaded.value = true;
    } catch (reason) {
      if (
        controller.signal.aborted ||
        disposed ||
        device.value?.id !== id
      ) {
        return;
      }
      otaJobs.value = [];
      otaTotal.value = 0;
      otaError.value = `OTA 任务加载失败：${errorMessage(reason)}`;
    } finally {
      if (otaController === controller) otaLoading.value = false;
    }
  }

  /**
   * Issue a certificate. The private key exists only in the returned value; it
   * is never stored in this hook, Pinia or browser storage. The caller must
   * show it once and drop it when the dialog closes.
   *
   * The create response is returned immediately; the list refresh runs in the
   * background so a slow reload cannot delay or swallow the one-time material.
   */
  async function issueCertificate(
    body: CertificateIssueBody,
  ): Promise<IssuedCertificate> {
    if (!device.value) throw new Error("设备尚未加载");
    if (certificatePending.value) throw new Error("证书正在处理，请稍候");
    const id = device.value.id;
    certificateMutationController?.abort();
    const controller = new AbortController();
    certificateMutationController = controller;
    certificatePending.value = true;
    try {
      const issued = await apiIssueCertificate(
        id,
        body,
        controller.signal,
      );
      if (
        controller.signal.aborted ||
        disposed ||
        device.value?.id !== id
      ) {
        return issued;
      }
      void loadCertificates();
      return issued;
    } finally {
      if (certificateMutationController === controller) {
        certificateMutationController = null;
        certificatePending.value = false;
      }
    }
  }

  async function rotateCertificate(
    certificateId: number,
    body: CertificateRotateBody,
  ): Promise<IssuedCertificate> {
    if (!device.value) throw new Error("设备尚未加载");
    if (certificatePending.value) throw new Error("证书正在处理，请稍候");
    const id = device.value.id;
    certificateMutationController?.abort();
    const controller = new AbortController();
    certificateMutationController = controller;
    certificatePending.value = true;
    try {
      const issued = await apiRotateCertificate(
        id,
        certificateId,
        body,
        controller.signal,
      );
      if (
        controller.signal.aborted ||
        disposed ||
        device.value?.id !== id
      ) {
        return issued;
      }
      void loadCertificates();
      return issued;
    } finally {
      if (certificateMutationController === controller) {
        certificateMutationController = null;
        certificatePending.value = false;
      }
    }
  }

  async function revokeCertificate(
    certificateId: number,
    reason?: string,
  ): Promise<void> {
    if (!device.value) throw new Error("设备尚未加载");
    if (certificatePending.value) throw new Error("证书正在处理，请稍候");
    const id = device.value.id;
    certificateMutationController?.abort();
    const controller = new AbortController();
    certificateMutationController = controller;
    certificatePending.value = true;
    try {
      await apiRevokeCertificate(
        id,
        certificateId,
        reason ? { reason } : {},
        controller.signal,
      );
      if (
        controller.signal.aborted ||
        disposed ||
        device.value?.id !== id
      ) {
        return;
      }
      await loadCertificates();
    } finally {
      if (certificateMutationController === controller) {
        certificateMutationController = null;
        certificatePending.value = false;
      }
    }
  }

  /** Read the public CA PEM; the tab turns it into a `ca.crt` download. */
  async function downloadCaCertificate(): Promise<string> {
    if (!device.value) throw new Error("设备尚未加载");
    const id = device.value.id;
    caController?.abort();
    const controller = new AbortController();
    caController = controller;
    try {
      const pem = await getCaCertificate(controller.signal);
      if (controller.signal.aborted || disposed || device.value?.id !== id) {
        return pem;
      }
      return pem;
    } finally {
      if (caController === controller) caController = null;
    }
  }

  /**
   * Load the device tags. Like the other tab feeds this is lazy (first
   * activation) and owns an AbortController; a stale response can never write
   * another device's rows. The server orders tags by creation id.
   */
  async function loadTags(): Promise<void> {
    if (!device.value || disposed) return;
    const id = device.value.id;
    tagsController?.abort();
    const controller = new AbortController();
    tagsController = controller;
    tagsLoading.value = true;
    tagsError.value = "";
    tagsLoaded.value = false;
    try {
      const items = await devicesApi.tags(id, controller.signal);
      if (
        controller.signal.aborted ||
        disposed ||
        device.value?.id !== id
      ) {
        return;
      }
      tags.value = items;
      tagsLoaded.value = true;
    } catch (reason) {
      if (
        controller.signal.aborted ||
        disposed ||
        device.value?.id !== id
      ) {
        return;
      }
      tags.value = [];
      tagsError.value = `标签加载失败：${errorMessage(reason)}`;
    } finally {
      if (tagsController === controller) tagsLoading.value = false;
    }
  }

  /**
   * Tag mutations share one controller and are guarded by the device id after
   * the response, exactly like the command/credential writes. The list is
   * re-read so the table always reflects the server, never a local echo.
   */
  async function addTag(body: TagInput): Promise<Tag> {
    if (!device.value) throw new Error("设备尚未加载");
    if (tagPending.value) throw new Error("标签操作正在提交，请稍候");
    const id = device.value.id;
    tagMutationController?.abort();
    const controller = new AbortController();
    tagMutationController = controller;
    tagPending.value = true;
    try {
      const tag = await devicesApi.addTag(id, body, controller.signal);
      if (
        controller.signal.aborted ||
        disposed ||
        device.value?.id !== id
      ) {
        return tag;
      }
      await loadTags();
      return tag;
    } finally {
      if (tagMutationController === controller) {
        tagMutationController = null;
        tagPending.value = false;
      }
    }
  }

  async function updateTag(key: string, value: string): Promise<Tag> {
    if (!device.value) throw new Error("设备尚未加载");
    if (tagPending.value) throw new Error("标签操作正在提交，请稍候");
    const id = device.value.id;
    tagMutationController?.abort();
    const controller = new AbortController();
    tagMutationController = controller;
    tagPending.value = true;
    try {
      const tag = await devicesApi.updateTag(
        id,
        key,
        { value },
        controller.signal,
      );
      if (
        controller.signal.aborted ||
        disposed ||
        device.value?.id !== id
      ) {
        return tag;
      }
      await loadTags();
      return tag;
    } finally {
      if (tagMutationController === controller) {
        tagMutationController = null;
        tagPending.value = false;
      }
    }
  }

  async function removeTag(key: string): Promise<void> {
    if (!device.value) throw new Error("设备尚未加载");
    if (tagPending.value) throw new Error("标签操作正在提交，请稍候");
    const id = device.value.id;
    tagMutationController?.abort();
    const controller = new AbortController();
    tagMutationController = controller;
    tagPending.value = true;
    try {
      await devicesApi.removeTag(id, key, controller.signal);
      if (
        controller.signal.aborted ||
        disposed ||
        device.value?.id !== id
      ) {
        return;
      }
      await loadTags();
    } finally {
      if (tagMutationController === controller) {
        tagMutationController = null;
        tagPending.value = false;
      }
    }
  }

  async function lifecycle(action: LifecycleAction): Promise<void> {
    if (!device.value || lifecyclePending.value) return;
    const id = device.value.id;
    mutationController?.abort();
    const controller = new AbortController();
    mutationController = controller;
    lifecyclePending.value = true;
    lifecycleError.value = "";
    try {
      // The response is authoritative; surface a 409 exactly as the backend
      // phrases it instead of guessing that the transition succeeded.
      const updated = await devicesApi.lifecycle(
        id,
        action,
        controller.signal,
      );
      if (
        controller.signal.aborted ||
        disposed ||
        device.value?.id !== id
      ) {
        return;
      }
      device.value = updated;
      await refreshLatest();
    } catch (reason) {
      if (
        controller.signal.aborted ||
        disposed ||
        device.value?.id !== id
      ) {
        return;
      }
      lifecycleError.value = `${LIFECYCLE_ACTION_LABELS[action]}失败：${errorMessage(reason)}`;
    } finally {
      if (mutationController === controller) {
        mutationController = null;
        lifecyclePending.value = false;
      }
    }
  }

  watch(
    () => route.params.id,
    () => {
      void load();
    },
  );

  watch(activeTab, (tab, previous) => {
    if (tab === "commissioning" && device.value && !commissioningLoaded.value) {
      void loadCommissioning();
    } else if (previous === "commissioning") {
      commissionController?.abort();
      commissioningLoading.value = false;
      commissioningLoaded.value = false;
    }
    if (tab === "telemetry" && device.value) void loadTelemetry();
    if (tab === "timeline" && device.value && !timelineLoaded.value) {
      void loadTimeline();
    } else if (previous === "timeline") {
      // Leaving the tab invalidates the in-flight feed; a later activation
      // refetches so entries created elsewhere are never shown stale.
      timelineController?.abort();
      timelineLoading.value = false;
      timelineLoaded.value = false;
    }
    if (tab === "events" && device.value && !eventsLoaded.value) {
      void loadEvents();
    } else if (previous === "events") {
      // Leaving the tab invalidates the in-flight feed; a later activation
      // starts a fresh request instead of showing rows for a filter that may
      // have changed while the request was in flight.
      eventsController?.abort();
      eventsLoading.value = false;
      eventsLoaded.value = false;
    }
    if (tab === "shadow" && device.value && !shadowLoaded.value) {
      void loadShadow();
    } else if (previous === "shadow") {
      shadowController?.abort();
      shadowLoading.value = false;
      shadowLoaded.value = false;
    }
    if (tab === "commands" && device.value && !commandsLoaded.value) {
      void loadCommands();
    } else if (previous === "commands") {
      // Leaving the tab invalidates the in-flight list; a later activation
      // refetches so a command created elsewhere is never shown stale.
      commandsController?.abort();
      commandsLoading.value = false;
      commandsLoaded.value = false;
    }
    if (tab === "credentials" && device.value && !credentialsLoaded.value) {
      void loadCredentials();
    } else if (previous === "credentials") {
      credentialsController?.abort();
      credentialsLoading.value = false;
      credentialsLoaded.value = false;
    }
    if (tab === "ota" && device.value && !otaLoaded.value) {
      void loadOtaJobs();
    } else if (previous === "ota") {
      // Leaving the tab invalidates the in-flight feed; a later activation
      // refetches so device reports made elsewhere are never shown stale.
      otaController?.abort();
      otaLoading.value = false;
      otaLoaded.value = false;
    }
    if (tab === "certificates" && device.value && !certificatesLoaded.value) {
      void loadCertificates();
    } else if (previous === "certificates") {
      // Leaving the tab invalidates the in-flight list; a later activation
      // refetches so a certificate issued elsewhere is never shown stale.
      certificatesController?.abort();
      certificatesLoading.value = false;
      certificatesLoaded.value = false;
    }
    if (tab === "tags" && device.value && !tagsLoaded.value) {
      void loadTags();
    } else if (previous === "tags") {
      // Leaving the tab invalidates the in-flight list; a later activation
      // refetches so a tag added elsewhere is never shown stale.
      tagsController?.abort();
      tagsLoading.value = false;
      tagsLoaded.value = false;
    }
  });

  // Unknown tab values fall back to overview; clear them from the URL so a
  // shared link cannot keep advertising a panel that does not exist.
  watch(
    () => route.query.tab,
    (raw) => {
      const value = Array.isArray(raw) ? raw[0] : raw;
      if (value !== undefined && !isDetailTab(value)) {
        void router.replace({ query: { ...route.query, tab: "overview" } });
      }
    },
  );

  onMounted(() => {
    const raw = route.query.tab;
    const value = Array.isArray(raw) ? raw[0] : raw;
    if (value !== undefined && !isDetailTab(value)) {
      void router.replace({ query: { ...route.query, tab: "overview" } });
    }
    void load();
  });

  onBeforeUnmount(() => {
    disposed = true;
    pageController?.abort();
    seriesController?.abort();
    latestController?.abort();
    commissionController?.abort();
    pointsController?.abort();
    mutationController?.abort();
    addPointController?.abort();
    productController?.abort();
    siteController?.abort();
    eventsController?.abort();
    timelineController?.abort();
    shadowController?.abort();
    shadowSaveController?.abort();
    commandsController?.abort();
    commandMutationController?.abort();
    credentialsController?.abort();
    credentialMutationController?.abort();
    certificatesController?.abort();
    certificateMutationController?.abort();
    caController?.abort();
    tagsController?.abort();
    tagMutationController?.abort();
    otaController?.abort();
  });

  return {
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
    reload: load,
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
    timelineLoaded,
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
  };
}
