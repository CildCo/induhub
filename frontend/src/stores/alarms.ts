import { defineStore } from "pinia";
import { ref } from "vue";
import { alarmsApi } from "../api/rules";
import { isAbortError } from "../api/errors";

/**
 * Shared active-alarm count for the rail badge and TopBar bell.
 *
 * Only the count is stored; the alarms page owns its own list. Concurrent
 * refreshes are coalesced: one request runs, and at most one follow-up is
 * queued so an action during an in-flight read is not lost.
 */
export const useAlarmStore = defineStore("alarms", () => {
  const activeCount = ref(0);
  let controller: AbortController | null = null;
  let inflight: Promise<void> | null = null;
  let queued = false;

  async function runRefresh(): Promise<void> {
    controller?.abort();
    const current = new AbortController();
    controller = current;
    let chain: Promise<void>;
    chain = alarmsApi
      .list({ status: "active", page: 1, limit: 1 }, current.signal)
      .then((page) => {
        if (!current.signal.aborted) activeCount.value = page.total;
      })
      .catch((reason) => {
        // A missing permission or a transient failure must not break the
        // shell; leave the last known count in place.
        if (isAbortError(reason) || current.signal.aborted) return;
      })
      .finally(() => {
        if (controller === current) controller = null;
        // A dispose/new refresh may have replaced this promise; only the
        // owning chain may clear the shared handles or run the follow-up.
        if (inflight !== chain) return;
        inflight = null;
        if (queued) {
          queued = false;
          void refresh();
        }
      });
    inflight = chain;
    return inflight;
  }

  async function refresh(): Promise<void> {
    if (inflight) {
      queued = true;
      return inflight;
    }
    return runRefresh();
  }

  function dispose(): void {
    controller?.abort();
    controller = null;
    inflight = null;
    queued = false;
    activeCount.value = 0;
  }

  return { activeCount, refresh, dispose };
});
