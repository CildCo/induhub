import { defineStore } from "pinia";
import { ref } from "vue";

export interface WorkspaceTab {
  path: string;
  title: string;
  /** The landing page stays open and cannot be closed by the x or the menu. */
  pinned: boolean;
  /** Set once a detail page names its own tab; route titles must not win. */
  custom: boolean;
  /** Last time the tab was visited, used to pick a victim when the bar is full. */
  lastActiveAt: number;
}

const STORAGE_KEY = "induhub.workspace.tabs";
const MAX_TABS = 10;

function load(): WorkspaceTab[] {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed
      .filter(
        (item) =>
          item &&
          typeof item.path === "string" &&
          typeof item.title === "string",
      )
      .map((item) => ({
        path: item.path as string,
        title: item.title as string,
        pinned: item.pinned === true,
        custom: item.custom === true,
        lastActiveAt: Number(item.lastActiveAt) || 0,
      }))
      .slice(0, MAX_TABS);
  } catch {
    return [];
  }
}

function save(tabs: WorkspaceTab[]) {
  try {
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(tabs));
  } catch {
    // Session storage may be unavailable; tabs still work in memory.
  }
}

export const useWorkspaceStore = defineStore("workspace", () => {
  const tabs = ref<WorkspaceTab[]>(load());
  const activePath = ref("");
  /** Set when a tab is dropped to stay under the cap, so the shell can say so. */
  const evicted = ref("");

  function restore(path: string): void {
    const tab = tabs.value.find((item) => item.path === path);
    if (!tab) return;
    evicted.value = "";
    tab.lastActiveAt = Date.now();
    activePath.value = path;
    save(tabs.value);
  }

  function sync(path: string, title: string, pinned = false): void {
    if (!path || !title) return;
    const existing = tabs.value.find((tab) => tab.path === path);
    if (existing) {
      if (!existing.custom) existing.title = title;
      if (pinned) existing.pinned = true;
      existing.lastActiveAt = Date.now();
    } else {
      tabs.value.push({
        path,
        title,
        pinned,
        custom: false,
        lastActiveAt: Date.now(),
      });
      if (tabs.value.length > MAX_TABS) {
        const victim = tabs.value
          .filter((tab) => !tab.pinned && tab.path !== path)
          .sort((left, right) => left.lastActiveAt - right.lastActiveAt)[0];
        if (victim) {
          tabs.value = tabs.value.filter((tab) => tab.path !== victim.path);
          evicted.value = victim.title;
        }
      }
    }
    activePath.value = path;
    save(tabs.value);
  }

  /** Detail pages rename their tab to the record they show. */
  function rename(path: string, title: string): void {
    if (!path || !title) return;
    const tab = tabs.value.find((item) => item.path === path);
    if (!tab || tab.title === title) return;
    tab.title = title;
    tab.custom = true;
    save(tabs.value);
  }

  function close(path: string): string | null {
    const index = tabs.value.findIndex((tab) => tab.path === path);
    if (index < 0) return null;
    if (tabs.value[index].pinned) return null;
    tabs.value.splice(index, 1);
    save(tabs.value);
    if (activePath.value !== path) return null;
    const next = tabs.value[index] ?? tabs.value[index - 1] ?? null;
    activePath.value = next?.path ?? "";
    return next?.path ?? null;
  }

  /** Close every tab except the given one; pinned tabs always survive. */
  function closeOthers(path: string): string | null {
    tabs.value = tabs.value.filter(
      (tab) => tab.pinned || tab.path === path,
    );
    save(tabs.value);
    const next = tabs.value.find((tab) => tab.path === path) ?? tabs.value[0];
    activePath.value = next?.path ?? "";
    return next?.path ?? null;
  }

  /** Close everything closable; the landing tab stays. */
  function closeAll(): string | null {
    tabs.value = tabs.value.filter((tab) => tab.pinned);
    save(tabs.value);
    const next = tabs.value[0] ?? null;
    activePath.value = next?.path ?? "";
    return next?.path ?? null;
  }

  function reset() {
    tabs.value = [];
    activePath.value = "";
    save(tabs.value);
  }

  return {
    tabs,
    activePath,
    evicted,
    restore,
    sync,
    rename,
    close,
    closeOthers,
    closeAll,
    reset,
  };
});
