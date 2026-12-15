import axios from "axios";

export const api = axios.create({ baseURL: "/api/v1" });

api.interceptors.request.use((config) => {
  const token = localStorage.getItem("induhub_token");
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      localStorage.removeItem("induhub_token");
      if (location.pathname !== "/login") {
        location.href = "/login";
      }
    }
    return Promise.reject(error);
  },
);

/* Typed shapes for the endpoints used by the Bento overview. They mirror the
   backend response schemas; optional/nullable fields stay explicit so the
   views never have to guess. */

export interface ApiList<T> {
  items: T[];
}

export interface PagedResponse<T> extends ApiList<T> {
  total: number;
  page: number;
  page_size: number;
}

export interface OverviewRecentDevice {
  id: number;
  code: string;
  name: string;
  connectivity_status: string;
}

export interface OverviewPayload {
  devices_total: number;
  devices_online: number;
  devices_offline: number;
  readings_total: number;
  recent_devices: OverviewRecentDevice[];
}

export interface Device {
  id: number;
  code: string;
  name: string;
  product_id: number;
  site_id: number | null;
  asset_id: number | null;
  lifecycle_status: string;
  connectivity_status: string;
  model_version_id: number | null;
}

export interface Site {
  id: number;
  code: string;
  name: string;
  timezone: string;
}

export interface AuditEvent {
  id: number;
  time: string;
  tenant_id: number | null;
  user_id: number | null;
  action: string;
  object_type: string | null;
  object_id: string | null;
  trace_id: string | null;
  result: string;
}

export interface DriverInstance {
  id: number;
  driver_id: number;
  site_id: number | null;
  edge_node_id: number | null;
  name: string;
  config: Record<string, unknown>;
  runtime?: "node-red" | "python";
  status: string;
  device_code?: string | null;
  collector_token_prefix?: string | null;
  collector_token?: string | null;
  node_package_ids?: number[];
  resources?: Record<string, string>;
  write_locked?: boolean;
  requires_deploy_approval?: boolean;
  log_retention_rows?: number | null;
  log_retention_days?: number | null;
  tag_count?: number;
  deploy_revision?: number;
  deployed_at?: string | null;
  last_test_ok?: boolean | null;
  last_test_error?: string | null;
  last_test_at?: string | null;
  created_at: string;
}

export interface DriverHealth {
  id: number;
  driver_instance_id: number;
  status: string;
  last_error: string | null;
  metrics: Record<string, unknown>;
  updated_at: string;
}

export interface Point {
  id: number;
  device_id: number;
  code: string;
  name: string;
  data_type: string;
  unit: string | null;
  range_min: number | null;
  range_max: number | null;
}

export interface LatestReading {
  point_code: string;
  point_name: string;
  unit: string | null;
  value: number | string | null;
  quality: number;
  device_ts: string | null;
  received_ts: string | null;
  age_seconds?: number | null;
  stale?: boolean;
}

export interface SeriesItem {
  time: string;
  value: number | string | null;
  quality: number;
}
