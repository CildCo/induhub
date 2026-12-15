import { api } from "./client";
import type { ApiList, DriverHealth, DriverInstance } from "./client";

export interface CollectorDriver {
  id: number;
  code: string;
  name: string;
  version: string;
  protocol: string;
  manifest: Record<string, unknown>;
}

export interface CollectorTag {
  id: number;
  driver_instance_id: number;
  name: string;
  comment: string | null;
  address: string;
  data_type: string;
  cycle_ms: number;
  acquisition_mode: string;
  access: string;
  point_code: string;
  scale: number;
  offset: number;
  byte_order: "big" | "little";
  word_order: "big" | "little";
  bit: number | null;
  deadband: number | null;
  timestamp_source: "collector" | "source";
  write_min: number | null;
  write_max: number | null;
  write_values: unknown[] | null;
  write_confirm: boolean;
  requires_approval: boolean;
  enabled: boolean;
  created_at: string;
}

export interface TagInterlock {
  id: number;
  tag_id: number;
  source_device_code: string | null;
  source_point_code: string;
  operator: "gt" | "gte" | "lt" | "lte" | "eq" | "ne";
  threshold: number;
  action: "block" | "approval";
  message: string;
  enabled: boolean;
  created_at: string;
}

export interface CollectorDiagnostics {
  instance: {
    id: number;
    name: string;
    status: string;
    device_code: string | null;
    deploy_revision: number;
    deployed_at: string | null;
  };
  tags: number;
  enabled_tags: number;
  device_code: string | null;
  health: DriverHealth | null;
  live: Array<{
    point_code: string;
    point_name: string;
    unit: string | null;
    value: number | string | null;
    quality: number;
    device_ts: string | null;
    received_ts: string | null;
  }>;
  logs: Array<{
    id: number;
    level: string;
    message: string;
    created_at: string;
  }>;
  last_test_ok: boolean | null;
  last_test_error: string | null;
  last_test_at: string | null;
}

export interface FlowNode {
  id: string;
  type: string;
  name?: string;
  label?: string;
  wires?: string[][];
  [key: string]: unknown;
}

export interface InstanceFlow {
  revision: string;
  protocol: string;
  nodes: FlowNode[];
}

export interface ExternalCollector {
  id: number;
  code: string;
  name: string;
  status: string;
  last_seen_at: string | null;
  created_at: string;
}

export interface DriverChannel {
  id: number;
  name: string;
  protocol: string;
  config: Record<string, unknown>;
  created_at: string;
  instance_count: number;
}

export interface CollectorSecret {
  collector: ExternalCollector;
  secret: string;
}

export interface TestCheck {
  key: string;
  label: string;
  status: "pass" | "fail" | "skip";
  message: string;
}

export interface TestResult {
  ok: boolean;
  message: string;
  tested_at: string;
  checks: TestCheck[];
}

export interface DeployPreview {
  ok: boolean;
  errors: Array<{ tag_id: number; tag_name: string; message: string }>;
  warnings: string[];
  enabled_tags: number;
  disabled_tags: number;
  points_created: number;
  points_reused: number;
  device_code: string | null;
  device_created: boolean;
  duplicate_addresses: string[];
}

export interface DiscoverPoint {
  address: number;
  value: number | string | null;
  label: string;
  node_id?: string | null;
  node_class?: string | null;
}

export interface DiscoverResult {
  protocol: string;
  supported: boolean;
  points: DiscoverPoint[];
  error: string | null;
}

