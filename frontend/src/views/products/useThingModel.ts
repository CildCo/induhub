import { computed, onBeforeUnmount, reactive, ref } from "vue";
import { productsApi, type ModelVersion, type Product } from "../../api/d2";
import { apiErrorDetails, errorMessage } from "../../api/errors";
import {
  ACCESS_MODES,
  EVENT_LEVELS,
  KEY_RE,
  PROPERTY_TYPES,
  propertyRow,
  splitValues,
  suggestKey,
  validateFieldRows,
  type NamedRow,
  type PropertyRow,
} from "./modelTypes";
import {
  appendTemplate,
  type TemplateApplyResult,
  type ThingModelTemplate,
} from "./thingModelTemplates";

/**
 * Thing-model draft state for the product detail editor.
 *
 * Rows keep the values the user typed (strings for numbers) so a half-finished
 * form is never coerced behind their back. `validate()` mirrors the server
 * rules in `core/thing_model.py`; the server stays authoritative and its 422
 * `details` are mapped back onto the same rows.
 */

export interface ModelDraft {
  schemaVersion: 2;
  properties: PropertyRow[];
  events: NamedRow[];
  services: NamedRow[];
}

export type ModelCollection = "properties" | "events" | "services";

export interface ModelIssue {
  collection: ModelCollection;
  /** Row index, or -1 when the server could not identify a single row. */
  index: number;
  field: string;
  message: string;
}

function cloneRecord(value: Record<string, unknown>): Record<string, unknown> {
  // The source may be a Vue reactive proxy, which structuredClone rejects.
  // Thing models are JSON-safe, so a JSON round trip is the correct copy.
  return JSON.parse(JSON.stringify(value)) as Record<string, unknown>;
}

