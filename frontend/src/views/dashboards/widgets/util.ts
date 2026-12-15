import type { LatestReading } from "../../../api/d2";
import { parseTime } from "../../../composables/useWidgetData";

/** Shared formatting and lookup helpers for dashboard widgets. */

export function asNumber(value: unknown, fallback = Number.NaN): number {
  if (typeof value === "number") return value;
  if (typeof value === "string" && value.trim() !== "") {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : fallback;
  }
  return fallback;
}

/** Numeric reading value, or null for text/empty readings. */
export function numericValue(value: number | string | null): number | null {
  if (typeof value === "number") {
    return Number.isFinite(value) ? value : null;
  }
  if (typeof value === "string" && value.trim() !== "") {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : null;
  }
  return null;
}

export function findReading(
  latest: LatestReading[],
  pointCode: string,
): LatestReading | null {
  return latest.find((item) => item.point_code === pointCode) ?? null;
}

export function formatNumber(value: number, precision = 1): string {
  const digits = Math.min(6, Math.max(0, Math.round(precision)));
  return value.toLocaleString("zh-CN", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

export function formatReading(
  value: number | string | null,
  precision = 2,
): string {
  const numeric = numericValue(value);
  if (numeric !== null) {
    return numeric.toLocaleString("zh-CN", {
      maximumFractionDigits: precision,
    });
  }
  return value === null || value === undefined ? "—" : String(value);
}

export function unitSuffix(unit: string | null | undefined): string {
  const text = (unit ?? "").trim();
  return text ? ` ${text}` : "";
}

export function isStale(
  receivedTs: string | null | undefined,
  now: number,
  thresholdMs = 90_000,
): boolean {
  const ms = parseTime(receivedTs);
  if (ms === null) return true;
  return now - ms > thresholdMs;
}

export function relativeTime(
  timestamp: string | null | undefined,
  now: number,
): string {
  const ms = parseTime(timestamp);
  if (ms === null) return "无上报";
  const seconds = Math.max(0, Math.round((now - ms) / 1000));
  if (seconds < 5) return "刚刚";
  if (seconds < 60) return `${seconds} 秒前`;
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} 分钟前`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} 小时前`;
  const days = Math.round(hours / 24);
  return `${days} 天前`;
}

export function clockTime(timestamp: string | null | undefined): string {
  const ms = parseTime(timestamp);
  if (ms === null) return "—";
  return new Date(ms).toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  });
}

/** Read a design token so canvas-rendered charts stay on the palette. */
export function cssToken(name: string, fallback: string): string {
  if (typeof document === "undefined") return fallback;
  // Charts render to canvas and cannot inherit CSS custom properties, so read
  // the nearest themed scope (control-room stage) when one is on screen.
  const scope = document.querySelector(".theme-control");
  const source = scope
    ? getComputedStyle(scope)
    : getComputedStyle(document.documentElement);
  const value = source.getPropertyValue(name).trim();
  return value || fallback;
}
