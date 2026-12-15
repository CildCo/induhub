import { api } from "./client";

/**
 * OTA package and rollout surface.
 *
 * The console uploads through resumable sessions (`POST /ota/uploads` then one
 * or more offset-addressed `PUT`s), reads the tenant job list, and drives the
 * job state machine. Every call rethrows the original axios error so callers
 * can keep structured details (for example the 409 job count on delete) and
 * the shared error presentation helpers.
 */

/** Matches the backend default `INDUHUB_OTA_MAX_BYTES` (512 MiB). */
export const OTA_MAX_BYTES = 512 * 1024 * 1024;

export interface OtaStatus {
  enabled: boolean;
  max_bytes: number;
}

export interface Paged<T> {
  items: T[];
  total: number;
}

export interface ListParams {
  limit?: number;
  offset?: number;
}

export interface Package {
  id: number;
  name: string;
  version: string;
  file_name: string;
  size_bytes: number;
  sha256: string;
  signature: string;
  status: string;
  created_at: string;
}

export interface UploadSession {
  upload_id: string;
  name: string;
  version: string;
  size_bytes: number;
  received_bytes: number;
  status: string;
  max_chunk_bytes: number;
}

export interface UploadChunkResult {
  upload_id: string;
  received_bytes: number;
}

export interface JobCounts {
  total: number;
  pending: number;
  dispatched: number;
  active: number;
  success: number;
  failed: number;
  cancelled: number;
  rollback_pending: number;
  rolled_back: number;
}

export interface JobPackage {
  id: number;
  name: string;
  version: string;
  file_name: string;
  size_bytes: number;
  sha256: string;
  signature: string;
}

