import { shallowRef } from "vue";

/**
 * Named filter views kept in localStorage, one storage key per page.
 *
 * Stored data is untrusted: every read re-validates the array shape, drops
 * malformed entries, and caps the list at MAX_SAVED_VIEWS. Adding a view
 * captures a deep copy of the filters so later edits do not mutate it.
 */

export const MAX_SAVED_VIEWS = 10;

export interface SavedView<TFilters extends object = Record<string, unknown>> {
  id: string;
  name: string;
  filters: TFilters;
}

export type AddSavedViewResult<TFilters extends object> =
  | { ok: true; view: SavedView<TFilters> }
  | { ok: false; reason: "empty-name" | "limit" };

const STORAGE_PREFIX = "induhub_views";
const MAX_NAME_LENGTH = 40;

function storageKey(pageKey: string): string {
  return `${STORAGE_PREFIX}_${pageKey}`;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function readViews<TFilters extends object>(
  pageKey: string,
): SavedView<TFilters>[] {
  let raw: string | null = null;
  try {
    raw =
      typeof localStorage === "undefined"
        ? null
        : localStorage.getItem(storageKey(pageKey));
  } catch {
    return [];
  }
  if (!raw) return [];

  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return [];
  }
  if (!Array.isArray(parsed)) return [];

  const views: SavedView<TFilters>[] = [];
  const seen = new Set<string>();
  for (const item of parsed) {
    if (!isRecord(item)) continue;
    const { id, name, filters } = item;
    if (typeof id !== "string" || !id.trim() || seen.has(id)) continue;
    if (typeof name !== "string" || !name.trim()) continue;
    if (!isRecord(filters)) continue;
    seen.add(id);
    views.push({
      id,
      name: name.trim().slice(0, MAX_NAME_LENGTH),
      filters: filters as TFilters,
    });
    if (views.length >= MAX_SAVED_VIEWS) break;
  }
  return views;
}

function createId(): string {
  if (
    typeof crypto !== "undefined" &&
    typeof crypto.randomUUID === "function"
  ) {
    return crypto.randomUUID();
  }
  return `view-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;
}

/** Filters are plain primitive records, so JSON cloning is enough. */
function cloneFilters<TFilters extends object>(filters: TFilters): TFilters {
  return JSON.parse(JSON.stringify(filters)) as TFilters;
}

export function useSavedViews<TFilters extends object>(pageKey: string) {
  // Filters are treated as opaque values and the array is always replaced,
  // so a shallow ref avoids Vue deep-unwrapping a generic filter type.
  const views = shallowRef<SavedView<TFilters>[]>(
    readViews<TFilters>(pageKey),
  );

  function persist(): void {
    try {
      if (typeof localStorage !== "undefined") {
        localStorage.setItem(storageKey(pageKey), JSON.stringify(views.value));
      }
    } catch {
      // Keep the in-memory list usable when storage is unavailable.
    }
  }

  function add(name: string, filters: TFilters): AddSavedViewResult<TFilters> {
    const trimmed = name.trim().slice(0, MAX_NAME_LENGTH);
    if (!trimmed) return { ok: false, reason: "empty-name" };
    if (views.value.length >= MAX_SAVED_VIEWS) {
      return { ok: false, reason: "limit" };
    }
    const view: SavedView<TFilters> = {
      id: createId(),
      name: trimmed,
      filters: cloneFilters(filters),
    };
    views.value = [...views.value, view];
    persist();
    return { ok: true, view };
  }

  function remove(id: string): boolean {
    const next = views.value.filter((view) => view.id !== id);
    if (next.length === views.value.length) return false;
    views.value = next;
    persist();
    return true;
  }

  /** Return a copy of the stored filters, or null for an unknown id. */
  function apply(id: string): TFilters | null {
    const view = views.value.find((item) => item.id === id);
    return view ? cloneFilters(view.filters) : null;
  }

  return { views, add, remove, apply };
}
