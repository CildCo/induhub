import { api } from "./client";

/**
 * Edge node admin surface.
 *
 * Mirrors `backend/src/induhub/modules/edge/schemas.py`. `status` is derived by
 * the backend (maintenance wins, then a 90 s last-seen window), so the console
 * never computes online/offline locally. Node tokens are only ever returned by
 * `create` and `rotateToken`; no read model contains them.
 */

export type EdgeNodeStatus = "online" | "offline" | "maintenance";
export type EdgeTaskAction = "start" | "stop" | "restart" | "upgrade";
export type EdgeTaskStatus = "pending" | "running" | "succeeded" | "failed";

export interface EdgeNode {
  id: number;
  site_id: number | null;
  code: string;
  name: string;
  status: EdgeNodeStatus | string;
  version: string;
  capabilities: Record<string, unknown>;
  desired_revision: number;
  last_seen_at: string | null;
  maintenance_mode: boolean;
  created_at: string;
  updated_at: string;
  instance_count: number;
}

export interface EdgeNodePage {
  items: EdgeNode[];
  total: number;
  page: number;
  limit: number;
}

export interface CreatedEdgeNode {
  node: EdgeNode;
  token: string;
}

export interface EdgeNodeCreateBody {
  code: string;
  name: string;
  site_id?: number | null;
  capabilities?: Record<string, unknown>;
}

export interface EdgeNodeUpdateBody {
  name?: string;
  site_id?: number | null;
  maintenance_mode?: boolean;
}

export interface EdgeTask {
  id: number;
  node_id: number;
  instance_id: number;
  action: EdgeTaskAction | string;
  status: EdgeTaskStatus | string;
  progress: number;
  error: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface EdgeTaskPage {
  items: EdgeTask[];
  total: number;
  page: number;
  limit: number;
}

export interface EdgeLog {
  id: number;
  instance_id: number;
  time: string;
  line: string;
}

export interface EdgeMetric {
  id: number;
  node_id: number;
  time: string;
  cpu: number | null;
  memory: number | null;
  storage: number | null;
  temperature: number | null;
  disk_free: number | null;
}

export interface EdgeNodeListParams {
  status?: EdgeNodeStatus;
  q?: string;
  page?: number;
  limit?: number;
}

export interface EdgeLogParams {
  instance_id?: number;
  limit?: number;
}

export const edgeApi = {
  async list(
    params: EdgeNodeListParams = {},
    signal?: AbortSignal,
  ): Promise<EdgeNodePage> {
    const query: Record<string, string | number> = {};
    if (params.status) query.status = params.status;
    if (params.q) query.q = params.q;
    if (params.page !== undefined) query.page = params.page;
    if (params.limit !== undefined) query.limit = params.limit;
    const { data } = await api.get<EdgeNodePage>("/edge/nodes", {
      params: query,
      signal,
    });
    return data;
  },

  async create(body: EdgeNodeCreateBody): Promise<CreatedEdgeNode> {
    const { data } = await api.post<CreatedEdgeNode>("/edge/nodes", body);
    return data;
  },

  async get(id: number, signal?: AbortSignal): Promise<EdgeNode> {
    const { data } = await api.get<EdgeNode>(`/edge/nodes/${id}`, { signal });
    return data;
  },

  async update(id: number, body: EdgeNodeUpdateBody): Promise<EdgeNode> {
    const { data } = await api.put<EdgeNode>(`/edge/nodes/${id}`, body);
    return data;
  },

  async remove(id: number): Promise<void> {
    await api.delete(`/edge/nodes/${id}`);
  },

  async rotateToken(id: number): Promise<string> {
    const { data } = await api.post<{ token: string }>(
      `/edge/nodes/${id}/token/rotate`,
    );
    return data.token;
  },

  async assignInstance(nodeId: number, instanceId: number): Promise<EdgeNode> {
    const { data } = await api.put<EdgeNode>(
      `/edge/nodes/${nodeId}/instances/${instanceId}`,
    );
    return data;
  },

  async unassignInstance(
    nodeId: number,
    instanceId: number,
  ): Promise<EdgeNode> {
    const { data } = await api.delete<EdgeNode>(
      `/edge/nodes/${nodeId}/instances/${instanceId}`,
    );
    return data;
  },

  async createTask(
    nodeId: number,
    body: { instance_id: number; action: EdgeTaskAction },
  ): Promise<EdgeTask> {
    const { data } = await api.post<EdgeTask>(
      `/edge/nodes/${nodeId}/tasks`,
      body,
    );
    return data;
  },

  async tasks(
    nodeId: number,
    params: { page?: number; limit?: number } = {},
    signal?: AbortSignal,
  ): Promise<EdgeTaskPage> {
    const query: Record<string, number> = {};
    if (params.page !== undefined) query.page = params.page;
    if (params.limit !== undefined) query.limit = params.limit;
    const { data } = await api.get<EdgeTaskPage>(
      `/edge/nodes/${nodeId}/tasks`,
      { params: query, signal },
    );
    return data;
  },

  async logs(
    nodeId: number,
    params: EdgeLogParams = {},
    signal?: AbortSignal,
  ): Promise<EdgeLog[]> {
    const query: Record<string, number> = {};
    if (params.instance_id !== undefined) {
      query.instance_id = params.instance_id;
    }
    if (params.limit !== undefined) query.limit = params.limit;
    const { data } = await api.get<{ items: EdgeLog[] }>(
      `/edge/nodes/${nodeId}/logs`,
      { params: query, signal },
    );
    return data.items;
  },

  async metrics(
    nodeId: number,
    hours = 24,
    signal?: AbortSignal,
  ): Promise<EdgeMetric[]> {
    const { data } = await api.get<{ items: EdgeMetric[] }>(
      `/edge/nodes/${nodeId}/metrics`,
      { params: { hours }, signal },
    );
    return data.items;
  },
};
