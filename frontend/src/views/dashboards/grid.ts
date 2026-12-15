import type { DashboardWidget } from "./types";

/**
 * Pure grid math for the dashboard editor. The canvas owns pixels; these
 * helpers own columns, rows and collision rules so the behaviour is
 * deterministic and easy to reason about.
 */

export const GRID_COLUMNS = 12;
export const ROW_HEIGHT = 80;
export const GAP = 12;

export interface GridRect {
  x: number;
  y: number;
  w: number;
  h: number;
}

type RectSource = {
  x: number;
  y: number;
  w: number;
  h: number;
};

function positiveInt(value: number, fallback = 1): number {
  if (!Number.isFinite(value)) return fallback;
  return Math.max(1, Math.round(value));
}

function int(value: number, fallback = 0): number {
  if (!Number.isFinite(value)) return fallback;
  return Math.round(value);
}

/** Clamp a rect so it always spans at least one cell and stays in 12 columns. */
export function clampRect(
  rect: RectSource,
  columns = GRID_COLUMNS,
): GridRect {
  const maxColumns = Math.max(1, int(columns, GRID_COLUMNS));
  const w = Math.min(positiveInt(rect.w), maxColumns);
  // The backend also caps a widget's row span at the column count; matching
  // it here keeps a resize from producing a document save would reject.
  const h = Math.min(positiveInt(rect.h), maxColumns);
  const x = Math.max(0, Math.min(int(rect.x), maxColumns - w));
  const y = Math.max(0, int(rect.y));
  return { x, y, w, h };
}

/** Round a grid rect to whole cells and clamp it; used on drag/resize end. */
export function snapRect(
  rect: RectSource,
  columns = GRID_COLUMNS,
): GridRect {
  return clampRect(
    {
      x: int(rect.x),
      y: int(rect.y),
      w: positiveInt(rect.w),
      h: positiveInt(rect.h),
    },
    columns,
  );
}

/** True when two grid rects share at least one cell. */
export function overlaps(a: GridRect, b: GridRect): boolean {
  return (
    a.x < b.x + b.w &&
    b.x < a.x + a.w &&
    a.y < b.y + b.h &&
    b.y < a.y + a.h
  );
}

/**
 * First top-left free position for a new widget. Scans row by row, then
 * left to right, so repeated inserts from the palette pack predictably.
 */
export function findFreeSlot(
  widgets: Pick<DashboardWidget, "x" | "y" | "w" | "h">[],
  w: number,
  h: number,
  columns = GRID_COLUMNS,
): GridRect {
  const size = clampRect({ x: 0, y: 0, w, h }, columns);
  const maxY = widgets.reduce(
    (bottom, widget) => Math.max(bottom, widget.y + widget.h),
    0,
  );
  // One extra band below existing content is always free for the scan to end.
  const limit = maxY + size.h + 1;
  for (let y = 0; y <= limit; y += 1) {
    for (let x = 0; x <= columns - size.w; x += 1) {
      const candidate = { x, y, w: size.w, h: size.h };
      const blocked = widgets.some((widget) =>
        overlaps(candidate, {
          x: widget.x,
          y: widget.y,
          w: widget.w,
          h: widget.h,
        }),
      );
      if (!blocked) return candidate;
    }
  }
  return { x: 0, y: limit + 1, w: size.w, h: size.h };
}

/**
 * Pixel metrics for a canvas of `width` px. The canvas uses these for
 * pointer maths and for the dashed backdrop.
 */
export function gridMetrics(
  width: number,
  columns = GRID_COLUMNS,
  rowHeight = ROW_HEIGHT,
  gap = GAP,
) {
  const safeWidth = Math.max(0, width);
  const cellWidth = Math.max(
    0,
    (safeWidth - gap * (columns - 1)) / columns,
  );
  return {
    cellWidth,
    columnStep: cellWidth + gap,
    rowStep: rowHeight + gap,
    width: safeWidth,
  };
}