export interface Job {
  id: number;
  name: string;
  status: string;
  /** Null only for stale/defensive data; the console tombstones it. */
  package: JobPackage | null;
  rollout_percent: number;
  batch_size: number;
  batch_index: number;
  counts: JobCounts;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface JobTarget {
  device_id: number;
  device_code: string;
  device_name: string;
  status: string;
  progress: number;
  error: string | null;
  updated_at: string;
  reported_at: string | null;
}

export interface JobDetail extends Job {
  targets: JobTarget[];
}

export interface JobTargetSelector {
  device_ids?: number[];
  group_id?: number;
  tag_key?: string;
  tag_value?: string;
  all?: boolean;
}

export interface JobCreateBody {
  package_id: number;
  name?: string;
  target: JobTargetSelector;
  rollout_percent?: number;
  batch_size?: number;
}

/** One actionable target as the device sees it (`X-Device-Secret`). */
export interface DeviceOtaJob {
  job_id: number;
  package: {
    name: string;
    version: string;
    file_name: string;
    size_bytes: number;
    sha256: string;
    signature: string;
  };
  job_status: string;
  status: string;
  progress: number;
  error: string | null;
  action: "install" | "rollback";
}

/** One target row for a device in the tenant console view. */
export interface TenantDeviceJob {
  job_id: number;
  job_name: string;
  package: JobPackage | null;
  job_status: string;
  status: string;
  progress: number;
  error: string | null;
  updated_at: string;
}

export interface UploadCreateBody {
  name: string;
  version: string;
  size_bytes: number;
  file_name?: string;
}

export interface PublicKey {
  algorithm: "ed25519";
  public_key_pem: string;
}

function uploadPath(uploadId: string): string {
  return `/ota/uploads/${encodeURIComponent(uploadId)}`;
}

export const otaApi = {
  async createUpload(
    body: UploadCreateBody,
    signal?: AbortSignal,
  ): Promise<UploadSession> {
    const { data } = await api.post<UploadSession>("/ota/uploads", body, {
      signal,
    });
    return data;
  },

  /**
   * Append one raw chunk at `offset`. The server bounds each chunk (8 MiB by
   * default) and reconciles its durable offset before accepting the write.
   * `onProgress` receives the loaded and total bytes for this chunk.
   */
  async putUploadChunk(
    uploadId: string,
    offset: number,
    blob: Blob,
    onProgress?: (loaded: number, total: number) => void,
    signal?: AbortSignal,
  ): Promise<UploadChunkResult> {
    const { data } = await api.put<UploadChunkResult>(
      uploadPath(uploadId),
      blob,
      {
        params: { offset },
        headers: { "Content-Type": "application/octet-stream" },
        signal,
        onUploadProgress: (event) => {
          if (!onProgress) return;
          const total = event.total ?? blob.size;
          onProgress(event.loaded, total);
        },
      },
    );
    return data;
  },

  async getUpload(
    uploadId: string,
    signal?: AbortSignal,
  ): Promise<UploadSession> {
    const { data } = await api.get<UploadSession>(uploadPath(uploadId), {
      signal,
    });
    return data;
  },

  async abortUpload(uploadId: string): Promise<void> {
    await api.delete(uploadPath(uploadId));
  },

  async completeUpload(
    uploadId: string,
    signal?: AbortSignal,
  ): Promise<Package> {
    const { data } = await api.post<Package>(
      `${uploadPath(uploadId)}/complete`,
      null,
      { signal },
    );
    return data;
  },

  async getStatus(signal?: AbortSignal): Promise<OtaStatus> {
    const { data } = await api.get<OtaStatus>("/ota/status", { signal });
    return data;
  },

  async listPackages(
    params: ListParams = {},
    signal?: AbortSignal,
  ): Promise<Paged<Package>> {
    const { data } = await api.get<Paged<Package>>("/ota/packages", {
      params,
      signal,
    });
    return data;
  },

  async getPackage(
    packageId: number,
    signal?: AbortSignal,
  ): Promise<Package> {
    const { data } = await api.get<Package>(`/ota/packages/${packageId}`, {
      signal,
    });
    return data;
  },

  async deletePackage(packageId: number): Promise<void> {
    await api.delete(`/ota/packages/${packageId}`);
  },

  async getPublicKey(
    signal?: AbortSignal,
  ): Promise<PublicKey> {
    const { data } = await api.get<PublicKey>("/ota/public-key", { signal });
    return data;
  },

  async createJob(body: JobCreateBody): Promise<Job> {
    const { data } = await api.post<Job>("/ota/jobs", body);
    return data;
  },

  async listJobs(
    params: ListParams = {},
    signal?: AbortSignal,
  ): Promise<Paged<Job>> {
    const { data } = await api.get<Paged<Job>>("/ota/jobs", {
      params,
      signal,
    });
    return data;
  },

  async listDeviceJobs(
    deviceId: number,
    params: ListParams = {},
    signal?: AbortSignal,
  ): Promise<Paged<TenantDeviceJob>> {
    const { data } = await api.get<Paged<TenantDeviceJob>>(
      `/ota/devices/${deviceId}/jobs`,
      { params, signal },
    );
    return data;
  },

  async getJob(jobId: number, signal?: AbortSignal): Promise<JobDetail> {
    const { data } = await api.get<JobDetail>(`/ota/jobs/${jobId}`, {
      signal,
    });
    return data;
  },

  async startJob(jobId: number, signal?: AbortSignal): Promise<Job> {
    const { data } = await api.post<Job>(
      `/ota/jobs/${jobId}/start`,
      null,
      { signal },
    );
    return data;
  },

  async advanceJob(jobId: number, signal?: AbortSignal): Promise<Job> {
    const { data } = await api.post<Job>(
      `/ota/jobs/${jobId}/advance`,
      null,
      { signal },
    );
    return data;
  },

  async cancelJob(jobId: number, signal?: AbortSignal): Promise<Job> {
    const { data } = await api.post<Job>(
      `/ota/jobs/${jobId}/cancel`,
      null,
      { signal },
    );
    return data;
  },

  async rollbackJob(jobId: number, signal?: AbortSignal): Promise<Job> {
    const { data } = await api.post<Job>(
      `/ota/jobs/${jobId}/rollback`,
      null,
      { signal },
    );
    return data;
  },
};
