import { api } from "./client";

/** Rules, alarms and notification-channel console surface. */

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  limit: number;
}

export type Severity = "info" | "warning" | "critical";
export type TriggerType = "telemetry" | "event" | "shadow" | "command";
export type ConditionLogic = "all" | "any";
export type ConditionOp =
  | "eq"
  | "ne"
  | "gt"
  | "gte"
  | "lt"
  | "lte"
  | "exists"
  | "in"
  | "contains";

export interface RuleTrigger {
  type: TriggerType;
  device_ids: number[];
  group_id: number | null;
  tag_key: string | null;
  tag_value: string | null;
  point_code: string | null;
  event_key: string | null;
  service: string | null;
}

export interface RuleConditionItem {
  field: string;
  op: ConditionOp;
  value: unknown;
}

export interface RuleCondition {
  logic: ConditionLogic;
  conditions: RuleConditionItem[];
  labels: Record<string, string>;
  window_seconds?: null;
  min_count?: null;
}

export interface AlarmAction {
  type: "alarm";
  severity: Severity;
  message: string;
}

export interface NotifyAction {
  type: "notify";
  channel_ids: number[];
}

export type RuleAction = AlarmAction | NotifyAction;

export interface Rule {
  id: number;
  name: string;
  note: string | null;
  enabled: boolean;
  trigger: RuleTrigger;
  condition: RuleCondition;
  actions: RuleAction[];
  severity: Severity;
  merge_window_minutes?: number;
  merge_threshold?: number;
  summary?: string;
  created_at: string;
  created_by: number | null;
  updated_at: string;
}

/** Full replacement payload accepted by POST/PUT `/rules`. */
export interface RulePayload {
  name: string;
  note: string | null;
  enabled: boolean;
  trigger: RuleTrigger;
  condition: RuleCondition;
  actions: RuleAction[];
  severity: Severity;
  merge_window_minutes?: number;
  merge_threshold?: number;
}

export interface ConditionResult {
  field: string;
  op: string;
  matched: boolean;
  expected?: unknown;
  actual?: unknown;
}

export interface RuleTestAction {
  type: string;
  summary: string;
}

export interface RuleTestResult {
  matched: boolean;
  conditions: ConditionResult[];
  message: string;
  trigger_matched: boolean;
  note: string | null;
  actions: RuleTestAction[];
  would_create_alarm: boolean;
  side_effects: boolean;
  summary: string;
  affected_devices: Array<{ id: number; code: string; name: string }>;
}

export interface RuleSimulatePayload {
  rule: RulePayload;
  context: Record<string, unknown>;
  device_id?: number | null;
}

export interface RuleExecution {
  device_id: number | null;
  matched: boolean;
  error: string | null;
  created_at: string;
  summary: Record<string, unknown>;
}

export interface RuleExecutionDetail extends RuleExecution {
  id: number;
  rule_id: number;
}

export interface RuleListParams {
  enabled?: boolean;
  trigger_type?: TriggerType;
  severity?: Severity;
  page?: number;
  limit?: number;
}

export type AlarmStatus = "active" | "acknowledged" | "silenced" | "resolved";

export type AlarmStatusFilter = AlarmStatus | "open";

export interface Alarm {
  id: number;
  rule_id: number;
  device_id: number;
  asset_id?: number | null;
  asset_name?: string | null;
  rule_name?: string | null;
  device_code?: string | null;
  device_name?: string | null;
  severity: Severity;
  status: AlarmStatus;
  message: string;
  labels: Record<string, string>;
  first_triggered_at: string;
  last_triggered_at: string;
  count: number;
  acknowledged_by: number | null;
  acknowledged_at: string | null;
  silenced_until: string | null;
  resolved_at: string | null;
  assigned_to?: number | null;
  assigned_by?: number | null;
  assigned_at?: string | null;
  assignee_name?: string | null;
  sla_due_at?: string | null;
  age_seconds?: number;
  overdue?: boolean;
  created_at: string;
}

export interface AlarmAssigneeGroup {
  assigned_to: number | null;
  assignee_name: string | null;
  total: number;
  critical: number;
  overdue: number;
  oldest_at: string | null;
}

export interface AlarmSummary {
  active: number;
  acknowledged: number;
  silenced: number;
  critical: number;
  overdue: number;
  unassigned: number;
  mine: number;
  oldest_active_at: string | null;
  by_assignee: AlarmAssigneeGroup[];
}

