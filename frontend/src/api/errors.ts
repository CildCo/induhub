import axios from "axios";

/**
 * Shared error presentation helpers.
 *
 * The backend answers with `{code, message, details, trace_id}`; older
 * endpoints and proxies may still use FastAPI's `detail`. Both shapes are
 * read here so views can always show a readable message. The original axios
 * error is never replaced: callers that need structured 422 details use
 * `apiErrorDetails` and keep full control.
 */

export interface ApiErrorDetails {
  collection?: string;
  index?: number;
  field?: string;
  [key: string]: unknown;
}

interface ApiErrorPayload {
  code?: unknown;
  detail?: unknown;
  message?: unknown;
  details?: unknown;
  trace_id?: unknown;
}

function responsePayload(error: unknown): ApiErrorPayload | null {
  const data = (error as { response?: { data?: unknown } } | null)?.response?.data;
  if (typeof data !== "object" || data === null) return null;
  return data as ApiErrorPayload;
}

function messageFromDetail(detail: unknown): string {
  if (typeof detail === "string") return detail.trim();
  if (Array.isArray(detail)) {
    const parts = detail
      .map((item) => {
        if (typeof item === "string") return item;
        if (item !== null && typeof item === "object") {
          const message = (item as { msg?: unknown }).msg;
          if (typeof message === "string") return message;
        }
        return "";
      })
      .filter((part): part is string => Boolean(part));
    return parts.join("；");
  }
  if (detail !== null && typeof detail === "object") {
    const candidate = detail as { message?: unknown; msg?: unknown };
    if (typeof candidate.message === "string" && candidate.message) {
      return candidate.message;
    }
    if (typeof candidate.msg === "string" && candidate.msg) {
      return candidate.msg;
    }
  }
  return "";
}

function messageFromDetails(details: unknown): string {
  if (details === null || typeof details !== "object" || Array.isArray(details)) {
    return "";
  }
  const errors = (details as { errors?: unknown }).errors;
  if (!Array.isArray(errors)) return "";
  return errors
    .map((item) => {
      if (typeof item === "string") return item;
      if (item !== null && typeof item === "object") {
        const message = (item as { msg?: unknown }).msg;
        if (typeof message === "string") return message;
      }
      return "";
    })
    .filter((part): part is string => Boolean(part))
    .join("；");
}

const QUOTA_LABELS: Record<string, string> = {
  max_devices: "设备数",
  max_users: "用户数",
  max_dashboards: "看板数",
  max_readings_per_day: "每日采集点数",
};

function quotaMessage(details: unknown): string {
  if (details === null || typeof details !== "object") return "";
  const { quota, limit, used } = details as {
    quota?: unknown;
    limit?: unknown;
    used?: unknown;
  };
  if (typeof quota !== "string" || typeof limit !== "number") return "";
  const label = QUOTA_LABELS[quota] ?? quota;
  return `超出配额：${label}上限 ${limit}${
    typeof used === "number" ? `（已用 ${used}）` : ""
  }`;
}

export function errorMessage(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const payload = responsePayload(error);
    if (payload?.code === "QUOTA_EXCEEDED") {
      const message = quotaMessage(payload.details);
      if (message) return message;
    }
    const fromDetail = messageFromDetail(payload?.detail);
    if (fromDetail) return fromDetail;
    // Backend validation envelopes carry a generic top-level message; the
    // field-level messages live in details.errors[].msg.
    const fromErrors = messageFromDetails(payload?.details);
    if (fromErrors) return fromErrors;
    if (typeof payload?.message === "string" && payload.message) {
      return payload.message;
    }
    const status = error.response?.status;
    if (typeof status === "number") return `HTTP ${status}`;
    if (error.code === "ECONNABORTED" || error.code === "ETIMEDOUT") {
      return "请求超时，请稍后重试";
    }
    return "网络异常，请检查连接";
  }
  if (typeof error === "object" && error !== null) {
    const message = (error as { message?: unknown }).message;
    if (typeof message === "string" && message) return message;
  }
  if (typeof error === "string" && error) return error;
  return "请求失败";
}

export function apiErrorStatus(error: unknown): number | null {
  if (!axios.isAxiosError(error)) return null;
  return error.response?.status ?? null;
}

/**
 * Correlation id for an API failure, for attaching to a support report.
 *
 * The backend sets `X-Trace-Id` on every response; the error envelope repeats
 * it in `trace_id`. The header is preferred because proxies may rewrite the
 * body, and it also covers responses that never reached the app.
 */
export function apiErrorTraceId(error: unknown): string | null {
  if (!axios.isAxiosError(error)) return null;
  const headers = error.response?.headers as
    | Record<string, unknown>
    | undefined;
  const header = headers?.["x-trace-id"] ?? headers?.["X-Trace-Id"];
  if (typeof header === "string" && header) return header;
  const payload = responsePayload(error);
  if (typeof payload?.trace_id === "string" && payload.trace_id) {
    return payload.trace_id;
  }
  return null;
}

/**
 * True for an aborted request. Axios surfaces an AbortController abort as a
 * CanceledError (`ERR_CANCELED`), while fetch-style callers throw a DOMException
 * named `AbortError`. Aborts are navigation/cleanup, never a user-facing
 * network failure.
 */
export function isAbortError(error: unknown): boolean {
  if (axios.isCancel(error)) return true;
  if (typeof DOMException !== "undefined" && error instanceof DOMException) {
    return error.name === "AbortError";
  }
  if (typeof error === "object" && error !== null) {
    const named = error as { name?: unknown; code?: unknown };
    return named.name === "AbortError" || named.code === "ERR_CANCELED";
  }
  return false;
}

/** Structured error payload (`details.collection/index/field` for 422s). */
export function apiErrorDetails(error: unknown): ApiErrorDetails | null {
  const details = responsePayload(error)?.details;
  if (details !== null && typeof details === "object" && !Array.isArray(details)) {
    return details as ApiErrorDetails;
  }
  return null;
}
