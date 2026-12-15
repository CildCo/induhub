<div align="center">
  <img src="docs/assets/logo.svg" width="96" alt="InduHub logo" />
  <h1>InduHub</h1>
  <p><strong>面向工业现场的开源物联网与数据采集平台</strong></p>
  <p>设备接入 · 物模型 · 实时遥测 · 规则告警 · 数据看板 · 边缘管理</p>
  <p>
    <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-blue.svg" alt="License"></a>
    <img src="https://img.shields.io/badge/python-3.11%2B-3776AB.svg" alt="Python 3.11+">
    <img src="https://img.shields.io/badge/vue-3.5-42b883.svg" alt="Vue 3">
    <img src="https://img.shields.io/badge/Kubernetes-Helm-326ce5.svg" alt="Kubernetes Helm">
    <img src="https://img.shields.io/badge/self--hosted-yes-success.svg" alt="Self-hosted">
  </p>
  <p>
    <a href="#快速开始">快速开始</a> ·
    <a href="#核心能力">核心能力</a> ·
    <a href="#界面预览">界面预览</a> ·
    <a href="docs/README.md">文档</a> ·
    <a href="CONTRIBUTING.md">参与贡献</a>
  </p>
</div>

> **English** — InduHub is a self-hosted, Apache-2.0 industrial IoT platform that brings device connectivity, thing models, lifecycle management, telemetry, rules, alarms and dashboards into one control plane. It is built with FastAPI, Vue 3, PostgreSQL/TimescaleDB, Mosquitto and a bounded Node-RED driver runtime.

InduHub 帮助现场运维工程师、OT 工程师与系统集成商在一个控制台内完成设备接入、产品与物模型维护、设备生命周期管理、指令下发、数据查看、规则告警和看板展示，减少在多个工具之间切换的成本。

## 核心能力

- **设备与物模型**：设备注册、凭证与证书、在线状态、标签、分组、站点、资产树与资产属性；物模型 2.0 支持属性/事件/服务、模板、从采集点生成属性和版本发布回滚。
- **设备生命周期与交互**：设备启用/停用/归档、desired/reported/delta 设备影子、命令状态机与回执、超时重试、幂等键、X.509 证书与 OTA 升级包签名、灰度批次和回滚。
- **数据采集与协议**：Modbus TCP、Siemens S7、OPC UA、HTTP Pull、MQTT Bridge、SNMP、EtherNet/IP、BACnet、IEC 104 及多品牌 Modbus 变体；统一 Python 采集控制台，支持标签/CSV/测试/部署/诊断与离线缓冲补传。
- **规则、告警与通知**：表单化规则积木与 DSL、试运行、合并窗口、多级升级、维护窗口、值班表；告警去重、确认、静默、解决、分派、SLA、处理记录、批量操作和交接视图；Webhook 与邮件通知。
- **数据与可视化**：TimescaleDB 连续聚合、历史查询、CSV/Excel 导出与 SSE 实时推送；网格/自由组态看板、模板、变量、只读分享与嵌入、公开链接和定时报表。
- **边缘与驱动扩展**：边缘节点注册、一次性令牌、心跳指标、驱动实例下发、任务与日志；Node-RED 无状态驱动宿主、每实例独立 Pod、流程编辑器、离线节点包与标准驱动契约。
- **平台治理**：多租户与数据范围、RBAC、API Key、审计哈希链、OIDC 单点登录、配额与保留策略、平台健康页、OpenAPI 与 Widget SDK。
- **易用的中文界面**：中文优先的控制台、低代码表单配置、统一的页面骨架与分页/页签规范、键盘快捷键、暗色与控制室主题，面向桌面值守场景。

## 界面预览

> 以下截图来自合成演示数据环境，不包含真实设备、账号或密钥。

| 总览 | 设备 |
| --- | --- |
| [![总览](docs/assets/overview.png)](docs/assets/overview.png) | [![设备](docs/assets/devices.png)](docs/assets/devices.png) |
| 总览：设备在线情况、告警与实时遥测。 | 设备：生命周期、连接状态与产品归属。 |