export interface AlarmBulkResult {
  updated: number;
  skipped: Array<{ id: number; code: string; message: string }>;
}

export interface AlarmEvent {
  id: number;
  type: string;
  actor_id: number | null;
  message: string | null;
  created_at: string;
}

export interface AlarmDetail extends Alarm {
  events: AlarmEvent[];
}

export type DeliveryStatus = "pending" | "sent" | "failed";

export interface AlarmDelivery {
  id: number;
  channel_id: number;
  channel_name: string;
  status: DeliveryStatus;
  attempts: number;
  last_error: string | null;
  next_attempt_at: string;
  sent_at: string | null;
  created_at: string;
}

export interface AlarmDeliveryList {
  items: AlarmDelivery[];
}

export interface AlarmListParams {
  status?: AlarmStatusFilter;
  severity?: Severity;
  device_id?: number;
  asset_id?: number;
  assigned_to?: number;
  unassigned?: boolean;
  overdue?: boolean;
  q?: string;
  sort?: "recent" | "severity" | "oldest" | "sla";
  page?: number;
  limit?: number;
}

export interface AlarmEventPage {
  items: AlarmEvent[];
  total: number;
  page: number;
  limit: number;
}

export type ChannelType = "webhook" | "email";

export interface ChannelSummary {
  kind: ChannelType;
  host?: string | null;
  path_configured?: boolean;
  method?: string;
  headers_configured?: boolean;
  recipients?: string[];
  subject?: string | null;
  unavailable?: boolean;
}

export interface ChannelTemplate {
  subject?: string;
  body?: string;
}

export interface Channel {
  id: number;
  name: string;
  type: ChannelType;
  enabled: boolean;
  template?: ChannelTemplate;
  created_at: string;
  summary: ChannelSummary;
}

export interface WebhookConfig {
  url: string;
  headers?: Record<string, string>;
  method?: "POST" | "PUT" | "PATCH";
}

export interface EmailConfig {
  to: string[];
  subject?: string;
}

export interface ChannelPayload {
  name: string;
  type: ChannelType;
  config: WebhookConfig | EmailConfig;
  template?: ChannelTemplate;
  enabled: boolean;
}

export interface ChannelPatch {
  name?: string;
  enabled?: boolean;
  config?: WebhookConfig | EmailConfig;
  template?: ChannelTemplate;
}

export interface ChannelTestResult {
  sent: boolean;
  error: string | null;
}

export interface ChannelListParams {
  type?: ChannelType;
  enabled?: boolean;
  page?: number;
  limit?: number;
}

function paramsFrom<T extends object>(value: T): Record<string, unknown> {
  return Object.fromEntries(
    Object.entries(value).filter(([, item]) => item !== undefined),
  );
}

export const rulesApi = {
  async list(
    params: RuleListParams = {},
    signal?: AbortSignal,
  ): Promise<Page<Rule>> {
    const { data } = await api.get<Page<Rule>>("/rules", {
      params: paramsFrom(params),
      signal,
    });
    return data;
  },
  async get(id: number, signal?: AbortSignal): Promise<Rule> {
    const { data } = await api.get<Rule>(`/rules/${id}`, { signal });
    return data;
  },
  async create(payload: RulePayload): Promise<Rule> {
    const { data } = await api.post<Rule>("/rules", payload);
    return data;
  },
  async update(id: number, payload: RulePayload): Promise<Rule> {
    const { data } = await api.put<Rule>(`/rules/${id}`, payload);
    return data;
  },
  async delete(id: number): Promise<void> {
    await api.delete(`/rules/${id}`);
  },
  async simulate(
    payload: RuleSimulatePayload,
    signal?: AbortSignal,
  ): Promise<RuleTestResult> {
    const { data } = await api.post<RuleTestResult>(
      "/rules/simulate",
      payload,
      { signal },
    );
    return data;
  },
  async test(
    id: number,
    context: Record<string, unknown>,
    signal?: AbortSignal,
  ): Promise<RuleTestResult> {
    const { data } = await api.post<RuleTestResult>(
      `/rules/${id}/test`,
      { context },
      { signal },
    );
    return data;
  },
  async executions(
    id: number,
    page = 1,
    limit = 20,
    signal?: AbortSignal,
  ): Promise<Page<RuleExecution>> {
    const { data } = await api.get<Page<RuleExecution>>(
      `/rules/${id}/executions`,
      { params: { page, limit }, signal },
    );
    return data;
  },
  async execution(
    id: number,
    executionId: number,
    signal?: AbortSignal,
  ): Promise<RuleExecutionDetail> {
    const { data } = await api.get<RuleExecutionDetail>(
      `/rules/${id}/executions/${executionId}`,
      { signal },
    );
    return data;
  },
};

