import { api } from "./client";
import type {
  ApiList,
  Device,
  LatestReading,
  Point,
  SeriesItem,
  Site,
} from "./client";

/* Re-export the shared device/site/telemetry shapes so views that already
   depend on the typed D2 surface do not need a second client import. */
export type {
  Device,
  LatestReading,
  Point,
  SeriesItem,
  Site,
} from "./client";

/* Typed D2 shapes. `Device`, `Point`, `LatestReading`, `SeriesItem`, `Site`,
   `ApiList` and `PagedResponse` already live in `client.ts`; only the newer
   product/device shapes are declared here. */

export interface Product {
  id: number;
  code: string;
  name: string;
  category: string | null;
  thing_model: Record<string, unknown>;
  profile: Record<string, unknown>;
  auto_activate: boolean;
  current_model_version_id: number | null;
}

export interface ModelVersion {
  id: number;
  product_id: number;
  version: number;
  model: Record<string, unknown>;
  status: "draft" | "published" | "archived";
  created_at: string;
}

export interface Credential {
  id: number;
  name: string;
  type: string;
  expires_at: string | null;
  last_used_at: string | null;
  revoked: boolean;
  created_at: string;
}

export interface Shadow {
  reported: Record<string, unknown>;
  desired: Record<string, unknown>;
  delta: Record<string, unknown>;
  version: number;
  updated_at: string;
}

export interface Command {
  id: number;
  command_id: string;
  device_id: number;
  service: string;
  params: Record<string, unknown>;
  status:
    | "pending"
    | "sent"
    | "success"
    | "failed"
    | "cancelled"
    | "timeout";
  requested_at: string;
  expires_at: string | null;
  response: Record<string, unknown> | null;
  responded_at: string | null;
  retries: number;
  error: string | null;
  idempotency_key: string | null;
}

export interface DeviceEvent {
  id: number;
  event_key: string;
  level: "info" | "warning" | "critical";
  params: Record<string, unknown>;
  device_ts: string;
  received_ts: string;
}

export interface Tag {
  key: string;
  value: string;
  created_at: string;
}

export type TimelineKind =
  | "telemetry"
  | "event"
  | "shadow"
  | "command"
  | "alarm"
  | "rule"
  | "delivery"
  | "ota"
  | "certificate";

/** One merged data-flow entry; the server orders the list newest first. */
export interface TimelineEntry {
  time: string;
  kind: TimelineKind;
  title: string;
  detail: string;
  status: string;
}

/** The backend caps the timeline limit at 100; the UI reads a full page. */
export const TIMELINE_LIMIT = 50;

/* Request payloads. Optional fields mirror the backend schemas so callers do
   not depend on axios serialization details. */

export interface ProductCreateBody {
  code: string;
  name: string;
  category?: string | null;
  thing_model?: Record<string, unknown>;
  profile?: Record<string, unknown>;
  auto_activate?: boolean;
}

/** A point aggregated across every device of one product. */
export interface ProductPoint {
  code: string;
  name: string;
  data_type: string;
  unit: string | null;
  range_min: number | null;
  range_max: number | null;
}

export interface ProductUpdateBody {
  name?: string;
  category?: string | null;
  profile?: Record<string, unknown>;
  auto_activate?: boolean;
}

export interface DeviceCreateBody {
  code: string;
  name: string;
  product_id: number;
  site_id?: number | null;
  asset_id?: number | null;
}

export interface DeviceUpdateBody {
  name?: string;
  site_id?: number | null;
  asset_id?: number | null;
}

export interface DeviceListParams {
  group_id?: number;
  tag_key?: string;
  tag_value?: string;
  asset_id?: number;
  q?: string;
  product_id?: number;
  site_id?: number;
  lifecycle_status?: string;
  connectivity_status?: string;
  sort?: string;
  page?: number;
  page_size?: number;
}

export interface DevicePage {
  items: Device[];
  total: number;
  page: number;
  page_size: number;
}

export type LifecycleAction = "activate" | "disable" | "retire";

export interface CredentialCreateBody {
  name?: string;
  expires_at?: string | null;
}

export interface CreatedCredential {
  credential_id: number;
  secret: string;
}

export type SeriesResolution = "auto" | "raw" | "1m" | "1h" | "1d";

/** A query never answers with `auto`; the server resolves it first. */
export type ResolvedResolution = "raw" | "1m" | "1h" | "1d";

export type SeriesAgg = "avg" | "min" | "max" | "count";

