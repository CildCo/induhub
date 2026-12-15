import { api } from "./client";

export interface RetentionSettings {
  raw_days: number;
  aggregate_days: number;
  report_days: number;
  audit_days: number;
  enabled: boolean;
  configured: boolean;
}

export interface PlatformHealth {
  time: string;
  workers: Array<{
    worker_id: string;
    started_at: string;
    last_seen_at: string;
    age_seconds: number;
    stale: boolean;
    sweeps: Record<string, { ok?: boolean; duration_ms?: number; at?: string }>;
  }>;
  deliveries: Record<string, number>;
  instances: Record<string, number>;
  outbox_pending: number;
  active_alarms: number;
  sla_overdue: number;
}

export const systemApi = {
  async platformHealth(): Promise<PlatformHealth> {
    const { data } = await api.get<PlatformHealth>("/system/platform-health");
    return data;
  },
  async retention(): Promise<RetentionSettings> {
    const { data } = await api.get<RetentionSettings>("/system/retention");
    return data;
  },
  async updateRetention(body: {
    raw_days: number;
    aggregate_days: number;
    report_days: number;
    audit_days: number;
    enabled: boolean;
  }): Promise<RetentionSettings> {
    const { data } = await api.put<RetentionSettings>(
      "/system/retention",
      body,
    );
    return data;
  },
};
