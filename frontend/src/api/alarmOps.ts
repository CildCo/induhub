import { api } from "./client";

export interface MaintenanceWindow {
  id: number;
  name: string;
  starts_at: string;
  ends_at: string;
  scope_type: "tenant" | "device" | "group" | "site" | "product";
  scope_id: number | null;
  write_policy: "allow" | "block" | "approval";
  enabled: boolean;
}

export interface EscalationLevel {
  level: number;
  after_minutes: number;
  channel_ids: number[];
  severities: string[];
  use_on_call: boolean;
}

export interface EscalationPolicy {
  id: number;
  name: string;
  after_minutes: number;
  channel_ids: number[];
  severities: string[];
  levels: EscalationLevel[];
  enabled: boolean;
}

export interface OnCallSchedule {
  id: number;
  name: string;
  user_id: number | null;
  channel_ids: number[];
  starts_at: string;
  ends_at: string;
  enabled: boolean;
}

export interface ChannelOption {
  id: number;
  name: string;
}

export interface DeliverySummary {
  hours: number;
  total: number;
  by_status: Record<string, number>;
  by_channel: Array<{ id: number; name: string; counts: Record<string, number> }>;
  recent_failures: Array<{
    id: number;
    alarm_id: number;
    channel: string;
    attempts: number;
    error: string | null;
    created_at: string;
    message: string;
  }>;
}

export const alarmOpsApi = {
  async windows(): Promise<MaintenanceWindow[]> {
    const { data } = await api.get<{ items: MaintenanceWindow[] }>(
      "/alarm-ops/maintenance-windows",
    );
    return data.items;
  },
  async createWindow(body: {
    name: string;
    starts_at: string;
    ends_at: string;
    scope_type: MaintenanceWindow["scope_type"];
    scope_id: number | null;
    write_policy: MaintenanceWindow["write_policy"];
    enabled: boolean;
  }) {
    const { data } = await api.post<MaintenanceWindow>(
      "/alarm-ops/maintenance-windows",
      body,
    );
    return data;
  },
  async updateWindow(
    id: number,
    body: Partial<{
      name: string;
      starts_at: string;
      ends_at: string;
      scope_type: MaintenanceWindow["scope_type"];
      scope_id: number | null;
      write_policy: MaintenanceWindow["write_policy"];
      enabled: boolean;
    }>,
  ) {
    const { data } = await api.put<MaintenanceWindow>(
      `/alarm-ops/maintenance-windows/${id}`,
      body,
    );
    return data;
  },
  async deleteWindow(id: number) {
    await api.delete(`/alarm-ops/maintenance-windows/${id}`);
  },
  async policies(): Promise<EscalationPolicy[]> {
    const { data } = await api.get<{ items: EscalationPolicy[] }>(
      "/alarm-ops/escalations",
    );
    return data.items;
  },
  async createPolicy(body: {
    name: string;
    levels: Array<{
      after_minutes: number;
      channel_ids: number[];
      severities: string[];
      use_on_call: boolean;
    }>;
    enabled: boolean;
  }) {
    const { data } = await api.post<EscalationPolicy>(
      "/alarm-ops/escalations",
      body,
    );
    return data;
  },
  async updatePolicy(
    id: number,
    body: Partial<{
      name: string;
      levels: Array<{
        after_minutes: number;
        channel_ids: number[];
        severities: string[];
        use_on_call: boolean;
      }>;
      enabled: boolean;
    }>,
  ) {
    const { data } = await api.put<EscalationPolicy>(
      `/alarm-ops/escalations/${id}`,
      body,
    );
    return data;
  },
  async deletePolicy(id: number) {
    await api.delete(`/alarm-ops/escalations/${id}`);
  },
  async onCall(): Promise<OnCallSchedule[]> {
    const { data } = await api.get<{ items: OnCallSchedule[] }>(
      "/alarm-ops/on-call",
    );
    return data.items;
  },
  async createOnCall(body: {
    name: string;
    channel_ids: number[];
    starts_at: string;
    ends_at: string;
    enabled: boolean;
  }) {
    const { data } = await api.post<OnCallSchedule>(
      "/alarm-ops/on-call",
      body,
    );
    return data;
  },
  async updateOnCall(
    id: number,
    body: Partial<{
      name: string;
      channel_ids: number[];
      starts_at: string;
      ends_at: string;
      enabled: boolean;
    }>,
  ) {
    const { data } = await api.put<OnCallSchedule>(
      `/alarm-ops/on-call/${id}`,
      body,
    );
    return data;
  },
  async deleteOnCall(id: number) {
    await api.delete(`/alarm-ops/on-call/${id}`);
  },
  async deliverySummary(hours = 24): Promise<DeliverySummary> {
    const { data } = await api.get<DeliverySummary>(
      "/notification-deliveries/summary",
      { params: { hours } },
    );
    return data;
  },
  async channels(): Promise<ChannelOption[]> {
    const { data } = await api.get<{ items: ChannelOption[] }>(
      "/notification-channels",
      { params: { page_size: 100 } },
    );
    return data.items;
  },
};
