import type { Component, Ref } from "vue";
import type { LatestReading } from "../../../api/d2";
import type {
  WidgetAlarm,
  WidgetMode,
  WidgetSeries,
  WidgetTableRow,
} from "../../../composables/useWidgetData";
import type { AssetAttribute } from "../../../api/d3";
import type { IconName } from "../../../components/icons/icons";
import type { WidgetType } from "../types";
import TrendWidget from "./TrendWidget.vue";
import GaugeWidget from "./GaugeWidget.vue";
import StatWidget from "./StatWidget.vue";
import TableWidget from "./TableWidget.vue";
import TextWidget from "./TextWidget.vue";
import TankWidget from "./TankWidget.vue";
import PumpWidget from "./PumpWidget.vue";
import ValveWidget from "./ValveWidget.vue";
import StatusWidget from "./StatusWidget.vue";
import AlarmListWidget from "./AlarmListWidget.vue";
import PipeWidget from "./PipeWidget.vue";
import ConnectorWidget from "./ConnectorWidget.vue";
import CommandButtonWidget from "./CommandButtonWidget.vue";
import AlarmBannerWidget from "./AlarmBannerWidget.vue";
import AssetAttributesWidget from "./AssetAttributesWidget.vue";

/**
 * Reactive data the renderer hands to a widget's `renderProps`. The renderer
 * passes refs (not resolved values) so each renderProps call stays inside the
 * template's reactive effect; implementations read `.value` and return plain
 * props for their component.
 */
export interface WidgetRenderContext {
  series: Ref<WidgetSeries[]>;
  latest: Ref<LatestReading[]>;
  rows: Ref<WidgetTableRow[]>;
  alarms: Ref<WidgetAlarm[]>;
  assetAttributes: Ref<AssetAttribute[]>;
  lastSeen: Ref<string | null>;
  resolution: Ref<string>;
  textContent: Ref<string>;
  config: Ref<Record<string, unknown>>;
  mode: Ref<WidgetMode>;
}

/**
 * Everything the dashboard needs to know about a widget type. Adding a widget
 * means adding one definition here: the palette, default size/config, and
 * renderer are all derived from it, so no switch statement needs editing.
 */
export interface WidgetDefinition {
  type: WidgetType;
  label: string;
  /** Palette grouping; declared here so the registry stays compile-time only. */
  category: string;
  /** One-line explanation shown in the gallery card and search. */
  description: string;
  icon: IconName;
  defaultW: number;
  defaultH: number;
  defaultConfig(): Record<string, unknown>;
  renderer: Component;
  renderProps(ctx: WidgetRenderContext): Record<string, unknown>;
  /** Shown instead of the generic hint when the binding is incomplete. */
  notConfiguredText?: string;
}

/** Identity helper that keeps each literal checked against the interface. */
export function defineWidget(
  definition: WidgetDefinition,
): WidgetDefinition {
  return definition;
}

