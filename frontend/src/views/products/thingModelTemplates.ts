import {
  propertyRow,
  type EventLevel,
  type NamedRow,
  type PropertyRow,
  type PropertyType,
} from "./modelTypes";

/** Device-type presets so a new product starts with fields instead of JSON. */

export interface TemplateField {
  key: string;
  name: string;
  type: PropertyType;
  unit?: string;
  access?: "r" | "w" | "rw";
  min?: number;
  max?: number;
  precision?: number;
  values?: string[];
  required?: boolean;
  children?: TemplateField[];
}

export interface TemplateEvent {
  key: string;
  name: string;
  level: EventLevel;
  params?: TemplateField[];
}

export interface TemplateService {
  key: string;
  name: string;
  input?: TemplateField[];
  output?: TemplateField[];
}

export interface ThingModelTemplate {
  id: string;
  name: string;
  description: string;
  properties: TemplateField[];
  events: TemplateEvent[];
  services: TemplateService[];
}

export const THING_MODEL_TEMPLATES: ThingModelTemplate[] = [
  {
    id: "environment",
    name: "温湿度传感器",
    description: "温度、湿度两个只读数值，附高温/低温事件。",
    properties: [
      {
        key: "temperature",
        name: "温度",
        type: "number",
        unit: "°C",
        min: -40,
        max: 125,
        precision: 1,
      },
      {
        key: "humidity",
        name: "湿度",
        type: "number",
        unit: "%",
        min: 0,
        max: 100,
        precision: 1,
      },
    ],
    events: [
      { key: "high_temperature", name: "高温", level: "warning" },
      { key: "low_temperature", name: "低温", level: "warning" },
    ],
    services: [],
  },
  {
    id: "meter",
    name: "电力仪表",
    description: "电压、电流、功率、电量等常用电气量。",
    properties: [
      { key: "voltage", name: "电压", type: "number", unit: "V", min: 0, max: 500, precision: 1 },
      { key: "current", name: "电流", type: "number", unit: "A", min: 0, max: 100, precision: 2 },
      { key: "active_power", name: "有功功率", type: "number", unit: "kW", min: -100, max: 100, precision: 2 },
      { key: "energy", name: "累计电量", type: "number", unit: "kWh", min: 0, max: 1000000000, precision: 2 },
      { key: "power_factor", name: "功率因数", type: "number", min: -1, max: 1, precision: 2 },
    ],
    events: [
      { key: "over_voltage", name: "过压", level: "warning" },
      { key: "over_current", name: "过流", level: "critical" },
    ],
    services: [{ key: "reset_energy", name: "电量清零" }],
  },
  {
    id: "pump",
    name: "水泵",
    description: "运行状态、流量、压力、转速，含启停与调速服务。",
    properties: [
      { key: "running", name: "运行状态", type: "boolean", access: "r" },
      { key: "flow", name: "流量", type: "number", unit: "m³/h", min: 0, max: 1000, precision: 2 },
      { key: "outlet_pressure", name: "出口压力", type: "number", unit: "MPa", min: 0, max: 10, precision: 2 },
      { key: "speed", name: "转速", type: "integer", unit: "r/min", min: 0, max: 3000 },
      { key: "current", name: "电流", type: "number", unit: "A", min: 0, max: 200, precision: 2 },
    ],
    events: [
      { key: "dry_run", name: "干转", level: "critical" },
      { key: "overload", name: "过载", level: "critical" },
    ],
    services: [
      { key: "start", name: "启动" },
      { key: "stop", name: "停止" },
      {
        key: "set_speed",
        name: "设定转速",
        input: [
          {
            key: "speed",
            name: "目标转速",
            type: "integer",
            unit: "r/min",
            access: "w",
            min: 0,
            max: 3000,
            required: true,
          },
        ],
      },
    ],
  },
  {
    id: "compressor",
    name: "空压机",
    description: "排气压力、排气温度、运行状态与负载率。",
    properties: [
      { key: "pressure", name: "排气压力", type: "number", unit: "MPa", min: 0, max: 2, precision: 2 },
      { key: "temperature", name: "排气温度", type: "number", unit: "°C", min: 0, max: 150, precision: 1 },
      { key: "running", name: "运行状态", type: "boolean", access: "r" },
      { key: "load_rate", name: "负载率", type: "number", unit: "%", min: 0, max: 100, precision: 1 },
    ],
    events: [
      { key: "over_pressure", name: "超压", level: "critical" },
      { key: "over_temperature", name: "超温", level: "critical" },
    ],
    services: [
      { key: "start", name: "启动" },
      { key: "stop", name: "停止" },
    ],
  },
  {
    id: "cold_storage",
    name: "冷库",
    description: "库温、湿度与门状态，含温度越限和开门超时事件。",
    properties: [
      { key: "temperature", name: "库温", type: "number", unit: "°C", min: -40, max: 40, precision: 1 },
      { key: "humidity", name: "湿度", type: "number", unit: "%", min: 0, max: 100, precision: 1 },
      { key: "door", name: "门状态", type: "boolean", access: "r" },
    ],
    events: [
      { key: "temp_out_of_range", name: "温度越限", level: "warning" },
      { key: "door_open", name: "开门超时", level: "warning" },
    ],
    services: [],
  },
  {
    id: "environment_station",
    name: "环境监测站",
    description: "PM2.5、PM10、二氧化碳、温度、湿度。",
    properties: [
      { key: "pm25", name: "PM2.5", type: "number", unit: "μg/m³", min: 0, max: 1000, precision: 0 },
      { key: "pm10", name: "PM10", type: "number", unit: "μg/m³", min: 0, max: 1000, precision: 0 },
      { key: "co2", name: "二氧化碳", type: "number", unit: "ppm", min: 0, max: 5000, precision: 0 },
      { key: "temperature", name: "温度", type: "number", unit: "°C", min: -40, max: 85, precision: 1 },
      { key: "humidity", name: "湿度", type: "number", unit: "%", min: 0, max: 100, precision: 1 },
    ],
    events: [{ key: "pm_high", name: "颗粒物超标", level: "warning" }],
    services: [],
  },
  {
    id: "plc_io",
    name: "通用 PLC 点位",
    description: "4 路开关量、2 路模拟量，适合先接上数据再改名。",
    properties: [
      { key: "di_1", name: "开关量输入 1", type: "boolean", access: "r" },
      { key: "di_2", name: "开关量输入 2", type: "boolean", access: "r" },
      { key: "di_3", name: "开关量输入 3", type: "boolean", access: "r" },
      { key: "di_4", name: "开关量输入 4", type: "boolean", access: "r" },
      { key: "ai_1", name: "模拟量输入 1", type: "number", precision: 2 },
      { key: "ai_2", name: "模拟量输入 2", type: "number", precision: 2 },
    ],
    events: [],
    services: [],
  },
  {
    id: "blank",
    name: "空白产品",
    description: "从零开始，自己添加属性、事件和服务。",
    properties: [],
    events: [],
    services: [],
  },
];