function asRecord(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

function textValue(value: unknown): string {
  return typeof value === "string" ? value : "";
}

function params(raw: unknown): PropertyRow[] {
  return Array.isArray(raw) ? raw.map(propertyRow) : [];
}

function eventRow(raw: unknown): NamedRow {
  const source = asRecord(raw);
  return {
    key: textValue(source.key),
    name: textValue(source.name),
    level: EVENT_LEVELS.includes(source.level as never)
      ? (source.level as NamedRow["level"])
      : "info",
    params: params(source.params),
    raw: cloneRecord(source),
  };
}

function serviceRow(raw: unknown): NamedRow {
  const source = asRecord(raw);
  return {
    key: textValue(source.key),
    name: textValue(source.name),
    input: params(source.input),
    output: params(source.output),
    raw: cloneRecord(source),
  };
}

export function createModelDraft(
  raw: Record<string, unknown> | null | undefined,
): ModelDraft {
  const source = asRecord(raw);
  return {
    schemaVersion: 2,
    properties: Array.isArray(source.properties)
      ? source.properties.map(propertyRow)
      : [],
    events: Array.isArray(source.events) ? source.events.map(eventRow) : [],
    services: Array.isArray(source.services)
      ? source.services.map(serviceRow)
      : [],
  };
}

function emptyProperty(): PropertyRow {
  return propertyRow({
    key: "",
    name: "",
    type: "number",
    access: "rw",
  });
}

function emptyEvent(): NamedRow {
  return { key: "", name: "", level: "info", params: [] };
}

function emptyService(): NamedRow {
  return { key: "", name: "", input: [], output: [] };
}

function parseFiniteNumber(text: string): number | null {
  if (!text.trim()) return null;
  const value = Number(text);
  return Number.isFinite(value) ? value : null;
}

function parseInteger(text: string): number | null {
  if (!text.trim()) return null;
  const value = Number(text);
  return Number.isInteger(value) ? value : null;
}

function pushKeyAndName(
  row: { key: string; name: string },
  index: number,
  collection: ModelCollection,
  seen: Set<string>,
  issues: ModelIssue[],
): void {
  if (!KEY_RE.test(row.key)) {
    issues.push({
      collection,
      index,
      field: "key",
      message: "标识必须以小写字母开头，只能包含小写字母、数字和下划线",
    });
  } else if (seen.has(row.key)) {
    issues.push({
      collection,
      index,
      field: "key",
      message: `标识重复：${row.key}`,
    });
  }
  if (row.key) seen.add(row.key);
  if (!row.name.trim()) {
    issues.push({
      collection,
      index,
      field: "name",
      message: "名称不能为空",
    });
  }
}

function collectIssues(model: ModelDraft): ModelIssue[] {
  const issues: ModelIssue[] = [];

  const propertyKeys = new Set<string>();
  model.properties.forEach((row, index) => {
    pushKeyAndName(row, index, "properties", propertyKeys, issues);
    if (!PROPERTY_TYPES.includes(row.type)) {
      issues.push({
        collection: "properties",
        index,
        field: "type",
        message: "类型不支持",
      });
    }
    if (!ACCESS_MODES.includes(row.access)) {
      issues.push({
        collection: "properties",
        index,
        field: "access",
        message: "访问方式只能是只读、只写或可读写",
      });
    }

    if (row.type === "number" || row.type === "integer") {
      const low = parseFiniteNumber(row.min);
      const high = parseFiniteNumber(row.max);
      if (row.min.trim() && low === null) {
        issues.push({
          collection: "properties",
          index,
          field: "min",
          message: "最小值必须是数字",
        });
      }
      if (row.max.trim() && high === null) {
        issues.push({
          collection: "properties",
          index,
          field: "max",
          message: "最大值必须是数字",
        });
      }
      if (low !== null && high !== null && low >= high) {
        issues.push({
          collection: "properties",
          index,
          field: "min",
          message: "最小值必须小于最大值",
        });
      }
      if (row.precision.trim()) {
        const precision = parseInteger(row.precision);
        if (precision === null || precision < 0 || precision > 6) {
          issues.push({
            collection: "properties",
            index,
            field: "precision",
            message: "小数位必须是 0~6 的整数",
          });
        }
      }
    } else if (row.type === "string" && row.max_length.trim()) {
      const maxLength = parseInteger(row.max_length);
      if (maxLength === null || maxLength < 1 || maxLength > 4096) {
        issues.push({
          collection: "properties",
          index,
          field: "max_length",
          message: "最大长度必须是 1~4096",
        });
      }
    } else if (row.type === "enum") {
      const values = splitValues(row.values);
      if (values.length === 0 || new Set(values).size !== values.length) {
        issues.push({
          collection: "properties",
          index,
          field: "values",
          message: "选项值不能为空且不能重复",
        });
      }
    } else if (row.type === "object") {
      if (row.children.length === 0) {
        issues.push({
          collection: "properties",
          index,
          field: "children",
          message: "组合类型至少需要一个子属性",
        });
      }
      const childIssues = validateFieldRows(
        row.children,
        `属性第 ${index + 1} 行的子属性`,
      );
      if (childIssues.length > 0) {
        issues.push({
          collection: "properties",
          index,
          field: "children",
          message: childIssues[0],
        });
      }
    }
  });

  const eventKeys = new Set<string>();
  model.events.forEach((row, index) => {
    pushKeyAndName(row, index, "events", eventKeys, issues);
    if (!EVENT_LEVELS.includes(row.level as never)) {
      issues.push({
        collection: "events",
        index,
        field: "level",
        message: "级别只能是提示、警告或严重",
      });
    }
    const paramIssues = validateFieldRows(
      row.params ?? [],
      `事件第 ${index + 1} 行的参数`,
    );
    if (paramIssues.length > 0) {
      issues.push({
        collection: "events",
        index,
        field: "params",
        message: paramIssues[0],
      });
    }
  });

  const serviceKeys = new Set<string>();
  model.services.forEach((row, index) => {
    pushKeyAndName(row, index, "services", serviceKeys, issues);
    for (const [field, label] of [
      ["input", "输入参数"],
      ["output", "输出参数"],
    ] as const) {
      const list = row[field] ?? [];
      const paramIssues = validateFieldRows(
        list,
        `服务第 ${index + 1} 行的${label}`,
      );
      if (paramIssues.length > 0) {
        issues.push({
          collection: "services",
          index,
          field,
          message: paramIssues[0],
        });
      }
    }
  });

  return issues;
}

function setOrDelete(
  target: Record<string, unknown>,
  field: string,
  value: unknown,
): void {
  if (value === null || value === undefined) {
    delete target[field];
    return;
  }
  target[field] = value;
}

function fieldPayload(
  row: PropertyRow,
  options: { param?: boolean } = {},
): Record<string, unknown> {
  // Unknown extension keys (`default`, `description`, vendor extensions)
  // survive because the payload starts from the raw server object.
  const payload = cloneRecord(row.raw ?? {});
  payload.key = row.key;
  payload.name = row.name;
  payload.type = row.type;
  payload.access = row.access;
  setOrDelete(payload, "unit", row.unit.trim() || null);

  if (row.type === "number" || row.type === "integer") {
    setOrDelete(payload, "min", parseFiniteNumber(row.min));
    setOrDelete(payload, "max", parseFiniteNumber(row.max));
    setOrDelete(payload, "precision", parseInteger(row.precision));
  } else {
    delete payload.min;
    delete payload.max;
    delete payload.precision;
  }

  if (row.type === "string") {
    setOrDelete(payload, "max_length", parseInteger(row.max_length));
  } else {
    delete payload.max_length;
  }

  if (row.type === "enum") {
    payload.values = splitValues(row.values);
  } else {
    delete payload.values;
  }

  if (row.type === "object") {
    payload.properties = row.children.map((child) => fieldPayload(child));
  } else {
    delete payload.properties;
  }

  if (options.param) {
    if (row.required) payload.required = true;
    else delete payload.required;
  }
  return payload;
}

function eventPayload(row: NamedRow): Record<string, unknown> {
  const payload = cloneRecord(row.raw ?? {});
  payload.key = row.key;
  payload.name = row.name;
  payload.level = row.level ?? "info";
  payload.params = (row.params ?? []).map((param) =>
    fieldPayload(param, { param: true }),
  );
  return payload;
}

function servicePayload(row: NamedRow): Record<string, unknown> {
  const payload = cloneRecord(row.raw ?? {});
  payload.key = row.key;
  payload.name = row.name;
  payload.input = (row.input ?? []).map((param) =>
    fieldPayload(param, { param: true }),
  );
  payload.output = (row.output ?? []).map((param) =>
    fieldPayload(param, { param: true }),
  );
  return payload;
}

function usedKeys(rows: Array<{ key: string }>, skipIndex: number): Set<string> {
  return new Set(
    rows.filter((_, index) => index !== skipIndex).map((row) => row.key),
  );
}

export function useThingModel(product: Product) {
  const model = reactive<ModelDraft>(createModelDraft(product.thing_model));
  const rawModel = cloneRecord(asRecord(product.thing_model));
  const issues = ref<ModelIssue[]>([]);
  const saving = ref(false);
  const error = ref("");
  const validationStarted = ref(false);
  let saveController: AbortController | null = null;
  let disposed = false;

  onBeforeUnmount(() => {
    disposed = true;
    saveController?.abort();
  });

  const summary = computed(() => {
    if (error.value) return error.value;
    if (issues.value.length > 0) {
      return `请先修正 ${issues.value.length} 处问题`;
    }
    return "";
  });

  function revalidate(): void {
    // Only refresh an error list the user has already seen; typing before the
    // first save should not paint the form red.
    if (!validationStarted.value) return;
    error.value = "";
    issues.value = collectIssues(model);
  }

  function addProperty(): void {
    model.properties.push(emptyProperty());
    revalidate();
  }

  function removeProperty(index: number): void {
    model.properties.splice(index, 1);
    revalidate();
  }

  function updateProperty(index: number, patch: Partial<PropertyRow>): void {
    const row = model.properties[index];
    if (!row) return;
    if ("key" in patch) row.autoKey = undefined;
    Object.assign(row, patch);
    if ("name" in patch && (!row.key.trim() || row.key === row.autoKey)) {
      row.key = suggestKey(row.name, "p", usedKeys(model.properties, index));
      row.autoKey = row.key;
    }
    revalidate();
  }

  function addEvent(): void {
    model.events.push(emptyEvent());
    revalidate();
  }

  function removeEvent(index: number): void {
    model.events.splice(index, 1);
    revalidate();
  }

  function updateEvent(index: number, patch: Partial<NamedRow>): void {
    const row = model.events[index];
    if (!row) return;
    if ("key" in patch) row.autoKey = undefined;
    Object.assign(row, patch);
    if ("name" in patch && (!row.key.trim() || row.key === row.autoKey)) {
      row.key = suggestKey(row.name, "e", usedKeys(model.events, index));
      row.autoKey = row.key;
    }
    revalidate();
  }

  function addService(): void {
    model.services.push(emptyService());
    revalidate();
  }

  function removeService(index: number): void {
    model.services.splice(index, 1);
    revalidate();
  }

  function updateService(index: number, patch: Partial<NamedRow>): void {
    const row = model.services[index];
    if (!row) return;
    if ("key" in patch) row.autoKey = undefined;
    Object.assign(row, patch);
    if ("name" in patch && (!row.key.trim() || row.key === row.autoKey)) {
      row.key = suggestKey(row.name, "s", usedKeys(model.services, index));
      row.autoKey = row.key;
    }
    revalidate();
  }

  function applyTemplate(template: ThingModelTemplate): TemplateApplyResult {
    const result = appendTemplate(model, template);
    revalidate();
    return result;
  }

  /** Append point-derived properties, skipping keys that already exist. */
  function importProperties(rows: PropertyRow[]): number {
    const keys = new Set(model.properties.map((row) => row.key));
    let added = 0;
    for (const row of rows) {
      if (keys.has(row.key)) continue;
      model.properties.push(row);
      keys.add(row.key);
      added += 1;
    }
    revalidate();
    return added;
  }

  /** Replace the draft with an imported model; returns false when invalid. */
  function replaceModel(payload: unknown): boolean {
    if (payload === null || typeof payload !== "object" || Array.isArray(payload)) {
      return false;
    }
    const source = payload as Record<string, unknown>;
    const looksLikeModel = ["properties", "events", "services"].some((key) =>
      Array.isArray(source[key]),
    );
    if (!looksLikeModel) return false;
    const next = createModelDraft(source);
    model.properties.splice(0, model.properties.length, ...next.properties);
    model.events.splice(0, model.events.length, ...next.events);
    model.services.splice(0, model.services.length, ...next.services);
    revalidate();
    return true;
  }

  function validate(): string[] {
    validationStarted.value = true;
    const next = collectIssues(model);
    issues.value = next;
    return next.map((issue) => issue.message);
  }

  function toPayload(): Record<string, unknown> {
    // Start from the original top-level model so extensions on the model
    // itself survive; only the canonical collections are rebuilt.
    const payload = cloneRecord(rawModel);
    payload.schemaVersion = 2;
    payload.properties = model.properties.map((row) => fieldPayload(row));
    payload.events = model.events.map(eventPayload);
    payload.services = model.services.map(servicePayload);
    return payload;
  }

  function applyServerError(reason: unknown): void {
    const message = errorMessage(reason);
    const details = apiErrorDetails(reason);
    const collection = details?.collection;
    const index = details?.index;
    const field = typeof details?.field === "string" ? details.field : "";
    const fieldText = field ? `，字段 ${field}` : "";

    if (collection === "properties" && typeof index === "number") {
      // Nested object children reuse the index space, so a row is only safe
      // to pin when the property has no object children.
      const hasObject = model.properties.some((row) => row.type === "object");
      const row = model.properties[index];
      if (!hasObject && row) {
        issues.value = [{ collection, index, field, message }];
        error.value = "服务端校验失败，请检查标出的字段";
      } else {
        issues.value = [
          {
            collection: "properties",
            index: -1,
            field,
            message: `属性校验失败${fieldText}：${message}`,
          },
        ];
        error.value = "服务端校验失败，请检查物模型";
      }
      return;
    }

    if (
      (collection === "events" || collection === "services") &&
      typeof index === "number"
    ) {
      // Parameter errors reuse the parameter index. Only the event `level`
      // field is exclusive enough to pin to a row.
      if (collection === "events" && field === "level" && model.events[index]) {
        issues.value = [{ collection, index, field, message }];
        error.value = "服务端校验失败，请检查标出的字段";
        return;
      }
      const label = collection === "events" ? "事件参数" : "服务参数";
      issues.value = [
        {
          collection,
          index: -1,
          field,
          message: `${label}校验失败${fieldText}：${message}`,
        },
      ];
      error.value = "服务端校验失败，请检查物模型";
      return;
    }

    error.value = `创建草稿失败：${message}`;
  }

  async function saveDraft(): Promise<ModelVersion | null> {
    if (saving.value || disposed) return null;
    error.value = "";
    const messages = validate();
    if (messages.length > 0) return null;

    saveController?.abort();
    const controller = new AbortController();
    saveController = controller;
    saving.value = true;
    try {
      const version = await productsApi.createVersion(
        product.id,
        toPayload(),
        controller.signal,
      );
      if (controller.signal.aborted || disposed) return null;
      return version;
    } catch (reason) {
      // A route change/unmount aborts the request; that is not a failure.
      if (controller.signal.aborted || disposed) return null;
      applyServerError(reason);
      return null;
    } finally {
      if (saveController === controller) {
        saveController = null;
        saving.value = false;
      }
    }
  }

  return {
    model,
    issues,
    saving,
    error,
    summary,
    addProperty,
    removeProperty,
    updateProperty,
    addEvent,
    removeEvent,
    updateEvent,
    addService,
    removeService,
    updateService,
    applyTemplate,
    importProperties,
    replaceModel,
    validate,
    toPayload,
    saveDraft,
  };
}
