import { api } from "./client";

export interface NodePackageManifest {
  packages: { name: string; version: string; has_nodes: boolean }[];
  node_packages: number;
}

export interface NodePackage {
  id: number;
  name: string;
  version: string;
  filename: string;
  size: number;
  sha256: string;
  status: "pending" | "approved" | "rejected" | "disabled";
  manifest: NodePackageManifest;
  uploaded_at: string | null;
  approved_at: string | null;
}

export interface InstanceNodePackages {
  assigned: number[];
  available: NodePackage[];
}

export const nodePackagesApi = {
  async list(): Promise<NodePackage[]> {
    const response = await api.get<{ items: NodePackage[] }>("/node-packages");
    return response.data.items;
  },
  async upload(file: File): Promise<NodePackage> {
    const response = await api.post<NodePackage>("/node-packages", file, {
      params: { filename: file.name },
      headers: { "Content-Type": "application/octet-stream" },
    });
    return response.data;
  },
  async approve(packageId: number): Promise<NodePackage> {
    const response = await api.post<NodePackage>(
      `/node-packages/${packageId}/approve`,
    );
    return response.data;
  },
  async reject(packageId: number): Promise<NodePackage> {
    const response = await api.post<NodePackage>(
      `/node-packages/${packageId}/reject`,
    );
    return response.data;
  },
  async disable(packageId: number): Promise<NodePackage> {
    const response = await api.post<NodePackage>(
      `/node-packages/${packageId}/disable`,
    );
    return response.data;
  },
  async instancePackages(instanceId: number): Promise<InstanceNodePackages> {
    const response = await api.get<InstanceNodePackages>(
      `/driver-instances/${instanceId}/node-packages`,
    );
    return response.data;
  },
  async assign(instanceId: number, packageIds: number[]) {
    const response = await api.put(
      `/driver-instances/${instanceId}/node-packages`,
      { package_ids: packageIds },
    );
    return response.data;
  },
};
