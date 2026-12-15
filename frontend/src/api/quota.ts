import { api } from "./client";

/**
 * Tenant quota contract. Every limit is nullable; `null` means the tenant has
 * no cap for that resource. Usage counts are committed rows, not estimates.
 */
export interface QuotaLimits {
  max_devices: number | null;
  max_users: number | null;
  max_dashboards: number | null;
  max_readings_per_day: number | null;
}

export interface QuotaUsage {
  devices: number;
  users: number;
  dashboards: number;
  readings_today: number;
}

export interface QuotaOverview {
  limits: QuotaLimits;
  usage: QuotaUsage;
}

export const quotaApi = {
  /** Current tenant limits and usage (`quota.quota.read`). */
  async getOverview(signal?: AbortSignal): Promise<QuotaOverview> {
    const { data } = await api.get<QuotaOverview>("/quota", { signal });
    return data;
  },

  /** Platform-admin read of another tenant's limits. */
  async getTenantLimits(
    tenantId: number,
    signal?: AbortSignal,
  ): Promise<QuotaLimits> {
    const { data } = await api.get<QuotaLimits>(
      `/platform/tenants/${tenantId}/quota`,
      { signal },
    );
    return data;
  },

  /**
   * Platform-admin full replacement. All four fields are sent; `null` clears
   * that limit.
   */
  async setTenantLimits(
    tenantId: number,
    limits: QuotaLimits,
  ): Promise<QuotaLimits> {
    const { data } = await api.put<QuotaLimits>(
      `/platform/tenants/${tenantId}/quota`,
      limits,
    );
    return data;
  },
};