| 看板列表 | 看板预览 |
| --- | --- |
| [![看板](docs/assets/dashboards.png)](docs/assets/dashboards.png) | [![看板预览](docs/assets/dashboard-preview.png)](docs/assets/dashboard-preview.png) |
| 看板：模板、分享与编辑入口。 | 看板预览：趋势组件、聚合与最新值。 |

## 架构

一个控制面，一个权威数据库，一个消息接入层，一个受约束的驱动运行时。

```mermaid
flowchart LR
    BROWSER["浏览器<br/>Vue 3 · Element Plus · ECharts"]
    WEB["Web / Nginx<br/>静态资源 + /api 反向代理"]
    API["API 服务 / FastAPI<br/>REST · SSE · HTTP 接入 · 规则求值"]
    WORKER["后台 Worker<br/>超时 · 离线 · 告警升级 · 报表 · 清理 · 通知投递"]
    MQTTW["MQTT 接入 Worker<br/>设备与内部主题订阅 · Outbox 发布"]
    DB[("PostgreSQL / TimescaleDB<br/>业务数据 + 时序数据")]
    MQ[("Mosquitto<br/>MQTT Broker")]
    FIELD["现场设备 / 外部系统<br/>PLC · 仪表 · 网关 · HTTP / MQTT"]
    COLLECTOR["Python 采集器<br/>Modbus · S7 · OPC UA · HTTP Pull · MQTT Bridge"]
    DRV["Node-RED 驱动宿主<br/>自定义驱动 · 离线节点包"]
    NOTIFY["Webhook / SMTP 接收端"]

    BROWSER -->|HTTP / SSE| WEB
    WEB --> API
    API --> DB
    WORKER --> DB
    WORKER -->|通知投递| NOTIFY
    FIELD -->|HTTP 上报| API
    FIELD -->|MQTT 设备主题| MQ
    MQ -->|遥测 · 事件 · 回执 · 内部读数| MQTTW
    MQTTW -->|归一化写入 / 状态更新| DB
    MQTTW -->|命令 · 影子 · Outbox 发布| MQ
    MQ -->|命令 / 影子下行| FIELD
    COLLECTOR -->|协议读写| FIELD
    COLLECTOR -->|内部读数 / 健康 / 写入结果| MQ
    MQ -->|内部写入任务| COLLECTOR
    DRV -->|协议读写| FIELD
    DRV -->|内部读数 / 健康 / 写入结果| MQ
    MQ -->|内部写入任务| DRV
```

> 边缘代理（`edge/agent`）是可选组件：在边缘侧运行驱动宿主，并与 API 同步期望状态、任务与日志；云端仍是唯一权威控制面。

| 层次 | 技术栈 |
| --- | --- |
| 前端 | Vue 3、TypeScript、Vite、Element Plus、ECharts |
| 后端 | FastAPI、SQLAlchemy、Alembic、Pydantic |
| 数据 | PostgreSQL 16 + TimescaleDB |
| 消息 | Mosquitto 2 |
| 驱动运行时 | 固定版本的 Node-RED 无状态宿主 + Python 采集器 |
| 部署 | Docker Compose（本地评估）、Kubernetes / Helm |

更完整的组件、数据流、规则执行、驱动边界与安全说明见 [架构文档](docs/architecture.md)。

## 快速开始

### Docker Compose 本地评估

本地评估栈包含 TimescaleDB、Mosquitto、API、后台 Worker、MQTT 接入 Worker、Web 与一次性演示种子任务。

```bash
git clone <repository-url> induhub
cd induhub/deploy/compose
cp .env.example .env
docker compose up -d --build
```

启动后打开 <http://localhost:8080>，使用 `.env` 中配置的演示管理员登录（示例文件默认用户名 `admin`）。演示账号与数据仅用于本地评估，部署到任何真实环境前请修改全部默认密钥与密码。Compose 编排入口与限制见 [deploy/compose/README.md](deploy/compose/README.md)。

### 本地开发