export interface TemplateTarget {
  properties: PropertyRow[];
  events: NamedRow[];
  services: NamedRow[];
}

function toRow(field: TemplateField): PropertyRow {
  return propertyRow({
    key: field.key,
    name: field.name,
    type: field.type,
    access: field.access ?? "r",
    unit: field.unit,
    min: field.min,
    max: field.max,
    precision: field.precision,
    values: field.values,
    required: field.required,
    properties: field.children?.map((child) => ({
      key: child.key,
      name: child.name,
      type: child.type,
      access: child.access ?? "r",
      unit: child.unit,
      min: child.min,
      max: child.max,
      precision: child.precision,
      values: child.values,
      properties: child.children ?? [],
    })),
  });
}

function paramRow(field: TemplateField): PropertyRow {
  const row = toRow(field);
  row.access = field.access ?? "w";
  row.required = field.required === true;
  return row;
}

export interface TemplateApplyResult {
  properties: number;
  events: number;
  services: number;
}

/** Append a template without overwriting fields the user already has. */
export function appendTemplate(
  target: TemplateTarget,
  template: ThingModelTemplate,
): TemplateApplyResult {
  const propertyKeys = new Set(target.properties.map((row) => row.key));
  let properties = 0;
  for (const field of template.properties) {
    if (propertyKeys.has(field.key)) continue;
    target.properties.push(toRow(field));
    propertyKeys.add(field.key);
    properties += 1;
  }

  const eventKeys = new Set(target.events.map((row) => row.key));
  let events = 0;
  for (const event of template.events) {
    if (eventKeys.has(event.key)) continue;
    target.events.push({
      key: event.key,
      name: event.name,
      level: event.level,
      params: (event.params ?? []).map(paramRow),
    });
    eventKeys.add(event.key);
    events += 1;
  }

  const serviceKeys = new Set(target.services.map((row) => row.key));
  let services = 0;
  for (const service of template.services) {
    if (serviceKeys.has(service.key)) continue;
    target.services.push({
      key: service.key,
      name: service.name,
      input: (service.input ?? []).map(paramRow),
      output: (service.output ?? []).map(paramRow),
    });
    serviceKeys.add(service.key);
    services += 1;
  }
  return { properties, events, services };
}

function fieldPayload(field: TemplateField): Record<string, unknown> {
  const payload: Record<string, unknown> = {
    key: field.key,
    name: field.name,
    type: field.type,
    access: field.access ?? "r",
  };
  if (field.unit) payload.unit = field.unit;
  if (field.min !== undefined) payload.min = field.min;
  if (field.max !== undefined) payload.max = field.max;
  if (field.precision !== undefined) payload.precision = field.precision;
  if (field.values) payload.values = field.values;
  if (field.required !== undefined) payload.required = field.required;
  if (field.children && field.children.length > 0) {
    payload.properties = field.children.map(fieldPayload);
  }
  return payload;
}

/** Plain thing-model JSON for product creation. */
export function templateThingModel(
  template: ThingModelTemplate,
): Record<string, unknown> {
  return {
    schemaVersion: 2,
    properties: template.properties.map(fieldPayload),
    events: template.events.map((event) => ({
      key: event.key,
      name: event.name,
      level: event.level,
      params: (event.params ?? []).map(fieldPayload),
    })),
    services: template.services.map((service) => ({
      key: service.key,
      name: service.name,
      input: (service.input ?? []).map(fieldPayload),
      output: (service.output ?? []).map(fieldPayload),
    })),
  };
}
