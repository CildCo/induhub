# 看板 Widget SDK

InduHub 的看板组件采用**编译期注册**，不执行运行时下发的 HTML/JS。新增组件只需在仓库中注册一个 Vue 组件，不引入第二套看板运行时。

## 1. 注册契约

文件：`frontend/src/views/dashboards/widgets/registry.ts`

```ts
export interface WidgetDefinition {
  type: WidgetType;          // 文档中的 type，需加入 WidgetType 联合类型
  label: string;             // 组件库/属性面板显示名
  icon: IconName;            // 工业图标名
  defaultW: number;          // 默认栅格宽（12 列）
  defaultH: number;          // 默认栅格高
  defaultConfig(): Record<string, unknown>;
  renderer: Component;       // Vue 组件
  renderProps(ctx: WidgetRenderContext): Record<string, unknown>;
}
```

在 `WIDGET_REGISTRY` 中 `defineWidget({...})` 注册后，组件库、默认尺寸、默认配置和渲染器全部自动生效；不要再修改 `WidgetRenderer` 的 `v-if` 链。

## 2. 数据

`WidgetRenderContext` 提供响应式引用：`series`、`latest`、`rows`、`alarms`、`lastSeen`、`resolution`、`config`、`textContent`。渲染组件只接收普通 props，数据获取由 `useWidgetData` 统一完成（认证/公开分享两种模式）。

- 设备/点位字段使用 `device_id`、`point_code`、`point_codes`、`device_ids`。
- 变量占位符 `${key}` 会在取数前展开。
- 实时数据通过 SSE；公开分享按 15 秒刷新。
- 不要自行在组件里发请求，除非是新数据源类型并在文档中说明。

## 3. 示例

```ts
import MyWidget from "./MyWidget.vue";

export const myWidget = defineWidget({
  type: "my-widget",
  label: "我的组件",
  icon: "sensor",
  defaultW: 3,
  defaultH: 2,
  defaultConfig: () => ({ device_id: "", point_code: "" }),
  renderer: MyWidget,
  renderProps: (ctx) => ({
    config: ctx.config.value,
    latest: ctx.latest.value,
  }),
});
```

同时在 `types.ts` 的 `WidgetType` 中加入 `"my-widget"`，并在 `registry.ts` 的 `WIDGET_REGISTRY` 中登记。属性的编辑字段加到 `WidgetProperties.vue` 的对应分支。

## 4. 样式

- 只使用 `tokens.css` 的 CSS 变量；控制室/暗色主题会自动生效。
- 数字使用 `font-variant-numeric: tabular-nums`。
- 不使用 emoji；图标使用 `IndustrialIcon`。
- 组件必须处理空数据、未配置、加载失败三种状态。

## 5. 边界

- 不支持从数据库/网络加载第三方 JS 组件；这是有意的安全边界。
- 组件注册是代码变更，需经过构建与浏览器验收。
- 公开分享只读取看板引用的设备；组件不得绕过该授权模型。
