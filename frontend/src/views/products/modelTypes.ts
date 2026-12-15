/**
 * Shared row shapes and labels for the thing-model editor.
 *
 * The editor speaks "fields", not JSON: properties, event parameters, service
 * parameters and object children are all the same row shape. JSON stays an
 * import/export detail.
 */

export type PropertyType =
  | "number"
  | "integer"
  | "boolean"
  | "string"
  | "enum"
  | "object";
export type AccessMode = "r" | "w" | "rw";
export type EventLevel = "info" | "warning" | "critical";

export interface PropertyRow {
  key: string;
  name: string;
  type: PropertyType;
  access: AccessMode;
  unit: string;
  min: string;
  max: string;
  precision: string;
  max_length: string;
  values: string;
  children: PropertyRow[];
  required: boolean;
  /** Last identifier generated from the name; cleared once the user edits it. */
  autoKey?: string;
  /** Original server object, kept so unknown extension keys survive a draft. */
  raw?: Record<string, unknown>;
}

export interface NamedRow {
  key: string;
  name: string;
  level?: EventLevel;
  params?: PropertyRow[];
  input?: PropertyRow[];
  output?: PropertyRow[];
  /** Last identifier generated from the name; cleared once the user edits it. */
  autoKey?: string;
  /** Original server object, kept so unknown extension keys survive a draft. */
  raw?: Record<string, unknown>;
}

export const PROPERTY_TYPE_OPTIONS: Array<{
  value: PropertyType;
  label: string;
}> = [
  { value: "number", label: "数值" },
  { value: "integer", label: "整数" },
  { value: "boolean", label: "开关" },
  { value: "string", label: "文本" },
  { value: "enum", label: "选项" },
  { value: "object", label: "组合" },
];

export const ACCESS_OPTIONS: Array<{ value: AccessMode; label: string }> = [
  { value: "r", label: "只读" },
  { value: "rw", label: "可读写" },
  { value: "w", label: "只写" },
];

export const EVENT_LEVEL_OPTIONS: Array<{
  value: EventLevel;
  label: string;
}> = [
  { value: "info", label: "提示" },
  { value: "warning", label: "警告" },
  { value: "critical", label: "严重" },
];

export const COMMON_UNITS = [
  "°C",
  "%",
  "V",
  "A",
  "kW",
  "kWh",
  "Hz",
  "MPa",
  "kPa",
  "m³/h",
  "m",
  "mm",
  "r/min",
  "ppm",
  "μg/m³",
];

export const KEY_RE = /^[a-z][a-z0-9_]{0,63}$/;
export const PROPERTY_TYPES: PropertyType[] = PROPERTY_TYPE_OPTIONS.map(
  (option) => option.value,
);
export const ACCESS_MODES: AccessMode[] = ACCESS_OPTIONS.map(
  (option) => option.value,
);
export const EVENT_LEVELS: EventLevel[] = EVENT_LEVEL_OPTIONS.map(
  (option) => option.value,
);

/** Common Chinese field names mapped to a stable English key. */
const NAME_KEYS: Array<[RegExp, string]> = [
  [/累计电量|电量|电能/, "energy"],
  [/无功功率/, "reactive_power"],
  [/有功功率|功率因数|功率/, "power"],
  [/温度/, "temperature"],
  [/湿度/, "humidity"],
  [/压力/, "pressure"],
  [/液位|水位/, "level"],
  [/流量/, "flow"],
  [/电压/, "voltage"],
  [/电流/, "current"],
  [/频率/, "frequency"],
  [/转速|速度/, "speed"],
  [/运行状态|运行/, "running"],
  [/开关状态|开关/, "switch"],
  [/门状态|门/, "door"],
  [/负载率|负荷/, "load_rate"],
  [/模式/, "mode"],
  [/阈值|上限/, "high_limit"],
  [/下限/, "low_limit"],
  [/过热/, "overheat"],
  [/超温/, "over_temperature"],
  [/过压/, "over_voltage"],
  [/过流/, "over_current"],
  [/过载/, "overload"],
  [/干转/, "dry_run"],
  [/状态/, "status"],
  [/故障/, "fault"],
  [/告警|报警/, "alarm"],
  [/颗粒物|粉尘/, "pm"],
];

function cleanKey(value: string): string {
  return value
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9_]+/g, "_")
    .replace(/^_+|_+$/g, "")
    .slice(0, 56);
}

function uniqueKey(base: string, used: Set<string>): string {
  if (!used.has(base)) return base;
  let index = 2;
  while (used.has(`${base}_${index}`)) index += 1;
  return `${base}_${index}`;
}

/** Suggest an identifier from a display name; never returns an invalid key. */
export function suggestKey(
  name: string,
  prefix: "p" | "e" | "s",
  used: Set<string>,
): string {
  const text = name.trim();
  let base = "";
  for (const [pattern, key] of NAME_KEYS) {
    if (pattern.test(text)) {
      base = key;
      break;
    }
  }
  if (!base) {
    let index = 1;
    while (used.has(`${prefix}${index}`)) index += 1;
    base = `${prefix}${index}`;
  }
  return uniqueKey(base, used);
}