export const WIDGET_REGISTRY: Record<WidgetType, WidgetDefinition> = {
  timeseries: defineWidget({
    type: "timeseries",
    label: "趋势图",
    category: "数据可视化",
    description: "按时间范围展示点位趋势曲线",
    icon: "dashboard",
    defaultW: 6,
    defaultH: 4,
    defaultConfig: () => ({
      device_id: "",
      point_codes: [],
      range: "24h",
      agg: "avg",
      live: false,
    }),
    renderer: TrendWidget,
    renderProps: (ctx) => ({
      series: ctx.series.value,
      latest: ctx.latest.value,
      resolution: ctx.resolution.value,
    }),
  }),
  gauge: defineWidget({
    type: "gauge",
    label: "仪表盘",
    category: "数据可视化",
    description: "用指针仪表展示单个点位当前值",
    icon: "sensor",
    defaultW: 3,
    defaultH: 4,
    defaultConfig: () => ({
      device_id: "",
      point_code: "",
      min: 0,
      max: 100,
      unit: "",
    }),
    renderer: GaugeWidget,
    renderProps: (ctx) => ({
      config: ctx.config.value,
      latest: ctx.latest.value,
    }),
  }),
  stat: defineWidget({
    type: "stat",
    label: "数值卡",
    category: "数据可视化",
    description: "突出显示单个点位的最新数值",
    icon: "terminal",
    defaultW: 3,
    defaultH: 2,
    defaultConfig: () => ({
      device_id: "",
      point_code: "",
      unit: "",
      precision: 1,
    }),
    renderer: StatWidget,
    renderProps: (ctx) => ({
      config: ctx.config.value,
      latest: ctx.latest.value,
    }),
  }),
  table: defineWidget({
    type: "table",
    label: "数据表",
    category: "数据可视化",
    description: "以表格汇总多个设备的最新点位",
    icon: "driver",
    defaultW: 6,
    defaultH: 4,
    defaultConfig: () => ({ device_ids: [], point_codes: [] }),
    renderer: TableWidget,
    renderProps: (ctx) => ({ rows: ctx.rows.value }),
  }),
  text: defineWidget({
    type: "text",
    label: "文本",
    category: "文本与告警",
    description: "在画布上放置说明文字",
    icon: "audit",
    defaultW: 4,
    defaultH: 2,
    defaultConfig: () => ({ content: "" }),
    renderer: TextWidget,
    renderProps: (ctx) => ({ content: ctx.textContent.value }),
  }),
  tank: defineWidget({
    type: "tank",
    label: "储罐",
    category: "工业设备",
    description: "按液位比例绘制储罐",
    icon: "tank",
    defaultW: 3,
    defaultH: 4,
    defaultConfig: () => ({
      device_id: "",
      point_code: "",
      min: 0,
      max: 100,
      unit: "",
    }),
    renderer: TankWidget,
    renderProps: (ctx) => ({
      config: ctx.config.value,
      latest: ctx.latest.value,
    }),
  }),
  pump: defineWidget({
    type: "pump",
    label: "泵",
    category: "工业设备",
    description: "展示泵的运行或停止状态",
    icon: "pump",
    defaultW: 2,
    defaultH: 2,
    defaultConfig: () => ({ device_id: "", point_code: "", on_value: 1 }),
    renderer: PumpWidget,
    renderProps: (ctx) => ({
      config: ctx.config.value,
      latest: ctx.latest.value,
    }),
  }),
  valve: defineWidget({
    type: "valve",
    label: "阀门",
    category: "工业设备",
    description: "展示阀门的开启或关闭状态",
    icon: "valve",
    defaultW: 2,
    defaultH: 2,
    defaultConfig: () => ({ device_id: "", point_code: "", open_value: 1 }),
    renderer: ValveWidget,
    renderProps: (ctx) => ({
      config: ctx.config.value,
      latest: ctx.latest.value,
    }),
  }),
  status: defineWidget({
    type: "status",
    label: "状态",
    category: "工业设备",
    description: "展示设备在线状态与最后上报时间",
    icon: "gateway",
    defaultW: 3,
    defaultH: 2,
    defaultConfig: () => ({ device_id: "" }),
    renderer: StatusWidget,
    renderProps: (ctx) => ({
      config: ctx.config.value,
      lastSeen: ctx.lastSeen.value,
    }),
  }),
  "alarm-list": defineWidget({
    type: "alarm-list",
    label: "告警列表",
    category: "文本与告警",
    description: "列出最近的告警记录",
    icon: "alert",
    defaultW: 6,
    defaultH: 4,
    defaultConfig: () => ({ status: null, limit: 20 }),
    renderer: AlarmListWidget,
    renderProps: (ctx) => ({ alarms: ctx.alarms.value }),
  }),
  pipe: defineWidget({
    type: "pipe",
    label: "管道",
    category: "拓扑",
    description: "用管道线段表达设备连接关系",
    icon: "pipe",
    defaultW: 6,
    defaultH: 1,
    defaultConfig: () => ({
      orientation: "horizontal",
      thickness: 6,
      color: "#64748b",
      device_id: "",
      point_code: "",
      active_value: 1,
    }),
    renderer: PipeWidget,
    renderProps: (ctx) => ({
      config: ctx.config.value,
      latest: ctx.latest.value,
    }),
  }),
  connector: defineWidget({
    type: "connector",
    label: "连接线",
    category: "拓扑",
    description: "用直线、折线、三通或箭头表达连接关系",
    icon: "pipe",
    defaultW: 6,
    defaultH: 2,
    defaultConfig: () => ({
      variant: "straight",
      orientation: "horizontal",
      thickness: 6,
      color: "#64748b",
      label: "",
      device_id: "",
      point_code: "",
      unit: "",
    }),
    renderer: ConnectorWidget,
    renderProps: (ctx) => ({
      config: ctx.config.value,
      latest: ctx.latest.value,
    }),
  }),
  "command-button": defineWidget({
    type: "command-button",
    label: "命令按钮",
    category: "控制",
    description: "按住向设备下发命令服务",
    icon: "command",
    defaultW: 3,
    defaultH: 2,
    defaultConfig: () => ({
      device_id: "",
      service: "",
      label: "执行",
      params: {},
      hold_ms: 800,
    }),
    renderer: CommandButtonWidget,
    renderProps: (ctx) => ({
      config: ctx.config.value,
      mode: ctx.mode.value,
    }),
    notConfiguredText: "请在属性面板选择设备并填写命令服务",
  }),
  "alarm-banner": defineWidget({
    type: "alarm-banner",
    label: "告警横幅",
    category: "文本与告警",
    description: "在顶部横幅提示活动告警",
    icon: "alert",
    defaultW: 12,
    defaultH: 2,
    defaultConfig: () => ({ status: "active", limit: 5 }),
    renderer: AlarmBannerWidget,
    renderProps: (ctx) => ({
      config: ctx.config.value,
      alarms: ctx.alarms.value,
      mode: ctx.mode.value,
    }),
  }),
  "asset-attributes": defineWidget({
    type: "asset-attributes",
    label: "资产属性",
    category: "资产",
    description: "展示资产的属性与关联设备读数",
    icon: "asset",
    defaultW: 6,
    defaultH: 4,
    defaultConfig: () => ({ asset_id: "" }),
    renderer: AssetAttributesWidget,
    renderProps: (ctx) => ({ attributes: ctx.assetAttributes.value }),
    notConfiguredText: "请在属性面板选择一个资产",
  }),
};

