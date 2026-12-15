import * as echarts from "echarts/core";
import { GaugeChart, LineChart } from "echarts/charts";
import {
  GridComponent,
  LegendComponent,
  TooltipComponent,
} from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";

/**
 * Tree-shaken ECharts registration. Only the line and gauge charts plus the
 * grid/tooltip/legend components used by dashboard widgets are bundled; the
 * full `echarts` entry point is never imported.
 */
echarts.use([
  LineChart,
  GaugeChart,
  GridComponent,
  TooltipComponent,
  LegendComponent,
  CanvasRenderer,
]);

export { echarts };
export type { EChartsType, EChartsCoreOption } from "echarts/core";