export const alarmsApi = {
  async list(
    params: AlarmListParams = {},
    signal?: AbortSignal,
  ): Promise<Page<Alarm>> {
    const { data } = await api.get<Page<Alarm>>("/alarms", {
      params: paramsFrom(params),
      signal,
    });
    return data;
  },
  async get(id: number, signal?: AbortSignal): Promise<AlarmDetail> {
    const { data } = await api.get<AlarmDetail>(`/alarms/${id}`, { signal });
    return data;
  },
  async events(
    id: number,
    page = 1,
    limit = 20,
    signal?: AbortSignal,
  ): Promise<AlarmEventPage> {
    const { data } = await api.get<AlarmEventPage>(`/alarms/${id}/events`, {
      params: { page, limit },
      signal,
    });
    return data;
  },
  async deliveries(
    id: number,
    signal?: AbortSignal,
  ): Promise<AlarmDeliveryList> {
    const { data } = await api.get<AlarmDeliveryList>(
      `/alarms/${id}/deliveries`,
      { signal },
    );
    return data;
  },
  async ack(id: number): Promise<Alarm> {
    const { data } = await api.post<Alarm>(`/alarms/${id}/ack`);
    return data;
  },
  async resolve(id: number): Promise<Alarm> {
    const { data } = await api.post<Alarm>(`/alarms/${id}/resolve`);
    return data;
  },
  async silence(id: number, until: string): Promise<Alarm> {
    const { data } = await api.post<Alarm>(`/alarms/${id}/silence`, {
      until,
    });
    return data;
  },
  async assign(id: number, userId: number | null): Promise<Alarm> {
    const { data } = await api.post<Alarm>(`/alarms/${id}/assign`, {
      user_id: userId,
    });
    return data;
  },
  async note(id: number, message: string): Promise<AlarmEvent> {
    const { data } = await api.post<AlarmEvent>(`/alarms/${id}/notes`, {
      message,
    });
    return data;
  },
  async summary(signal?: AbortSignal): Promise<AlarmSummary> {
    const { data } = await api.get<AlarmSummary>("/alarms/summary", {
      signal,
    });
    return data;
  },
  async bulkAck(ids: number[]): Promise<AlarmBulkResult> {
    const { data } = await api.post<AlarmBulkResult>("/alarms/bulk-ack", {
      ids,
    });
    return data;
  },
  async bulkResolve(ids: number[]): Promise<AlarmBulkResult> {
    const { data } = await api.post<AlarmBulkResult>(
      "/alarms/bulk-resolve",
      { ids },
    );
    return data;
  },
  async bulkAssign(
    ids: number[],
    userId: number | null,
  ): Promise<AlarmBulkResult> {
    const { data } = await api.post<AlarmBulkResult>("/alarms/bulk-assign", {
      ids,
      user_id: userId,
    });
    return data;
  },
};

export const channelsApi = {
  async list(
    params: ChannelListParams = {},
    signal?: AbortSignal,
  ): Promise<Page<Channel>> {
    const { data } = await api.get<Page<Channel>>("/notification-channels", {
      params: paramsFrom(params),
      signal,
    });
    return data;
  },
  async get(id: number, signal?: AbortSignal): Promise<Channel> {
    const { data } = await api.get<Channel>(`/notification-channels/${id}`, {
      signal,
    });
    return data;
  },
  async create(payload: ChannelPayload): Promise<Channel> {
    const { data } = await api.post<Channel>(
      "/notification-channels",
      payload,
    );
    return data;
  },
  async update(id: number, payload: ChannelPayload): Promise<Channel> {
    const { data } = await api.put<Channel>(
      `/notification-channels/${id}`,
      payload,
    );
    return data;
  },
  async patch(id: number, payload: ChannelPatch): Promise<Channel> {
    const { data } = await api.patch<Channel>(
      `/notification-channels/${id}`,
      payload,
    );
    return data;
  },
  async delete(id: number): Promise<void> {
    await api.delete(`/notification-channels/${id}`);
  },
  async test(id: number): Promise<ChannelTestResult> {
    const { data } = await api.post<ChannelTestResult>(
      `/notification-channels/${id}/test`,
    );
    return data;
  },
};
