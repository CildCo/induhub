# InduHub 文档

本目录是 InduHub 的用户与运维文档入口。首次访问请先阅读根目录 [README](../README.md)。

## 快速导航

| 目标 | 入口 |
| --- | --- |
| 了解平台能力与快速启动 | [根 README](../README.md) |
| 本地一键评估（Docker Compose） | [Compose 快速开始](../deploy/compose/README.md) |
| 理解组件、数据流、租户与安全边界 | [架构说明](architecture.md) |
| 安装、升级与恢复 | [安装指南](guides/install.md) · [升级指南](guides/upgrade.md) · [高可用与恢复边界](guides/ha.md) |
| 参与开发与测试 | [CONTRIBUTING](../CONTRIBUTING.md) |
| 报告安全问题 | [SECURITY](../SECURITY.md) |

## 架构

- [架构说明](architecture.md)：控制面组件、接入与规则数据流、租户与数据范围、驱动运行时边界、Timescale 聚合与保留、SSE、看板分享、高可用与单 Broker 限制。

## 部署与运维指南

- [安装与首次启动](guides/install.md)：Kubernetes/Helm、离线安装与首次登录检查。
- [升级与回滚](guides/upgrade.md)：镜像升级、数据库迁移、回滚注意事项。
- [高可用与恢复边界](guides/ha.md)：当前 Chart 的高可用能力、单节点边界与多节点建议。
- [本地评估栈（Docker Compose）](../deploy/compose/README.md)：服务、端口、演示凭证、卷、限制与排障。**仅用于本地评估，不是生产部署方案。**

## 控制台与开发指南

- [控制台布局约定](guides/console-layout.md)
- [弹窗与抽屉约定](guides/dialog-and-drawer.md)
- [页面布局与间距验收标准](guides/ui-layout-quality.md)
- [Widget SDK](guides/widget-sdk.md)
- [OpenAPI 文档](openapi.json)

## 驱动与边缘

| 驱动包 | 协议 | 说明 |
| --- | --- | --- |
| [HTTP Pull](../drivers/http-pull/README.md) | HTTP | 定时拉取 JSON，按映射产生内部读数（参考驱动）。 |
| [MQTT 桥接](../drivers/mqtt-bridge/README.md) | MQTT | 订阅外部 Broker 主题，映射后转发内部读数。 |
| [Modbus TCP](../drivers/modbus-tcp/README.md) | Modbus TCP | 寄存器采集、字节序与点位映射。 |
| [OPC UA](../drivers/opcua/README.md) | OPC UA | 匿名订阅/浏览与 NodeId 映射。 |

驱动宿主构建、运行参数、健康语义与安全限制见 [驱动宿主说明](../deploy/driver-host/README.md) 与 [架构第 5 节](architecture.md#5-驱动运行时边界)。边缘代理说明见 [edge/agent/README.md](../edge/agent/README.md)。

## 安全说明

- [SECURITY.md](../SECURITY.md)：支持版本、私下报告渠道与范围。
- [架构第 10 节](architecture.md#10-安全边界摘要)：身份、设备凭证、消息层、秘密、公开分享与 Webhook 边界。
- [Compose 安全警告](../deploy/compose/README.md)：匿名 MQTT、无 TLS、演示凭证，仅限本地。

## 文档约定

- 文档以中文为主；根 README 提供英文摘要。
- 命令在仓库根目录执行，`<>` 表示需要替换的占位符；示例主机一律使用占位地址。
- 不写入真实主机、IP、账号、客户名或任何密钥；演示凭证只用于本地演示。