/**
 * Palette order is explicit and stable so the palette, docs, and tests do not
 * shift when a registry key is renamed or inserted.
 */
const WIDGET_ORDER: WidgetType[] = [
  "timeseries",
  "gauge",
  "stat",
  "table",
  "text",
  "tank",
  "pump",
  "valve",
  "status",
  "alarm-list",
  "pipe",
  "connector",
  "command-button",
  "alarm-banner",
  "asset-attributes",
];

export const WIDGET_DEFINITIONS: WidgetDefinition[] = WIDGET_ORDER.map(
  (type) => WIDGET_REGISTRY[type],
);

const FALLBACK_WIDGET_TYPE: WidgetType = "timeseries";

/**
 * Resolve a type to its definition. Documents persist their type string, so a
 * stale document or a plugin that registered outside this build can arrive
 * here; fall back to a known widget instead of crashing the dashboard.
 */
export function getWidgetDefinition(type: WidgetType): WidgetDefinition {
  const definition = WIDGET_REGISTRY[type];
  if (!definition) {
    console.warn(
      `[dashboard] unknown widget type "${String(type)}"; using "${FALLBACK_WIDGET_TYPE}"`,
    );
    return WIDGET_REGISTRY[FALLBACK_WIDGET_TYPE];
  }
  return definition;
}