/** Convert a point code (`T01`, `P01`) into a valid property key. */
export function keyFromPointCode(
  code: string,
  name: string,
  used: Set<string>,
): string {
  const base = cleanKey(code);
  if (base && /^[a-z]/.test(base)) return uniqueKey(base, used);
  if (base) return uniqueKey(`p_${base}`, used);
  return suggestKey(name, "p", used);
}

export function propertyTypeFromPoint(dataType: string): PropertyType {
  if (dataType === "boolean" || dataType === "bool") return "boolean";
  if (dataType === "string") return "string";
  if (dataType === "integer" || dataType === "int") return "integer";
  return "number";
}

function asRecord(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

function isPropertyType(value: unknown): value is PropertyType {
  return PROPERTY_TYPES.includes(value as PropertyType);
}

function isAccess(value: unknown): value is AccessMode {
  return ACCESS_MODES.includes(value as AccessMode);
}

function textValue(value: unknown): string {
  return typeof value === "string" ? value : "";
}

function numberText(value: unknown): string {
  return typeof value === "number" && Number.isFinite(value) ? String(value) : "";
}

function valuesText(value: unknown): string {
  return Array.isArray(value)
    ? value.filter((item): item is string => typeof item === "string").join(", ")
    : "";
}

function cloneRecord(value: Record<string, unknown>): Record<string, unknown> {
  // The source may be a Vue reactive proxy, which structuredClone rejects.
  return JSON.parse(JSON.stringify(value)) as Record<string, unknown>;
}

export function propertyRow(raw: unknown): PropertyRow {
  const source = asRecord(raw);
  return {
    key: textValue(source.key),
    name: textValue(source.name),
    type: isPropertyType(source.type) ? source.type : "number",
    access: isAccess(source.access) ? source.access : "r",
    unit: textValue(source.unit),
    min: numberText(source.min),
    max: numberText(source.max),
    precision: numberText(source.precision),
    max_length: numberText(source.max_length),
    values: valuesText(source.values),
    children: Array.isArray(source.properties)
      ? source.properties.map(propertyRow)
      : [],
    required: source.required === true,
    raw: cloneRecord(source),
  };
}

export function emptyProperty(): PropertyRow {
  return {
    key: "",
    name: "",
    type: "number",
    access: "rw",
    unit: "",
    min: "",
    max: "",
    precision: "",
    max_length: "",
    values: "",
    children: [],
    required: false,
  };
}

export function cloneRows(rows: PropertyRow[]): PropertyRow[] {
  return JSON.parse(JSON.stringify(rows)) as PropertyRow[];
}

export function splitValues(text: string): string[] {
  return text
    .split(",")
    .map((value) => value.trim())
    .filter((value) => value.length > 0);
}

export function formatRows(rows: PropertyRow[]): string {
  return JSON.stringify(rows, null, 2);
}

function parseNumber(text: string): number | null {
  if (!text.trim()) return null;
  const value = Number(text);
  return Number.isFinite(value) ? value : null;
}

function parseInteger(text: string): number | null {
  if (!text.trim()) return null;
  const value = Number(text);
  return Number.isInteger(value) ? value : null;
}

/** Validate a list of field rows (parameters or object children). */
export function validateFieldRows(
  rows: PropertyRow[],
  path: string,
): string[] {
  const issues: string[] = [];
  const seen = new Set<string>();
  rows.forEach((row, index) => {
    const label = `${path}第 ${index + 1} 项`;
    if (!KEY_RE.test(row.key)) {
      issues.push(`${label}：标识必须以小写字母开头，只能包含小写字母、数字和下划线`);
    } else if (seen.has(row.key)) {
      issues.push(`${label}：标识 ${row.key} 重复`);
    }
    if (row.key) seen.add(row.key);
    if (!row.name.trim()) issues.push(`${label}：名称不能为空`);

    if (row.type === "number" || row.type === "integer") {
      const low = parseNumber(row.min);
      const high = parseNumber(row.max);
      if (row.min.trim() && low === null) {
        issues.push(`${label}：最小值必须是数字`);
      }
      if (row.max.trim() && high === null) {
        issues.push(`${label}：最大值必须是数字`);
      }
      if (low !== null && high !== null && low >= high) {
        issues.push(`${label}：最小值必须小于最大值`);
      }
      if (row.precision.trim()) {
        const precision = parseInteger(row.precision);
        if (precision === null || precision < 0 || precision > 6) {
          issues.push(`${label}：小数位必须是 0~6 的整数`);
        }
      }
    } else if (row.type === "string" && row.max_length.trim()) {
      const maxLength = parseInteger(row.max_length);
      if (maxLength === null || maxLength < 1 || maxLength > 4096) {
        issues.push(`${label}：最大长度必须是 1~4096`);
      }
    } else if (row.type === "enum") {
      const values = splitValues(row.values);
      if (values.length === 0 || new Set(values).size !== values.length) {
        issues.push(`${label}：选项值不能为空且不能重复`);
      }
    } else if (row.type === "object") {
      issues.push(...validateFieldRows(row.children, `${label} 的子属性`));
    }
  });
  return issues;
}