export interface TraceEvent {
  id: number;
  direction: string;
  kind: string;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface TraceResult {
  enabled: boolean;
  retention_minutes: number;
  items: TraceEvent[];
}

export interface DeployHistoryItem {
  id: number;
  revision: number;
  deployed_by: number | null;
  deployed_at: string;
  rolled_back_from: number | null;
  tag_count: number;
  config_keys: string[];
}

export interface CommandInterlock {
  id: number;
  device_id: number;
  service: string;
  source_point_code: string;
  operator: "gt" | "gte" | "lt" | "lte" | "eq" | "ne";
  threshold: number;
  action: "block" | "approval";
  message: string;
  enabled: boolean;
  created_at: string;
}

export interface DriverWrite {
  id: number;
  write_id: string;
  driver_instance_id: number;
  tag_id: number;
  point_code: string;
  address: string;
  data_type: string;
  value: unknown;
  status: string;
  confirm: boolean;
  requested_by: number | null;
  approval_id: number | null;
  requested_at: string;
  expires_at: string;
  readback: unknown;
  error: string | null;
  completed_at: string | null;
}

export interface DeployDiffField {
  field: string;
  before: unknown;
  after: unknown;
}

export interface DeployTagSnapshot {
  id: number;
  name: string;
  address: string;
  data_type: string;
  cycle_ms: number;
  acquisition_mode: string;
  access: string;
  point_code: string;
  scale: number;
  offset: number;
  enabled: boolean;
}

export interface DeployDiff {
  has_snapshot: boolean;
  baseline_revision: number | null;
  baseline_deployed_at: string | null;
  current_tags: number;
  config_changes: Array<{ key: string; before: unknown; after: unknown }>;
  added: DeployTagSnapshot[];
  removed: DeployTagSnapshot[];
  changed: Array<{
    id: number;
    name: string;
    fields: DeployDiffField[];
  }>;
}

export const commandInterlocksApi = {
  async list(deviceId: number): Promise<CommandInterlock[]> {
    const { data } = await api.get<CommandInterlock[]>(
      `/devices/${deviceId}/command-interlocks`,
    );
    return data;
  },
  async create(
    deviceId: number,
    body: Omit<CommandInterlock, "id" | "device_id" | "created_at">,
  ): Promise<CommandInterlock> {
    const { data } = await api.post<CommandInterlock>(
      `/devices/${deviceId}/command-interlocks`,
      body,
    );
    return data;
  },
  async remove(deviceId: number, id: number): Promise<void> {
    await api.delete(`/devices/${deviceId}/command-interlocks/${id}`);
  },
};

export const collectorsApi = {
  async catalog(signal?: AbortSignal): Promise<CollectorDriver[]> {
    const { data } = await api.get<ApiList<CollectorDriver>>("/collector-catalog", {
      signal,
    });
    return data.items;
  },

  async ensureCatalog(): Promise<CollectorDriver[]> {
    const { data } = await api.post<ApiList<CollectorDriver>>(
      "/collector-catalog/ensure",
    );
    return data.items;
  },

  async instances(signal?: AbortSignal): Promise<DriverInstance[]> {
    const { data } = await api.get<ApiList<DriverInstance>>(
      "/driver-instances",
      { signal },
    );
    return data.items;
  },

  async channels(signal?: AbortSignal): Promise<DriverChannel[]> {
    const { data } = await api.get<ApiList<DriverChannel>>("/driver-channels", {
      signal,
    });
    return data.items;
  },

  async createChannel(body: {
    name: string;
    protocol: string;
    config: Record<string, unknown>;
  }): Promise<DriverChannel> {
    const { data } = await api.post<DriverChannel>("/driver-channels", body);
    return data;
  },

  async updateChannel(
    id: number,
    body: {
      name: string;
      protocol: string;
      config: Record<string, unknown>;
    },
  ): Promise<DriverChannel> {
    const { data } = await api.put<DriverChannel>(
      `/driver-channels/${id}`,
      body,
    );
    return data;
  },

  async deleteChannel(id: number): Promise<void> {
    await api.delete(`/driver-channels/${id}`);
  },

  async deleteInstance(id: number): Promise<void> {
    await api.delete(`/driver-instances/${id}`);
  },

  async rotateCollectorToken(id: number): Promise<{
    collector_token: string;
    collector_token_prefix: string;
    collector_token_rotated_at: string;
  }> {
    const { data } = await api.post(
      `/driver-instances/${id}/collector-token/rotate`,
    );
    return data;
  },

  async createInstance(body: {
    driver_id: number;
    name: string;
    device_code: string;
    site_id?: number | null;
    channel_id?: number | null;
    runtime?: "node-red" | "python";
    config: Record<string, unknown>;
  }): Promise<DriverInstance> {
    const { data } = await api.post<DriverInstance>("/driver-instances", body);
    return data;
  },

  async flow(
    instanceId: number,
    signal?: AbortSignal,
  ): Promise<InstanceFlow> {
    const { data } = await api.get<InstanceFlow>(
      `/driver-instances/${instanceId}/flow`,
      { signal },
    );
    return data;
  },

  async tags(instanceId: number, signal?: AbortSignal): Promise<CollectorTag[]> {
    const { data } = await api.get<ApiList<CollectorTag>>(
      `/driver-instances/${instanceId}/tags`,
      { signal },
    );
    return data.items;
  },

  async createTag(instanceId: number, body: Partial<CollectorTag>): Promise<CollectorTag> {
    const { data } = await api.post<CollectorTag>(
      `/driver-instances/${instanceId}/tags`,
      body,
    );
    return data;
  },

  async updateTag(
    instanceId: number,
    tagId: number,
    body: Partial<CollectorTag>,
  ): Promise<CollectorTag> {
    const { data } = await api.put<CollectorTag>(
      `/driver-instances/${instanceId}/tags/${tagId}`,
      body,
    );
    return data;
  },

  async deleteTag(instanceId: number, tagId: number): Promise<void> {
    await api.delete(`/driver-instances/${instanceId}/tags/${tagId}`);
  },

  async interlocks(
    instanceId: number,
    tagId: number,
    signal?: AbortSignal,
  ): Promise<TagInterlock[]> {
    const { data } = await api.get<TagInterlock[]>(
      `/driver-instances/${instanceId}/tags/${tagId}/interlocks`,
      { signal },
    );
    return data;
  },

  async createInterlock(
    instanceId: number,
    tagId: number,
    body: Omit<TagInterlock, "id" | "tag_id" | "created_at">,
  ): Promise<TagInterlock> {
    const { data } = await api.post<TagInterlock>(
      `/driver-instances/${instanceId}/tags/${tagId}/interlocks`,
      body,
    );
    return data;
  },

  async updateInterlock(
    instanceId: number,
    tagId: number,
    interlockId: number,
    body: Partial<Omit<TagInterlock, "id" | "tag_id" | "created_at">>,
  ): Promise<TagInterlock> {
    const { data } = await api.put<TagInterlock>(
      `/driver-instances/${instanceId}/tags/${tagId}/interlocks/${interlockId}`,
      body,
    );
    return data;
  },

  async deleteInterlock(
    instanceId: number,
    tagId: number,
    interlockId: number,
  ): Promise<void> {
    await api.delete(
      `/driver-instances/${instanceId}/tags/${tagId}/interlocks/${interlockId}`,
    );
  },

  async importTags(
    instanceId: number,
    rows: Array<Record<string, unknown>>,
  ): Promise<{ created: number; errors: Array<{ row: number; name?: string; error: string }> }> {
    const { data } = await api.post(
      `/driver-instances/${instanceId}/tags/import`,
      { rows },
    );
    return data as { created: number; errors: Array<{ row: number; name?: string; error: string }> };
  },

  async bulkTags(
    instanceId: number,
    body: { ids: number[]; cycle_ms?: number; access?: string; enabled?: boolean },
  ): Promise<number> {
    const { data } = await api.post<{ updated: number }>(
      `/driver-instances/${instanceId}/tags/bulk`,
      body,
    );
    return data.updated;
  },

  async deploy(instanceId: number) {
    const { data } = await api.post<{
      id: number;
      deploy_revision: number;
      status: string;
      device_code: string | null;
      device_created: boolean;
      points_created: number;
      tags: number;
    }>(`/driver-instances/${instanceId}/deploy`);
    return data;
  },

  async deployPreview(instanceId: number): Promise<DeployPreview> {
    const { data } = await api.post<DeployPreview>(
      `/driver-instances/${instanceId}/deploy/preview`,
    );
    return data;
  },

  async trace(instanceId: number): Promise<TraceResult> {
    const { data } = await api.get<TraceResult>(
      `/driver-instances/${instanceId}/trace`,
    );
    return data;
  },

  async setTrace(instanceId: number, enabled: boolean): Promise<boolean> {
    const { data } = await api.put<{ enabled: boolean }>(
      `/driver-instances/${instanceId}/trace`,
      { enabled },
    );
    return data.enabled;
  },

  async clearTrace(instanceId: number): Promise<void> {
    await api.delete(`/driver-instances/${instanceId}/trace`);
  },

  async deployDiff(instanceId: number): Promise<DeployDiff> {
    const { data } = await api.get<DeployDiff>(
      `/driver-instances/${instanceId}/deploy/diff`,
    );
    return data;
  },

  async deployHistory(instanceId: number): Promise<DeployHistoryItem[]> {
    const { data } = await api.get<ApiList<DeployHistoryItem>>(
      `/driver-instances/${instanceId}/deploy/history`,
    );
    return data.items;
  },

  async rollbackDeploy(instanceId: number, revision: number) {
    const { data } = await api.post(
      `/driver-instances/${instanceId}/deploy/rollback`,
      { revision },
    );
    return data;
  },

  async writes(instanceId: number): Promise<DriverWrite[]> {
    const { data } = await api.get<ApiList<DriverWrite>>(
      `/driver-instances/${instanceId}/writes`,
    );
    return data.items;
  },

  async createWrite(
    instanceId: number,
    body: {
      tag_id?: number;
      point_code?: string;
      value: unknown;
      confirm?: boolean;
      approval_id?: number | null;
    },
  ): Promise<DriverWrite> {
    const { data } = await api.post<DriverWrite>(
      `/driver-instances/${instanceId}/writes`,
      body,
    );
    return data;
  },

  async cancelWrite(instanceId: number, writeId: string): Promise<DriverWrite> {
    const { data } = await api.post<DriverWrite>(
      `/driver-instances/${instanceId}/writes/${writeId}/cancel`,
    );
    return data;
  },

  async setDeployApproval(instanceId: number, enabled: boolean) {
    const { data } = await api.put(
      `/driver-instances/${instanceId}/deploy-approval`,
      { enabled },
    );
    return data;
  },

  async setWriteLock(instanceId: number, enabled: boolean) {
    const { data } = await api.put(
      `/driver-instances/${instanceId}/write-lock`,
      { enabled },
    );
    return data;
  },

  async setLogRetention(instanceId: number, rows: number, days: number) {
    const { data } = await api.put(
      `/driver-instances/${instanceId}/log-retention`,
      { rows, days },
    );
    return data;
  },

  async switchRuntime(instanceId: number, runtime: "node-red" | "python") {
    const { data } = await api.put(
      `/driver-instances/${instanceId}/runtime`,
      { runtime },
    );
    return data;
  },
  async setResources(
    instanceId: number,
    body: {
      cpu_request: string;
      cpu_limit: string;
      memory_request: string;
      memory_limit: string;
    },
  ) {
    const { data } = await api.put(
      `/driver-instances/${instanceId}/resources`,
      body,
    );
    return data;
  },

  async customFlow(instanceId: number): Promise<Record<string, unknown>[]> {
    const { data } = await api.get<{ flow: Record<string, unknown>[] }>(
      `/driver-instances/${instanceId}/custom-flow`,
    );
    return data.flow;
  },

  async saveCustomFlow(
    instanceId: number,
    flow: Record<string, unknown>[],
  ): Promise<Record<string, unknown>[]> {
    const { data } = await api.put<{ flow: Record<string, unknown>[] }>(
      `/driver-instances/${instanceId}/custom-flow`,
      { flow },
    );
    return data.flow;
  },

  async customFlowTemplate(instanceId: number) {
    const { data } = await api.post<{ flow: Record<string, unknown>[] }>(
      `/driver-instances/${instanceId}/custom-flow/template`,
    );
    return data.flow;
  },

  async discover(
    instanceId: number,
    body: { start: number; count: number; area?: string; unit_id?: number | null },
  ): Promise<DiscoverResult> {
    const { data } = await api.post<DiscoverResult>(
      `/driver-instances/${instanceId}/discover`,
      body,
    );
    return data;
  },

  async bulkDeleteTags(instanceId: number, ids: number[]): Promise<number> {
    const { data } = await api.post<{ deleted: number }>(
      `/driver-instances/${instanceId}/tags/bulk-delete`,
      { ids },
    );
    return data.deleted;
  },

  async test(instanceId: number): Promise<TestResult> {
    const { data } = await api.post<TestResult>(
      `/driver-instances/${instanceId}/test`,
    );
    return data;
  },

  async diagnostics(instanceId: number, signal?: AbortSignal) {
    const { data } = await api.get<CollectorDiagnostics>(
      `/driver-instances/${instanceId}/diagnostics`,
      { signal },
    );
    return data;
  },

  async external(signal?: AbortSignal): Promise<ExternalCollector[]> {
    const { data } = await api.get<ApiList<ExternalCollector>>("/collectors", {
      signal,
    });
    return data.items;
  },

  async createExternal(body: { code: string; name: string }): Promise<CollectorSecret> {
    const { data } = await api.post<CollectorSecret>("/collectors", body);
    return data;
  },

  async rotateExternal(id: number): Promise<CollectorSecret> {
    const { data } = await api.post<CollectorSecret>(`/collectors/${id}/rotate`);
    return data;
  },

  async deleteExternal(id: number): Promise<void> {
    await api.delete(`/collectors/${id}`);
  },
};
