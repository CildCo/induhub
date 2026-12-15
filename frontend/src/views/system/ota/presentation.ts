import type { Job, JobCounts } from "../../../api/ota";

export type StatusTone = "online" | "offline" | "warning" | "error" | "neutral";

/**
 * Human labels for the job and target state machines.
 *
 * Unknown values are shown literally: the console never invents a friendlier
 * status for a state it does not recognise.
 */
const JOB_STATUS_LABELS: Record<string, string> = {
  pending: "待开始",
  running: "进行中",
  completed: "已完成",
  failed: "失败",
  cancelled: "已取消",
  rollback_requested: "回滚中",
  rolled_back: "已回滚",
  rollback_failed: "回滚失败",
};

const JOB_STATUS_TONES: Record<string, StatusTone> = {
  pending: "warning",
  running: "neutral",
  completed: "online",
  failed: "error",
  cancelled: "offline",
  rollback_requested: "warning",
  rolled_back: "offline",
  rollback_failed: "error",
};

const TARGET_STATUS_LABELS: Record<string, string> = {
  pending: "待下发",
  dispatched: "已下发",
  downloading: "下载中",
  verifying: "校验中",
  applying: "写入中",
  success: "成功",
  failed: "失败",
  cancelled: "已取消",
  rollback_pending: "待回滚",
  rolled_back: "已回滚",
};

const TARGET_STATUS_TONES: Record<string, StatusTone> = {
  pending: "warning",
  dispatched: "neutral",
  downloading: "neutral",
  verifying: "neutral",
  applying: "neutral",
  success: "online",
  failed: "error",
  cancelled: "offline",
  rollback_pending: "warning",
  rolled_back: "offline",
};

export function jobStatusLabel(status: string): string {
  return JOB_STATUS_LABELS[status] ?? status;
}

export function jobStatusTone(status: string): StatusTone {
  return JOB_STATUS_TONES[status] ?? "neutral";
}

export function targetStatusLabel(status: string): string {
  return TARGET_STATUS_LABELS[status] ?? status;
}

export function targetStatusTone(status: string): StatusTone {
  return TARGET_STATUS_TONES[status] ?? "neutral";
}

/**
 * Terminal fraction of a job, derived only from the server's target counts.
 * It is a display of committed state, not a prediction of device progress.
 */
export function jobProgress(counts: JobCounts): number {
  if (counts.total <= 0) return 0;
  const terminal =
    counts.success +
    counts.failed +
    counts.cancelled +
    counts.rolled_back;
  return Math.min(100, Math.round((terminal / counts.total) * 100));
}

/** Compact target-count summary derived only from the server's job counts. */
export function countsText(job: Job): string {
  const counts = job.counts;
  const parts = [
    `总 ${counts.total}`,
    `成功 ${counts.success}`,
    `失败 ${counts.failed}`,
    `进行 ${counts.active}`,
    `待 ${counts.pending}`,
  ];
  if (counts.dispatched > 0) parts.push(`已下发 ${counts.dispatched}`);
  if (counts.cancelled > 0) parts.push(`取消 ${counts.cancelled}`);
  if (counts.rollback_pending > 0) {
    parts.push(`待回滚 ${counts.rollback_pending}`);
  }
  if (counts.rolled_back > 0) parts.push(`已回滚 ${counts.rolled_back}`);
  return parts.join(" · ");
}

export function batchText(job: Job): string {
  const size = job.batch_size === 0 ? "全部" : String(job.batch_size);
  return `第 ${job.batch_index} 批 · 每批 ${size}`;
}

export function formatOtaBytes(value: number): string {
  if (!Number.isFinite(value) || value < 0) return "—";
  if (value < 1024) return `${value} B`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KiB`;
  if (value < 1024 * 1024 * 1024) {
    return `${(value / (1024 * 1024)).toFixed(1)} MiB`;
  }
  return `${(value / (1024 * 1024 * 1024)).toFixed(2)} GiB`;
}

export function shortHex(value: string | null | undefined, length = 12): string {  if (!value) return "—";
  return value.length > length ? `${value.slice(0, length)}…` : value;
}

/** Parse a backend timestamp, treating a zone-less value as UTC. */
export function parseBackendTime(raw: string): Date {
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/.test(raw);
  return new Date(hasZone ? raw : `${raw}Z`);
}

export function formatOtaTime(raw: string | null): string {
  if (!raw) return "—";
  const date = parseBackendTime(raw);
  if (Number.isNaN(date.getTime())) return raw;
  return date.toLocaleString("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}