export interface SeriesQuery {
  start: string | Date;
  end: string | Date;
  limit?: number;
  resolution?: SeriesResolution;
  agg?: SeriesAgg;
}

/** The series endpoint also reports which resolution and aggregate it used. */
export interface SeriesPage {
  items: SeriesItem[];
  resolution: ResolvedResolution;
  agg: SeriesAgg;
}

export interface EventQuery {
  event_key?: string;
  start?: string | Date;
  end?: string | Date;
  limit?: number;
}

export interface CommandCreateBody {
  service: string;
  params?: Record<string, unknown>;
  expires_at?: string | null;
}

export interface TagInput {
  key: string;
  value: string;
}

export interface TagValueInput {
  value: string;
}

export interface PointCreateBody {
  code: string;
  name: string;
  data_type?: string;
  unit?: string | null;
  range_min?: number | null;
  range_max?: number | null;
  sample_interval?: number | null;
}

/* Bulk CSV import. The mapping names the CSV header that supplies each
   logical column; optional columns may be omitted from the mapping. */

export type ImportStatus = "created" | "skipped" | "failed";

export interface ImportRowResult {
  row: number;
  code: string;
  status: ImportStatus;
  device_id?: number | null;
  error?: string | null;
}

export interface ImportBatch {
  items: ImportRowResult[];
  created: number;
  skipped: number;
  failed: number;
}

export interface DeviceImportMapping {
  code: string;
  name: string;
  product_code: string;
  site_code?: string | null;
}

export interface DeviceImportBody {
  csv: string;
  mapping: DeviceImportMapping;
  skip_existing?: boolean;
}

export interface PointImportMapping {
  code: string;
  name: string;
  data_type?: string | null;
  unit?: string | null;
}

export interface PointImportBody {
  csv: string;
  mapping: PointImportMapping;
}

/* Connection commissioning: the endpoints a device uses and the first-traffic
   checks that prove its onboarding path works. The server always returns the
   full check set; `false` means "not observed yet", never an inferred failure. */

export interface CommissioningDevice {
  id: number;
  code: string;
  name: string;
  lifecycle_status: string;
  connectivity_status: string;
}

export interface CommissioningEndpoints {
  http_ingest: string;
  mqtt_topic: string;
  mqtt_unqualified_topic: string;
}

export interface CommissioningChecks {
  active: boolean;
  credential: boolean;
  telemetry: boolean;
  command: boolean;
  shadow: boolean;
}

export interface CommissioningSummary {
  device: CommissioningDevice;
  endpoints: CommissioningEndpoints;
  checks: CommissioningChecks;
  latest_received_at: string | null;
  last_command_status: string | null;
  credential_count: number;
}

function iso(value: string | Date): string {
  return value instanceof Date ? value.toISOString() : value;
}

export const productsApi = {
  async list(signal?: AbortSignal): Promise<Product[]> {
    const { data } = await api.get<ApiList<Product>>("/products", { signal });
    return data.items;
  },

  async get(id: number, signal?: AbortSignal): Promise<Product> {
    const { data } = await api.get<Product>(`/products/${id}`, { signal });
    return data;
  },

  /** Distinct acquisition points across the product's devices. */
  async points(id: number, signal?: AbortSignal): Promise<ProductPoint[]> {
    const { data } = await api.get<ApiList<ProductPoint>>(
      `/products/${id}/points`,
      { signal },
    );
    return data.items;
  },

  async create(body: ProductCreateBody): Promise<Product> {
    const { data } = await api.post<Product>("/products", body);
    return data;
  },

  async update(
    id: number,
    body: ProductUpdateBody,
    signal?: AbortSignal,
  ): Promise<Product> {
    const { data } = await api.put<Product>(`/products/${id}`, body, {
      signal,
    });
    return data;
  },

  async remove(id: number): Promise<void> {
    await api.delete(`/products/${id}`);
  },

  async versions(
    id: number,
    signal?: AbortSignal,
  ): Promise<ModelVersion[]> {
    const { data } = await api.get<ApiList<ModelVersion>>(
      `/products/${id}/model-versions`,
      { signal },
    );
    return data.items;
  },

  async createVersion(
    id: number,
    model: Record<string, unknown>,
    signal?: AbortSignal,
  ): Promise<ModelVersion> {
    const { data } = await api.post<ModelVersion>(
      `/products/${id}/model-versions`,
      { model },
      { signal },
    );
    return data;
  },

  async publish(
    id: number,
    version: number,
    signal?: AbortSignal,
  ): Promise<Product> {
    const { data } = await api.post<Product>(
      `/products/${id}/model-versions/${version}/publish`,
      null,
      { signal },
    );
    return data;
  },

  async rollback(
    id: number,
    version: number,
    signal?: AbortSignal,
  ): Promise<Product> {
    const { data } = await api.post<Product>(
      `/products/${id}/model-versions/${version}/rollback`,
      null,
      { signal },
    );
    return data;
  },
};

