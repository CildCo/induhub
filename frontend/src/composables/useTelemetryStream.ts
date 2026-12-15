import { getCurrentInstance, onBeforeUnmount, ref } from "vue";
import type { Ref } from "vue";

/**
 * One live telemetry row as sent by `GET /telemetry/stream`.
 * `value` stays numeric when the backend sends a number; text points keep text.
 */
export interface StreamReading {
  device_id: number;
  point_code: string;
  value: number | string | null;
  quality: number;
  device_ts: string | null;
  received_ts: string | null;
}

export interface TelemetryStreamOptions {
  /** Optional device filter; empty/omitted subscribes to every visible device. */
  deviceIds?: number[];
  onReading: (reading: StreamReading) => void;
}

export interface TelemetryStream {
  connected: Ref<boolean>;
  start: () => void;
  stop: () => void;
}

const INITIAL_RETRY_MS = 1000;
const MAX_RETRY_MS = 30000;
const TOKEN_KEY = "induhub_token";

function streamUrl(deviceIds: number[] | undefined): string {
  const params = new URLSearchParams();
  const ids = (deviceIds ?? []).filter(
    (id) => Number.isInteger(id) && id > 0,
  );
  if (ids.length > 0) params.set("device_ids", ids.join(","));
  const query = params.toString();
  return `/api/v1/telemetry/stream${query ? `?${query}` : ""}`;
}

/**
 * Parse one SSE frame (`event:`/`data:` lines) and dispatch a reading.
 * Comments (`: ping`) and other event types are ignored; a malformed JSON
 * payload is dropped instead of killing the stream.
 */
function dispatchFrame(
  frame: string,
  onReading: (reading: StreamReading) => void,
): void {
  let event = "message";
  const dataLines: string[] = [];
  for (const line of frame.split("\n")) {
    if (line === "" || line.startsWith(":")) continue;
    if (line.startsWith("event:")) {
      event = line.slice(6).trim();
    } else if (line.startsWith("data:")) {
      dataLines.push(line.slice(5).replace(/^ /, ""));
    }
  }
  if (event !== "reading" || dataLines.length === 0) return;
  try {
    const parsed: unknown = JSON.parse(dataLines.join("\n"));
    if (parsed !== null && typeof parsed === "object") {
      onReading(parsed as StreamReading);
    }
  } catch {
    // One broken frame must not tear down a healthy connection.
  }
}

/** Statuses that a reconnect cannot fix: stop instead of hammering. */
function isTerminalStatus(status: number): boolean {
  if (status === 401 || status === 403) return true;
  return status >= 400 && status < 500 && status !== 408 && status !== 429;
}

/**
 * Live telemetry over `fetch` + `ReadableStream`.
 *
 * `EventSource` is not used on purpose: it cannot send the `Authorization`
 * header, and the token must not be placed in a URL. The read loop feeds a
 * chunk buffer, splits complete frames on the blank line, and ignores a
 * partial trailing frame until the next chunk arrives.
 *
 * A dropped connection retries with exponential backoff (1 s doubling up to
 * 30 s); a successful response resets the delay. `stop()` (also wired to
 * unmount) aborts the in-flight request and cancels any pending retry, so a
 * navigation never leaves a socket or timer behind.
 */
export function useTelemetryStream(
  options: TelemetryStreamOptions,
): TelemetryStream {
  const connected = ref(false);

  let controller: AbortController | null = null;
  let retryTimer: ReturnType<typeof setTimeout> | null = null;
  let retryDelay = INITIAL_RETRY_MS;
  let running = false;

  function clearRetry(): void {
    if (retryTimer !== null) {
      clearTimeout(retryTimer);
      retryTimer = null;
    }
  }

  function scheduleReconnect(): void {
    if (!running || retryTimer !== null) return;
    retryTimer = setTimeout(() => {
      retryTimer = null;
      void connect();
    }, retryDelay);
    retryDelay = Math.min(retryDelay * 2, MAX_RETRY_MS);
  }

  async function connect(): Promise<void> {
    if (!running) return;
    const current = new AbortController();
    controller = current;
    const { signal } = current;

    let response: Response;
    try {
      const token = localStorage.getItem(TOKEN_KEY) ?? "";
      response = await fetch(streamUrl(options.deviceIds), {
        headers: {
          Accept: "text/event-stream",
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        signal,
      });
    } catch {
      // An abort means stop() already took over; anything else retries.
      if (running && !signal.aborted) scheduleReconnect();
      return;
    }

    if (signal.aborted || !running) return;

    if (isTerminalStatus(response.status)) {
      // Bad credentials/permissions will not improve by retrying.
      stop();
      return;
    }
    if (!response.ok || response.body === null) {
      scheduleReconnect();
      return;
    }

    connected.value = true;
    retryDelay = INITIAL_RETRY_MS;

    try {
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      while (running && !signal.aborted) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer = (buffer + decoder.decode(value, { stream: true })).replace(
          /\r\n/g,
          "\n",
        );
        let boundary = buffer.indexOf("\n\n");
        while (boundary >= 0) {
          dispatchFrame(buffer.slice(0, boundary), options.onReading);
          buffer = buffer.slice(boundary + 2);
          boundary = buffer.indexOf("\n\n");
        }
      }
    } catch {
      // Network errors and aborts land here; the flags below decide whether
      // the connection is re-established.
    } finally {
      // A stop/start pair can install a newer controller before this loop
      // unwinds; only the owner may clear the shared state.
      if (controller === current) {
        controller = null;
        connected.value = false;
      }
    }

    if (running && !signal.aborted) scheduleReconnect();
  }

  function start(): void {
    if (running) return;
    running = true;
    retryDelay = INITIAL_RETRY_MS;
    void connect();
  }

  function stop(): void {
    running = false;
    clearRetry();
    controller?.abort();
    controller = null;
    connected.value = false;
  }

  if (getCurrentInstance()) {
    onBeforeUnmount(stop);
  }

  return { connected, start, stop };
}
