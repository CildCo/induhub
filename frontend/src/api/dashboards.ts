import { api } from "./client";
import type { LatestReading, SeriesItem } from "./client";
import type { AssetAttribute } from "./d3";

/** Tenant dashboard documents, sharing and the unauthenticated share reads. */

export interface DashboardLayout {
  columns: number;
  rowHeight: number;
  gap: number;
  time_window?: { range: "1h" | "24h" | "7d" | "30d" };
  theme?: "light" | "control";
  mode?: "grid" | "scada";
  responsive?: boolean;
  [key: string]: unknown;
}

export interface DashboardWidget {
  id: string;
  type: string;
  title?: string;
  x: number;
  y: number;
  w: number;
  h: number;
  config?: Record<string, unknown>;
  [key: string]: unknown;
}

export interface DashboardVariable {
  key: string;
  type: "device" | "point" | "site";
  default: number | string;
  label?: string;
  [key: string]: unknown;
}

export interface DashboardEntity {
  key: string;
  name?: string;
  selector: {
    type: "device" | "site" | "product" | "group" | "tag";
    id?: number;
    key?: string;
    value?: string;
  };
}

export interface ResolvedDashboardEntity extends DashboardEntity {
  device_ids: number[];
}

/** List rows omit the document body and the share token. */
export interface DashboardSummary {
  id: number;
  code: string;
  name: string;
  description: string;
  widget_count: number;
  version: number;
  is_public: boolean;
  is_template: boolean;
  created_at: string;
  updated_at: string;
}

export interface Dashboard {
  id: number;
  code: string;
  name: string;
  description: string;
  layout: DashboardLayout;
  widgets: DashboardWidget[];
  variables: DashboardVariable[];
  entities: DashboardEntity[];
  version: number;
  is_public: boolean;
  is_template: boolean;
  created_by: number | null;
  created_at: string;
  updated_at: string;
}

export interface DashboardList {
  items: DashboardSummary[];
  total: number;
  page: number;
  limit: number;
}

export interface DashboardListParams {
  q?: string;
  /** `true` lists templates only, `false` lists boards only. */
  template?: boolean;
  page?: number;
  limit?: number;
}

export interface DashboardPayload {
  code: string;
  name: string;
  description?: string;
  layout?: DashboardLayout;
  widgets?: DashboardWidget[];
  variables?: DashboardVariable[];
  entities?: DashboardEntity[];
  is_template?: boolean;
}

/** PUT is a versioned partial update: `version` must be the one last read. */
export type DashboardUpdatePayload = Partial<DashboardPayload> & {
  version: number;
};

export interface DashboardShare {
  token: string;
  url_path: string;
}

export interface DashboardExport {
  blob: Blob;
  filename: string;
}

export interface PublicDashboard {
  id: number;
  code: string;
  name: string;
  description: string;
  layout: DashboardLayout;
  widgets: DashboardWidget[];
  variables: DashboardVariable[];
  entities: DashboardEntity[];
  version: number;
  updated_at: string;
}

export type SeriesResolution = "auto" | "raw" | "1m" | "1h" | "1d";
export type SeriesAggregation = "avg" | "min" | "max" | "count";

export interface PublicSeriesParams {
  device_id: number;
  point_code: string;
  start: string;
  end: string;
  limit?: number;
  resolution?: SeriesResolution;
  agg?: SeriesAggregation;
}

export interface PublicSeriesResponse {
  items: SeriesItem[];
  resolution: string;
  agg: string;
}

export interface PublicLatestResponse {
  items: LatestReading[];
}

export interface PublicAlarm {
  id: number;
  device_id: number;
  severity: string;
  status: string;
  message: string;
  labels: Record<string, string>;
  first_triggered_at: string;
  last_triggered_at: string;
  count: number;
}

export interface PublicAlarmList {
  items: PublicAlarm[];
}

export interface PublicAlarmParams {
  status?: string;
  limit?: number;
}

export const DEFAULT_DASHBOARD_LAYOUT: DashboardLayout = {
  columns: 12,
  rowHeight: 80,
  gap: 12,
};

function paramsFrom<T extends object>(value: T): Record<string, unknown> {
  return Object.fromEntries(
    Object.entries(value).filter(([, item]) => item !== undefined),
  );
}

