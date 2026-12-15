import { api } from "./client";

/**
 * Device packages: a manifest of product, devices, points, dashboard and rules
 * that can be installed into the current tenant with one call.
 *
 * List rows are summaries (no manifest); `get` returns the full package. The
 * install endpoint skips any entity whose code already exists and reports the
 * outcome instead of failing the whole request.
 */

export interface DevicePackageProduct {
  code: string;
  name: string;
  thing_model?: Record<string, unknown>;
}

export interface DevicePackageDevice {
  code: string;
  name: string;
  site_code?: string | null;
}

export interface DevicePackagePoint {
  code: string;
  name: string;
  data_type?: string;
  unit?: string | null;
}

export interface DevicePackageManifest {
  product: DevicePackageProduct;
  devices?: DevicePackageDevice[];
  points?: DevicePackagePoint[];
  dashboard?: Record<string, unknown> | null;
  rules?: Record<string, unknown>[];
}

export interface DevicePackageSummary {
  id: number;
  code: string;
  name: string;
  description: string;
  device_count: number;
  point_count: number;
  has_dashboard: boolean;
  rule_count: number;
  created_at: string;
}

export interface DevicePackage extends DevicePackageSummary {
  manifest: DevicePackageManifest;
  created_by: number | null;
}

export interface DevicePackageList {
  items: DevicePackageSummary[];
  total: number;
  page: number;
  limit: number;
}

export interface DevicePackageCreateBody {
  code: string;
  name: string;
  description?: string;
  manifest: Record<string, unknown>;
}

export interface DevicePackageInstallBody {
  site_id?: number | null;
}

export interface DevicePackageInstallCreated {
  product_id: number | null;
  device_ids: number[];
  point_count: number;
  dashboard_id: number | null;
  rule_ids: number[];
}

/** One existing entity the installer refused to overwrite. */
export interface DevicePackageSkipped {
  type: string;
  code?: string;
  name?: string;
  device_code?: string;
  reason?: string;
}

/** One entity the installer could not create. */
export interface DevicePackageInstallError {
  type: string;
  code?: string;
  name?: string;
  device_code?: string;
  error: string;
  error_code?: string;
}

export interface DevicePackageInstallResult {
  created: DevicePackageInstallCreated;
  skipped: DevicePackageSkipped[];
  errors: DevicePackageInstallError[];
}

export const devicePackagesApi = {
  async list(
    page = 1,
    limit = 50,
    signal?: AbortSignal,
  ): Promise<DevicePackageList> {
    const { data } = await api.get<DevicePackageList>("/device-packages", {
      params: { page, limit },
      signal,
    });
    return data;
  },

  async get(id: number, signal?: AbortSignal): Promise<DevicePackage> {
    const { data } = await api.get<DevicePackage>(
      `/device-packages/${id}`,
      { signal },
    );
    return data;
  },

  async create(body: DevicePackageCreateBody): Promise<DevicePackage> {
    const { data } = await api.post<DevicePackage>("/device-packages", body);
    return data;
  },

  async remove(id: number): Promise<void> {
    await api.delete(`/device-packages/${id}`);
  },

  async install(
    id: number,
    body: DevicePackageInstallBody = {},
    signal?: AbortSignal,
  ): Promise<DevicePackageInstallResult> {
    const { data } = await api.post<DevicePackageInstallResult>(
      `/device-packages/${id}/install`,
      body,
      { signal },
    );
    return data;
  },
};
