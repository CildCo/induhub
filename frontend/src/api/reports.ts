import { api } from "./client";

export interface ReportDefinition {
  id: number;
  name: string;
  device_ids: number[];
  point_codes: string[];
  period: "daily" | "weekly" | "monthly";
  format: "csv" | "xlsx";
  columns: string[];
  hour: number;
  channel_ids: number[];
  enabled: boolean;
  last_run_at: string | null;
}

export interface ReportRun {
  id: number;
  definition_id: number;
  status: string;
  period_start: string;
  period_end: string;
  rows: number;
  size: number;
  delivered: boolean;
  error: string | null;
  created_at: string;
  completed_at: string | null;
}

export const reportsApi = {
  async list(): Promise<ReportDefinition[]> {
    const { data } = await api.get<{ items: ReportDefinition[] }>("/reports");
    return data.items;
  },
  async create(body: Omit<ReportDefinition, "id" | "last_run_at">) {
    const { data } = await api.post<ReportDefinition>("/reports", body);
    return data;
  },
  async update(id: number, body: Partial<Omit<ReportDefinition, "id">>) {
    const { data } = await api.put<ReportDefinition>(`/reports/${id}`, body);
    return data;
  },
  async remove(id: number) {
    await api.delete(`/reports/${id}`);
  },
  async run(id: number): Promise<ReportRun> {
    const { data } = await api.post<ReportRun>(`/reports/${id}/run`);
    return data;
  },
  async runs(id: number): Promise<ReportRun[]> {
    const { data } = await api.get<{ items: ReportRun[] }>(
      `/reports/${id}/runs`,
    );
    return data.items;
  },
  async download(runId: number): Promise<Blob> {
    const { data } = await api.get(`/reports/runs/${runId}/download`, {
      responseType: "blob",
    });
    return data as Blob;
  },
};