async function fetchSeriesPage(
  id: number,
  pointCode: string,
  query: SeriesQuery,
  signal?: AbortSignal,
): Promise<SeriesPage> {
  const { data } = await api.get<SeriesPage>("/telemetry/series", {
    params: {
      device_id: id,
      point_code: pointCode,
      start: iso(query.start),
      end: iso(query.end),
      limit: query.limit,
      resolution: query.resolution,
      agg: query.agg,
    },
    signal,
  });
  return data;
}

export const devicesApi = {
  async list(
    params: DeviceListParams = {},
    signal?: AbortSignal,
  ): Promise<Device[]> {
    const { data } = await api.get<ApiList<Device>>("/devices", {
      params,
      signal,
    });
    return data.items;
  },

  async backfill(
    id: number,
    rows: Array<{
      point_code: string;
      time: string;
      value: number | string | boolean;
      quality?: string | number | null;
    }>,
  ): Promise<{ accepted: number }> {
    const { data } = await api.post<{ accepted: number }>(
      `/devices/${id}/readings/backfill`,
      { rows },
    );
    return data;
  },

  async page(
    params: DeviceListParams = {},
    signal?: AbortSignal,
  ): Promise<DevicePage> {
    const { data } = await api.get<DevicePage>("/devices", {
      params,
      signal,
    });
    return data;
  },

  async get(id: number, signal?: AbortSignal): Promise<Device> {
    const { data } = await api.get<Device>(`/devices/${id}`, { signal });
    return data;
  },

  async create(body: DeviceCreateBody): Promise<Device> {
    const { data } = await api.post<Device>("/devices", body);
    return data;
  },

  /** Bulk-create devices from a CSV whose headers are named by `mapping`. */
  async importDevices(body: DeviceImportBody): Promise<ImportBatch> {
    const { data } = await api.post<ImportBatch>("/devices/import", body);
    return data;
  },

  async commissioning(
    id: number,
    signal?: AbortSignal,
  ): Promise<CommissioningSummary> {
    const { data } = await api.get<CommissioningSummary>(
      `/devices/${id}/commissioning`,
      { signal },
    );
    return data;
  },

  async update(id: number, body: DeviceUpdateBody): Promise<Device> {
    const { data } = await api.put<Device>(`/devices/${id}`, body);
    return data;
  },

  async remove(id: number): Promise<void> {
    await api.delete(`/devices/${id}`);
  },

  async lifecycle(
    id: number,
    action: LifecycleAction,
    signal?: AbortSignal,
  ): Promise<Device> {
    const { data } = await api.post<Device>(`/devices/${id}/${action}`, null, {
      signal,
    });
    return data;
  },

  async credentials(id: number, signal?: AbortSignal): Promise<Credential[]> {
    const { data } = await api.get<ApiList<Credential>>(
      `/devices/${id}/credentials`,
      { signal },
    );
    return data.items;
  },

  async createCredential(
    id: number,
    body: CredentialCreateBody = {},
    signal?: AbortSignal,
  ): Promise<CreatedCredential> {
    const { data } = await api.post<CreatedCredential>(
      `/devices/${id}/credentials`,
      body,
      { signal },
    );
    return data;
  },

  async revokeCredential(
    id: number,
    credentialId: number,
    signal?: AbortSignal,
  ): Promise<void> {
    await api.post(`/devices/${id}/credentials/${credentialId}/revoke`, null, {
      signal,
    });
  },

  async latest(id: number, signal?: AbortSignal): Promise<LatestReading[]> {
    const { data } = await api.get<ApiList<LatestReading>>(
      `/devices/${id}/latest`,
      { signal },
    );
    return data.items;
  },

  async seriesPage(
    id: number,
    pointCode: string,
    query: SeriesQuery,
    signal?: AbortSignal,
  ): Promise<SeriesPage> {
    return fetchSeriesPage(id, pointCode, query, signal);
  },

  /** Keep the old items-only shape for callers that do not need the metadata. */
  async series(
    id: number,
    pointCode: string,
    query: SeriesQuery,
    signal?: AbortSignal,
  ): Promise<SeriesItem[]> {
    const page = await fetchSeriesPage(id, pointCode, query, signal);
    return page.items;
  },

  async shadow(id: number, signal?: AbortSignal): Promise<Shadow> {
    const { data } = await api.get<Shadow>(`/devices/${id}/shadow`, {
      signal,
    });
    return data;
  },

  async patchShadow(
    id: number,
    desired: Record<string, unknown>,
    signal?: AbortSignal,
  ): Promise<Shadow> {
    const { data } = await api.patch<Shadow>(
      `/devices/${id}/shadow`,
      { desired },
      { signal },
    );
    return data;
  },

  async events(
    id: number,
    query: EventQuery = {},
    signal?: AbortSignal,
  ): Promise<DeviceEvent[]> {
    const params: Record<string, string | number> = {};
    if (query.event_key) params.event_key = query.event_key;
    if (query.start !== undefined) params.start = iso(query.start);
    if (query.end !== undefined) params.end = iso(query.end);
    if (query.limit !== undefined) params.limit = query.limit;
    const { data } = await api.get<ApiList<DeviceEvent>>(
      `/devices/${id}/events`,
      { params, signal },
    );
    return data.items;
  },

  async timeline(
    id: number,
    limit: number = TIMELINE_LIMIT,
    signal?: AbortSignal,
  ): Promise<TimelineEntry[]> {
    const { data } = await api.get<ApiList<TimelineEntry>>(
      `/devices/${id}/timeline`,
      { params: { limit }, signal },
    );
    return data.items;
  },

  async commands(id: number, signal?: AbortSignal): Promise<Command[]> {
    const { data } = await api.get<ApiList<Command>>(`/devices/${id}/commands`, {
      signal,
    });
    return data.items;
  },

  async createCommand(
    id: number,
    body: CommandCreateBody,
    idempotencyKey: string,
    signal?: AbortSignal,
  ): Promise<Command> {
    const { data } = await api.post<Command>(`/devices/${id}/commands`, body, {
      headers: { "Idempotency-Key": idempotencyKey },
      signal,
    });
    return data;
  },

  async command(id: number, signal?: AbortSignal): Promise<Command> {
    const { data } = await api.get<Command>(`/commands/${id}`, { signal });
    return data;
  },

  async cancelCommand(id: number, signal?: AbortSignal): Promise<Command> {
    const { data } = await api.post<Command>(`/commands/${id}/cancel`, null, {
      signal,
    });
    return data;
  },

  async tags(id: number, signal?: AbortSignal): Promise<Tag[]> {
    const { data } = await api.get<ApiList<Tag>>(`/devices/${id}/tags`, {
      signal,
    });
    return data.items;
  },

  async addTag(
    id: number,
    tag: TagInput,
    signal?: AbortSignal,
  ): Promise<Tag> {
    const { data } = await api.post<Tag>(`/devices/${id}/tags`, tag, {
      signal,
    });
    return data;
  },

  async updateTag(
    id: number,
    key: string,
    tag: TagValueInput,
    signal?: AbortSignal,
  ): Promise<Tag> {
    // The backend requires the body key to match the path key; sending both
    // from one argument keeps the two from drifting apart.
    const { data } = await api.put<Tag>(
      `/devices/${id}/tags/${encodeURIComponent(key)}`,
      { key, value: tag.value },
      { signal },
    );
    return data;
  },

  async removeTag(
    id: number,
    key: string,
    signal?: AbortSignal,
  ): Promise<void> {
    await api.delete(`/devices/${id}/tags/${encodeURIComponent(key)}`, {
      signal,
    });
  },

  async points(id: number, signal?: AbortSignal): Promise<Point[]> {
    const { data } = await api.get<ApiList<Point>>(`/devices/${id}/points`, {
      signal,
    });
    return data.items;
  },

  async addPoint(
    id: number,
    body: PointCreateBody,
    signal?: AbortSignal,
  ): Promise<Point> {
    const { data } = await api.post<Point>(`/devices/${id}/points`, body, {
      signal,
    });
    return data;
  },

  /** Bulk-create points on one device from a mapped CSV. */
  async importPoints(
    id: number,
    body: PointImportBody,
  ): Promise<ImportBatch> {
    const { data } = await api.post<ImportBatch>(
      `/devices/${id}/points/import`,
      body,
    );
    return data;
  },
};

export const sitesApi = {
  async list(signal?: AbortSignal): Promise<Site[]> {
    const { data } = await api.get<ApiList<Site>>("/sites", { signal });
    return data.items;
  },
};
