import { api } from "./client";

export interface DemoStatus {
  present: boolean;
  devices: number;
  readings: number;
  dashboard: boolean;
}

export const demoApi = {
  async status(): Promise<DemoStatus> {
    const { data } = await api.get<DemoStatus>("/demo");
    return data;
  },
  async seed(): Promise<DemoStatus & { inserted_readings: number }> {
    const { data } = await api.post("/demo/seed");
    return data;
  },
  async clear(): Promise<{ devices: number; readings: number }> {
    const { data } = await api.delete("/demo");
    return data;
  },
};