```bash
# 后端
cd backend
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows: .venv\Scripts\activate
python -m pip install -e ".[dev]"
python ../scripts/dev_seed.py
python -m uvicorn induhub.main:app --reload --port 8000
```

```bash
# 前端
cd frontend
npm install
npm run dev
```

前端开发服务器默认监听 <http://127.0.0.1:5173>，并将 `/api` 代理到 `http://127.0.0.1:8000`。后端默认使用本地 SQLite；完整时序聚合与 MQTT 接入需要 PostgreSQL/TimescaleDB 与 Mosquitto。详细配置与环境变量见 [CONTRIBUTING.md](CONTRIBUTING.md)。

### Kubernetes / Helm

```bash
helm lint charts/induhub
helm upgrade --install induhub charts/induhub \
  -n induhub --create-namespace --atomic \
  --set image.api=ghcr.io/<owner>/induhub-api:0.1.0 \
  --set image.worker=ghcr.io/<owner>/induhub-api:0.1.0 \
  --set image.web=ghcr.io/<owner>/induhub-web:0.1.0
```

默认拓扑包含单副本 PostgreSQL 与单 MQTT Broker，并提供 API/Web/Worker 多副本、PDB、反亲和与备份 CronJob 配置。部署、升级与恢复边界见 [安装指南](docs/guides/install.md)、[升级指南](docs/guides/upgrade.md) 和 [高可用与恢复边界](docs/guides/ha.md)。

## 项目结构

```text
backend/       FastAPI 应用、数据模型、迁移与测试
frontend/      Vue 3 控制台、构建配置与 Playwright 用例
drivers/       Node-RED 驱动包（S7、HTTP Pull、MQTT Bridge、Modbus TCP、OPC UA）
edge/          参考边缘代理
charts/        Kubernetes Helm Chart
deploy/        部署资源（Compose、Nginx、驱动宿主等）
scripts/       本地开发、模拟服务与运维脚本
docs/          架构、部署与使用文档，入口见 docs/README.md
```

## 测试

```bash
# 后端单元测试（不依赖外部服务）
cd backend
python -m pytest

# 驱动包测试
python -m pytest -c backend/pyproject.toml drivers/*/tests

# 前端类型检查、构建与端到端测试
cd frontend
npm ci
npm run build
npx playwright test
```

标记为 `integration` 的测试需要可用的 PostgreSQL 或 Mosquitto；浏览器用例默认使用模拟接口，live 用例通过环境变量指向部署环境。

## 文档

- [文档索引](docs/README.md)
- [架构说明](docs/architecture.md)
- [安装指南](docs/guides/install.md) · [升级指南](docs/guides/upgrade.md) · [高可用与恢复边界](docs/guides/ha.md)
- [控制台布局约定](docs/guides/console-layout.md) · [弹窗与抽屉约定](docs/guides/dialog-and-drawer.md) · [布局验收标准](docs/guides/ui-layout-quality.md) · [Widget SDK](docs/guides/widget-sdk.md)
- [本地评估栈](deploy/compose/README.md) · [驱动宿主](deploy/driver-host/README.md)
- [OpenAPI 文档](docs/openapi.json)

## 安全与边界

InduHub 当前面向现场运维的**单控制面部署**，不是开箱即用的高可用云服务：

- 默认拓扑只有一个 Mosquitto 实例与一个 PostgreSQL/TimescaleDB 实例；数据库和 MQTT Broker 的故障切换需要外部高可用方案。
- 看板支持只读公开分享与嵌入，持有链接即可访问对应内容，请仅在可信范围内生成和传播链接。
- 项目不包含计费、支付或订单能力；配额与用量模块不接入支付供应商。
- 示例账号、密码和密钥仅用于本地演示，禁止用于生产环境；Compose 编排仅用于评估。
- 安全问题请按 [SECURITY.md](SECURITY.md) 私下报告，不要在公开 Issue 中披露利用细节。

## 参与贡献

欢迎提交 Issue 与 Pull Request。开始之前请阅读 [CONTRIBUTING.md](CONTRIBUTING.md) 与 [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)。

## License

本项目基于 [Apache License 2.0](LICENSE) 开源。
