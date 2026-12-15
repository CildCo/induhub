import { api } from "./client";

export type ApprovalKind = "write" | "command" | "deploy";
export type ApprovalStatus =
  | "pending"
  | "approved"
  | "rejected"
  | "executed"
  | "cancelled"
  | "expired";

export interface ApprovalRequest {
  id: number;
  kind: ApprovalKind;
  status: ApprovalStatus;
  requested_by: number | null;
  decided_by: number | null;
  reason: string;
  decision_note: string | null;
  payload: Record<string, unknown>;
  result: Record<string, unknown>;
  expires_at: string;
  decided_at: string | null;
  executed_at: string | null;
  created_at: string;
}

export const approvalsApi = {
  async list(params?: {
    status?: ApprovalStatus;
    kind?: ApprovalKind;
    limit?: number;
  }): Promise<ApprovalRequest[]> {
    const { data } = await api.get<{ items: ApprovalRequest[] }>(
      "/approvals",
      { params },
    );
    return data.items;
  },
  async createWrite(body: {
    instance_id: number;
    tag_id?: number;
    point_code?: string;
    value: unknown;
    confirm?: boolean;
    reason?: string;
    ttl_minutes?: number;
  }): Promise<ApprovalRequest> {
    const { data } = await api.post<ApprovalRequest>(
      "/approvals/write",
      body,
    );
    return data;
  },
  async createCommand(body: {
    device_id: number;
    service: string;
    params: Record<string, unknown>;
    reason?: string;
    ttl_minutes?: number;
  }): Promise<ApprovalRequest> {
    const { data } = await api.post<ApprovalRequest>(
      "/approvals/command",
      body,
    );
    return data;
  },
  async createDeploy(body: {
    instance_id: number;
    action: "deploy" | "rollback";
    revision?: number | null;
    reason?: string;
    ttl_minutes?: number;
  }): Promise<ApprovalRequest> {
    const { data } = await api.post<ApprovalRequest>(
      "/approvals/deploy",
      body,
    );
    return data;
  },
  async approve(id: number, note = ""): Promise<ApprovalRequest> {
    const { data } = await api.post<ApprovalRequest>(
      `/approvals/${id}/approve`,
      { note },
    );
    return data;
  },
  async reject(id: number, note = ""): Promise<ApprovalRequest> {
    const { data } = await api.post<ApprovalRequest>(
      `/approvals/${id}/reject`,
      { note },
    );
    return data;
  },
  async cancel(id: number): Promise<ApprovalRequest> {
    const { data } = await api.post<ApprovalRequest>(
      `/approvals/${id}/cancel`,
    );
    return data;
  },
  async execute(id: number): Promise<ApprovalRequest> {
    const { data } = await api.post<ApprovalRequest>(
      `/approvals/${id}/execute`,
    );
    return data;
  },
};