export const dashboardsApi = {
  async list(
    params: DashboardListParams = {},
    signal?: AbortSignal,
  ): Promise<DashboardList> {
    const { data } = await api.get<DashboardList>("/dashboards", {
      params: paramsFrom(params),
      signal,
    });
    return data;
  },
  async get(id: number, signal?: AbortSignal): Promise<Dashboard> {
    const { data } = await api.get<Dashboard>(`/dashboards/${id}`, { signal });
    return data;
  },
  async entities(
    id: number,
    signal?: AbortSignal,
  ): Promise<ResolvedDashboardEntity[]> {
    const { data } = await api.get<{ items: ResolvedDashboardEntity[] }>(
      `/dashboards/${id}/entities`,
      { signal },
    );
    return data.items;
  },
  async create(payload: DashboardPayload): Promise<Dashboard> {
    const { data } = await api.post<Dashboard>("/dashboards", payload);
    return data;
  },
  async update(
    id: number,
    payload: DashboardUpdatePayload,
  ): Promise<Dashboard> {
    const { data } = await api.put<Dashboard>(`/dashboards/${id}`, payload);
    return data;
  },
  async remove(id: number): Promise<void> {
    await api.delete(`/dashboards/${id}`);
  },
  async duplicate(id: number): Promise<Dashboard> {
    const { data } = await api.post<Dashboard>(`/dashboards/${id}/duplicate`);
    return data;
  },
  async share(id: number): Promise<DashboardShare> {
    const { data } = await api.post<DashboardShare>(
      `/dashboards/${id}/share`,
    );
    return data;
  },
  async revoke(id: number): Promise<Dashboard> {
    const { data } = await api.post<Dashboard>(
      `/dashboards/${id}/share/revoke`,
    );
    return data;
  },
  async export(id: number): Promise<DashboardExport> {
    const response = await api.get<Blob>(`/dashboards/${id}/export`, {
      responseType: "blob",
    });
    const disposition = response.headers["content-disposition"] as
      | string
      | undefined;
    const match = disposition?.match(/filename="?([^";]+)"?/i);
    return {
      blob: response.data,
      filename: match?.[1] ?? `dashboard-${id}.json`,
    };
  },
  async import(payload: Record<string, unknown>): Promise<Dashboard> {
    const { data } = await api.post<Dashboard>("/dashboards/import", payload);
    return data;
  },
  async publicGet(token: string, signal?: AbortSignal): Promise<PublicDashboard> {
    const { data } = await api.get<PublicDashboard>(
      `/public/dashboards/${encodeURIComponent(token)}`,
      { signal },
    );
    return data;
  },
  async publicEntities(
    token: string,
    signal?: AbortSignal,
  ): Promise<ResolvedDashboardEntity[]> {
    const { data } = await api.get<{ items: ResolvedDashboardEntity[] }>(
      `/public/dashboards/${encodeURIComponent(token)}/entities`,
      { signal },
    );
    return data.items;
  },
  async publicSeries(
    token: string,
    params: PublicSeriesParams,
    signal?: AbortSignal,
  ): Promise<PublicSeriesResponse> {
    const { data } = await api.get<PublicSeriesResponse>(
      `/public/dashboards/${encodeURIComponent(token)}/series`,
      { params: paramsFrom(params), signal },
    );
    return data;
  },
  async publicLatest(
    token: string,
    deviceId: number,
    signal?: AbortSignal,
  ): Promise<PublicLatestResponse> {
    const { data } = await api.get<PublicLatestResponse>(
      `/public/dashboards/${encodeURIComponent(token)}/latest`,
      { params: { device_id: deviceId }, signal },
    );
    return data;
  },
  async publicAlarms(
    token: string,
    params: PublicAlarmParams = {},
    signal?: AbortSignal,
  ): Promise<PublicAlarmList> {
    const { data } = await api.get<PublicAlarmList>(
      `/public/dashboards/${encodeURIComponent(token)}/alarms`,
      { params: paramsFrom(params), signal },
    );
    return data;
  },
  async publicAssetAttributes(
    token: string,
    assetId: number,
    signal?: AbortSignal,
  ): Promise<AssetAttribute[]> {
    const { data } = await api.get<{ items: AssetAttribute[] }>(
      `/public/dashboards/${encodeURIComponent(token)}/assets/${assetId}/attributes`,
      { signal },
    );
    return data.items;
  },
};
