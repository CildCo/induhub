import type { IconName } from "../../components/icons/icons";
import {
  WIDGET_DEFINITIONS,
  getWidgetDefinition,
} from "./widgets/registry";

/**
 * Single source of truth for the dashboard document the editor reads and
 * writes. The API mirrors these shapes; keep `key` (not `name`) on variables
 * so the frontend matches the backend contract.
 */

export type WidgetType =
  | "timeseries"
  | "gauge"
  | "stat"
  | "table"
  | "text"
  | "tank"
  | "pump"
  | "valve"
  | "status"
  | "alarm-list"
  | "pipe"
  | "connector"
  | "command-button"
  | "alarm-banner"
  | "asset-attributes";

export interface WidgetRect {
  x: number;
  y: number;
  w: number;
  h: number;
}

/**
 * Optional per-widget rect overrides authored on the same 12-column grid.
 * The stage picks one by measured width and then applies its normal column
 * scaling, so these values are never pre-scaled.
 */
export interface WidgetBreakpoints {
  sm?: WidgetRect;
  md?: WidgetRect;
}

export interface DashboardWidget {
  id: string;
  type: WidgetType;
  title: string;
  x: number;
  y: number;
  w: number;
  h: number;
  config: Record<string, unknown>;
  breakpoints?: WidgetBreakpoints;
}

export type VariableType = "device" | "point" | "site";

export interface DashboardVariable {
  key: string;
  type: VariableType;
  default: number | string;
  label?: string;
}

export type EntitySelectorType = "device" | "site" | "product" | "group" | "tag";

export interface DashboardEntity {
  key: string;
  name?: string;
  selector: {
    type: EntitySelectorType;
    id?: number;
    key?: string;
    value?: string;
  };
}

export interface ResolvedDashboardEntity extends DashboardEntity {
  device_ids: number[];
}

export type DashboardRange = "1h" | "24h" | "7d" | "30d";
export type DashboardTheme = "light" | "control";
export type DashboardMode = "grid" | "scada";

export interface DashboardLayout {
  columns: number;
  rowHeight: number;
  gap: number;
  /** Shared time window every widget uses unless it opts out. */
  time_window?: { range: DashboardRange };
  theme?: DashboardTheme;
  mode?: DashboardMode;
  /** When true (the default) the stage picks 12/6/3 columns by width. */
  responsive?: boolean;
  /** Forward-compatible document fields (the API stores layout as JSON). */
  [key: string]: unknown;
}

export interface DashboardSettings {
  timeRange: DashboardRange;
  theme: DashboardTheme;
  mode: DashboardMode;
  responsive: boolean;
}

export const DASHBOARD_RANGES: DashboardRange[] = ["1h", "24h", "7d", "30d"];

export const DEFAULT_DASHBOARD_SETTINGS: DashboardSettings = {
  timeRange: "24h",
  theme: "light",
  mode: "grid",
  responsive: true,
};

export function isDashboardRange(value: unknown): value is DashboardRange {
  return (
    typeof value === "string" &&
    (DASHBOARD_RANGES as string[]).includes(value)
  );
}

/**
 * Reads the optional dashboard settings out of a stored layout. Older
 * documents only carry `columns,rowHeight,gap`, so every field falls back to
 * its default instead of being written back.
 */
export function dashboardSettingsFrom(
  layout: Partial<DashboardLayout> | null | undefined,
): DashboardSettings {
  const range = layout?.time_window?.range;
  return {
    timeRange: isDashboardRange(range)
      ? range
      : DEFAULT_DASHBOARD_SETTINGS.timeRange,
    theme:
      layout?.theme === "control"
        ? "control"
        : DEFAULT_DASHBOARD_SETTINGS.theme,
    mode:
      layout?.mode === "scada"
        ? "scada"
        : DEFAULT_DASHBOARD_SETTINGS.mode,
    responsive: layout?.responsive !== false,
  };
}

/**
 * The widget registry is the single source for widget metadata. These exports
 * keep the historical names working for existing components and tests.
 */
export const WIDGET_TYPES: WidgetType[] = WIDGET_DEFINITIONS.map(
  (definition) => definition.type,
);

export const WIDGET_LABELS: Record<WidgetType, string> = Object.fromEntries(
  WIDGET_DEFINITIONS.map((definition) => [definition.type, definition.label]),
) as Record<WidgetType, string>;

/** Industrial glyph per widget type, drawn by IndustrialIcon. */
export const WIDGET_ICONS: Record<WidgetType, IconName> = Object.fromEntries(
  WIDGET_DEFINITIONS.map((definition) => [definition.type, definition.icon]),
) as Record<WidgetType, IconName>;

export function isWidgetType(value: unknown): value is WidgetType {
  return typeof value === "string" && WIDGET_TYPES.includes(value as WidgetType);
}

/**
 * Initial config for a new widget. Values live in the registry; this wrapper
 * remains for callers that only need a config and not the whole definition.
 */
export function defaultWidgetConfig(type: WidgetType): Record<string, unknown> {
  return getWidgetDefinition(type).defaultConfig();
}

export interface WidgetSize {
  w: number;
  h: number;
}

/** Default footprint on the 12-column grid, sourced from the registry. */
export function WIDGET_DEFAULT_SIZE(type: WidgetType): WidgetSize {
  const definition = getWidgetDefinition(type);
  return { w: definition.defaultW, h: definition.defaultH };
}

/** Variable keys become `${key}` placeholders and must stay regex-safe. */
export const VARIABLE_KEY_RE = /^[a-z][a-z0-9_]*$/;

export const MAX_VARIABLES = 20;

/**
 * Returns a user-facing error for the first invalid variable, or null when
 * every row is saveable. Duplicate keys are rejected here as well as inline
 * by the editor.
 */
export function validateVariables(
  variables: DashboardVariable[],
): string | null {
  if (variables.length > MAX_VARIABLES) {
    return `变量不能超过 ${MAX_VARIABLES} 个`;
  }
  const seen = new Set<string>();
  for (const [index, variable] of variables.entries()) {
    if (!variable.key) return `第 ${index + 1} 个变量缺少变量名`;
    if (!VARIABLE_KEY_RE.test(variable.key)) {
      return `变量名「${variable.key}」必须以小写字母开头，仅含小写字母、数字和下划线`;
    }
    if (seen.has(variable.key)) return `变量名「${variable.key}」重复`;
    seen.add(variable.key);
  }
  return null;
}
