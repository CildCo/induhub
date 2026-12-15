# InduHub 架构

本文描述 InduHub 当前发布基线的运行架构：一个控制面、一个权威数据库、一个消息接入层，以及受约束的驱动运行时。文中区分**已实现**与**规划中**的能力；未实现的部分不会写成可用。

相关文档：

- [文档索引](README.md)
- [安装与首次启动](guides/install.md)
- [升级与回滚](guides/upgrade.md)
- [高可用与恢复边界](guides/ha.md)
- [本地评估栈](../deploy/compose/README.md)
- [驱动宿主说明](../deploy/driver-host/README.md)

## 1. 设计原则

1. **单一控制面**：设备、产品、物模型、驱动、命令、规则、告警、看板和权限只有一份权威数据和一套 API。
2. **单一权威数据库**：PostgreSQL/TimescaleDB 保存业务状态与时序数据；驱动宿主和消息层都不保存平台台账。
3. **驱动是受约束的运行时**：Node-RED 只负责协议采集与字段映射，不持有数据库凭据，也不构成第二套设备模型。
4. **中文优先、桌面值守**：控制台面向长时间值守的桌面浏览器，公开文档提供英文摘要。
5. **如实描述边界**：MQTT 单 Broker、默认单副本、无支付模块等限制在文档中明确写出。

## 2. 组件与职责

```mermaid
flowchart LR
    BROWSER["浏览器<br/>Vue 3 + Element Plus + ECharts"]
    DEVICE["现场设备 / 网关"]
    EXT["外部系统<br/>PLC / OPC UA / 第三方 MQTT / HTTP"]
    WEB["Web 静态资源 / Nginx<br/>静态文件 + /api 反向代理"]
    API["API 服务 / FastAPI<br/>REST / SSE / HTTP 接入 / 规则求值"]
    WORKER["后台 Worker<br/>超时 / 离线 / 告警升级 / 报表 / 清理 / 通知投递"]
    MQTTW["MQTT 接入 Worker<br/>设备与内部主题订阅 / Outbox 发布"]
    MQ[("Mosquitto<br/>单一 MQTT Broker")]
    DB[("PostgreSQL / TimescaleDB<br/>业务表 + 时序 hypertable")]
    COLLECTOR["Python 采集器<br/>Modbus / S7 / OPC UA / HTTP Pull / MQTT Bridge"]
    DRV["Node-RED 驱动宿主<br/>无状态驱动运行时"]
    NOTIFY["Webhook / SMTP 接收端"]

    BROWSER -->|HTTP / SSE| WEB
    WEB --> API
    API --> DB
    WORKER --> DB
    WORKER -->|通知投递| NOTIFY
    DEVICE -->|HTTP 上报| API
    DEVICE -->|MQTT| MQ
    EXT -->|协议数据| COLLECTOR
    EXT -->|协议数据| DRV
    COLLECTOR -->|内部读数 / 健康 / 写入结果| MQ
    MQ -->|内部写入任务| COLLECTOR
    DRV -->|iot.internal.readings / driver-health / write-result| MQ
    MQ -->|内部写入任务| DRV
    MQ -->|设备主题 / 内部主题| MQTTW
    MQTTW -->|归一化写入 / 状态更新| DB
    MQTTW -->|命令 / 影子 / Outbox 发布| MQ
    MQ -->|命令 / 影子下行| DEVICE
```

| 组件 | 职责 | 状态与边界 |
| --- | --- | --- |
| `web` | 提供 Vue 3 单页应用静态资源，把 `/api/` 反向代理到 API | 无业务状态；只依赖 API |
| `api` | REST、SSE、HTTP 设备接入、认证授权、业务 CRUD、同步规则求值 | 无状态，可重启；不缓存权威状态 |
| `worker` | 命令超时与重试、审批过期、设备离线判定、告警升级与静默过期、报表调度、保留策略清理、幂等批次清理、驱动宿主对账、通知投递重试与心跳 | 默认 2 副本；投递与对账使用数据库租约，多副本安全 |
| `mqtt-worker` | 订阅设备主题与 `iot.internal.*`，归一化后写入数据库；同时发布 `mqtt_outbox` 中的下行命令与影子消息 | 默认单副本；模板拒绝扩容，避免重复消费；API 与后台 Worker 不直接连接 Broker |
| `Mosquitto` | 设备与驱动的消息接入和下行 | **单 Broker**，不是集群；故障会中断 MQTT 接入 |
| `PostgreSQL/TimescaleDB` | 业务数据、审计、告警、看板文档与时序读数 | 单一权威存储；默认单实例 |
| 驱动宿主 | 从外部协议采集数据并按固定契约上报 | 无数据库凭据、无平台台账、无管理 HTTP |
| 边缘 Agent | 拉取期望状态、用 Podman/Docker 运行驱动宿主、回传心跳/任务/日志 | 可选；边缘不保存业务台账，云端仍是权威 |

## 3. 数据流

### 3.1 接入到告警

```mermaid
sequenceDiagram
    autonumber
    participant D as 设备 / 驱动宿主
    participant EXT as Webhook / SMTP 目标
    participant API as HTTP 接入 / MQTT 接入 Worker
    participant N as 归一化
    participant T as 遥测写入
    participant DB as PostgreSQL/TimescaleDB
    participant R as 规则引擎
    participant A as 告警与通知
    participant W as 后台 Worker

    D->>API: POST /api/v1/ingest/http/{device_code}<br/>或 MQTT iot/v1/{tenant}/{device}/telemetry
    API->>API: 校验设备凭证 / Topic 身份 / 租户与设备状态
    API->>N: 解析 JSON
    N-->>API: NormalizedReading[]
    API->>T: write_readings()
    T->>DB: 写入 reading（按 device+point+time 去重）
    T->>DB: 更新 reading_latest 与设备在线状态
    T->>R: on_telemetry()（SAVEPOINT 隔离）
    R->>DB: 命中的规则写 rule_execution
    R->>A: 触发告警 / 排队通知
    A->>DB: alarm、alarm_event、notification_delivery
    W->>DB: 领取待投递记录
    W->>EXT: Webhook / SMTP 投递与退避重试
```

要点：

- **HTTP 接入**：`POST /api/v1/ingest/http/{device_code}`（或带租户的 `/{tenant_code}/{device_code}`），使用 `X-Device-Secret` 认证设备。
- **MQTT 接入**：设备主题为 `iot/v1/{device}/{type}` 或 `iot/v1/{tenant}/{device}/{type}`，支持遥测、事件、影子 `reported` 与命令回执。设备必须存在、已启用且持有有效凭证。
- **归一化**：统一解析 ISO 时间戳、质量码（GOOD/BAD/UNCERTAIN/STALE）和值类型；非法载荷返回 4xx，不写入部分数据。
- **写入语义**：原始读数按 `(device_id, point_id, time)` 去重；`reading_latest` 只接受不早于当前设备时间的时间戳；设备最后一次上报时间和在线状态在同一事务内更新。
- **规则隔离**：每条规则在独立 SAVEPOINT 中求值。规则失败只记录 `rule_execution`，不会回滚或阻塞遥测写入。
- **告警去重**：同一 `(租户, 规则, 设备, labels)` 指纹的未解决告警共用一个活动告警，重复触发只增加计数与最近触发时间。
- **通知**：新建告警时按 `notify` 动作排队；Worker 按 30/60/120/240 秒退避，最多尝试 5 次，至少一次语义。
- **下行路径**：API 将命令/影子等下行消息写入 `mqtt_outbox` 表；MQTT 接入 Worker 同时负责把未发布的 outbox 消息发布到 Broker，API 与后台 Worker 本身不直接连接 Broker。

### 3.2 驱动数据流

```mermaid
flowchart LR
    EXT["外部协议<br/>HTTP / MQTT / Modbus / OPC UA"] --> FLOW["驱动包 flow<br/>采集 + 字段映射"]
    FLOW -->|iot.internal.readings<br/>QoS 1| MQ[("Mosquitto")]
    FLOW -->|iot.internal.driver-health<br/>QoS 1| MQ
    MQ --> MW["MQTT 接入 Worker"]
    MW --> VALID{"校验租户 / 驱动实例<br/>实例 running / 设备 active / 测点存在"}
    VALID -->|通过| WRITE["write_readings()"]
    VALID -->|拒绝| LOG["记录拒绝原因，不写库"]
    WRITE --> DB[("TimescaleDB")]
```

驱动宿主只发布内部主题，不直接访问数据库。平台在写入前校验驱动实例归属、实例运行状态、设备生命周期与测点存在性；实例被平台停止后，其读数与健康心跳都会被拒绝。

## 4. 租户与数据范围模型

InduHub 使用**租户隔离 + 角色权限 + 数据授权范围**三层模型。

```mermaid
flowchart TD
    PLATFORM["平台管理员<br/>user.tenant_id = NULL"] -->|管理租户| TENANT["租户 Tenant"]
    TENANT --> USER["用户 User"]
    USER --> ROLE["角色 Role<br/>权限集合"]
    USER --> SCOPE["角色授权范围<br/>UserRole.scope_type / scope_id"]

    SCOPE --> S1["tenant / org<br/>整个租户"]
    SCOPE --> S2["site<br/>站点"]
    SCOPE --> S3["asset<br/>资产子树（递归）"]
    SCOPE --> S4["device<br/>单设备"]
    SCOPE --> S5["device_group<br/>设备分组"]

    ROLE --> PERM["权限码<br/>如 device.device.read"]
    S1 --> VISIBLE["可访问设备集合"]
    S2 --> VISIBLE
    S3 --> VISIBLE
    S4 --> VISIBLE
    S5 --> VISIBLE
```

- **租户边界**：所有业务表带 `tenant_id`；查询和写入都以调用者租户为条件。跨租户对象在 API 层表现为不存在或 403，不泄露对象是否存在。
- **权限**：角色持有权限码，支持 `*`、`module.*` 和精确权限。权限决定“能否执行某类操作”。
- **数据范围**：`UserRole.scope_type` 为 `tenant`/`org` 时覆盖整个租户；否则按站点、资产子树、设备或设备分组收窄可见设备。权限与范围同时生效，设备列表、遥测、告警、看板和 SSE 都走同一套范围解析。
- **平台管理员**：`tenant_id` 为空，只能访问平台级租户管理接口，不自动进入某个租户的业务数据。
- **看板的额外约束**：看板的读、写、分享要求**租户级**权限；只有分组/站点范围的账号会被拒绝（403），避免通过看板绕过数据范围。
- **公开分享**：匿名令牌只能读取该看板文档实际引用的设备，授权集合从组件里的整数设备 ID、`device_ids[]` 和 `type == "device"` 变量的整数默认值推导，其他设备与跨租户设备一律拒绝。

## 5. 驱动运行时边界

驱动运行时基于固定版本的 Node-RED，是**无状态采集器**，不是第二套平台。

```mermaid
flowchart TB
    NR["Node-RED 运行时<br/>flows.json + 驱动包映射"]
    CRED["/data/flows_cred.json<br/>模式 600，仅内部 MQTT 凭据"]
    MQ[("Mosquitto")]
    PLATFORM["InduHub 平台<br/>驱动包 / 驱动实例 / 健康"]
    DB[("PostgreSQL")]
    NR --> CRED
    NR -->|内部 MQTT| MQ
    PLATFORM -.->|配置与状态| NR
    NR -.->|无数据库凭据| DB
```

边界规则：

- 宿主**不持有数据库凭据**，不能直接写遥测表；所有数据经 `iot.internal.readings` 进入平台校验路径。
- 宿主**无编辑器和管理 HTTP**，不能作为通用流程编排平台使用。
- 驱动包（HTTP Pull、MQTT 桥接、Modbus TCP、OPC UA）只负责采集和字段映射；协议依赖在镜像构建期安装并锁定版本。
- 平台中的“启动/停止实例”只改变平台状态与健康期望，不直接编排宿主容器；宿主的部署、重启和资源限额由 Helm/Compose 管理。
- 宿主以非 root 运行，`/data` 为临时卷，无 Service/Ingress；凭据只写入权限为 600 的凭据文件，不进入镜像、flow 或日志。
- 驱动健康为 `connected`/`error`；超过两个轮询周期无成功数据时上报 `error`，恢复后回到 `connected`。

## 6. 时序数据、聚合与保留

```mermaid
flowchart LR
    RAW["reading<br/>原始读数<br/>保留 30 天"] --> AGG1["reading_1m<br/>1 分钟桶<br/>保留 400 天"]
    RAW --> AGG2["reading_1h<br/>1 小时桶"]
    RAW --> AGG3["reading_1d<br/>1 天桶"]
    LATEST["reading_latest<br/>每设备每测点最新值"] 
    QUERY["查询层<br/>resolution=auto|raw|1m|1h|1d"] --> RAW
    QUERY --> AGG1
    QUERY --> AGG2
    QUERY --> AGG3
    QUERY --> LATEST
```

- `reading` 是 TimescaleDB hypertable；`reading_latest` 是普通表，保存每设备每测点的最新值与时间。
- 连续聚合 `reading_1m`、`reading_1h`、`reading_1d` 使用 `timescaledb.continuous` 与 `materialized_only=false`，按各自策略刷新。
- 迁移默认设置：原始读数保留 **30 天**，`reading_1m` 保留 **400 天**。`reading_1h`/`reading_1d` 的保留策略以部署配置为准，迁移未强制设置。
- `resolution=auto` 的目标点数上限为 1000，桶大小为 `max(1, ceil(时间跨度秒数 / 1000))`，并据此选择 `raw`、`1m`、`1h` 或 `1d`。
- 聚合列支持 `avg`、`min`、`max`、`count`；文本测点请求聚合返回 422，SQLite 等不支持连续聚合的数据库显式请求聚合返回 503。
- CSV 导出只支持 `resolution=raw`，每批 1000 行流式输出，硬上限 200000 行；达到上限直接结束，不追加提示行。
- SQLite 仅用于开发/轻量评估：`auto` 退化为 `raw`，没有连续聚合与保留策略。

## 7. 实时通道（SSE）

- 已登录控制台通过 `GET /api/v1/telemetry/stream` 建立 SSE 长连接，复用 JWT 与设备数据范围。
- 服务端按 1 秒轮询新读数，每页最多 500 行；游标为 `(received_ts, device_id, point_id, time)`，避免同一时间戳的多行丢失或重复。
- 每 15 秒发送一次 `ping` 保活；每次轮询使用独立短生命周期数据库会话，长连接不会长期占用连接。
- 请求可带 `device_ids`（最多 50 个）；未带时按调用者的设备范围流式返回。越权设备在建立流之前返回 403。
- 前端断线后按 1 秒到 30 秒指数退避重连，组件卸载时中止请求；每条曲线最多保留 2000 个实时点。
- 公开分享页不复用 SSE，而是每 15 秒轮询一次，避免匿名长连接与权限边界复杂化。

## 8. 看板与分享模型

```mermaid
flowchart LR
    DOC["Dashboard 文档<br/>layout(12 列) + widgets + variables"] --> LIST["看板列表 / 编辑器"]
    DOC --> PREVIEW["登录态预览<br/>latest + series + SSE"]
    DOC --> SHARE{"公开分享？"}
    SHARE -->|生成令牌| TOKEN["不透明 public_token"]
    TOKEN --> PUBLIC["匿名只读页面<br/>/share/dashboards/{token}"]
    PUBLIC --> ALLOWED["仅允许看板引用的设备"]
    SHARE -->|撤销 / 重新生成| REVOKE["旧令牌立即失效"]
```

- 看板是租户内的 JSON 文档，单表保存布局、组件和变量；更新使用版本号乐观锁，冲突返回 409。
- 布局固定 12 列栅格，组件必须在网格内；组件、变量、文本和文档大小都有明确上限。
- 组件共 10 类：趋势、仪表、数值卡、数据表、文本、储罐、泵、阀门、状态、告警列表。组件配置通过变量 `${key}` 复用设备/点位。
- 登录态预览支持最新值、历史序列和实时 SSE 追加；公开分享页为只读页面，不渲染控制台导航，`?embed=1` 可进一步隐藏页头用于 iframe。
- 分享令牌由 `secrets.token_urlsafe(32)` 生成，只在生成接口返回；列表/详情不返回令牌。撤销会清空令牌，旧链接立即 404。
- 看板可导出/导入 JSON，导入会重新校验并重置版本与分享状态；复制追加唯一编码后缀。
- 当前边界：无拓扑/流程图组件与第三方组态运行时；无版本历史、定时刷新与目录分组；分享页为 15 秒轮询；权限为租户级，不支持分组/站点级看板授权。

## 9. 高可用与单 Broker 限制

### 9.1 当前发布基线

```mermaid
flowchart TB
    LB["Ingress / Service"] --> API["API<br/>2 副本 + PDB"]
    LB --> WEB["Web<br/>2 副本 + PDB"]
    API --> DB[("PostgreSQL/TimescaleDB<br/>单实例 + PVC")]
    WORKER["Worker<br/>2 副本 + 数据库租约"] --> DB
    MW["MQTT 接入 Worker<br/>单副本"] --> DB
    DEV["设备"] --> MQ[("Mosquitto<br/>单 Broker 单副本")]
    DRV["驱动宿主<br/>单副本"] --> MQ
    MQ --> MW
    API --> MQ
```

- **无状态服务默认 2 副本**：API、Web、Worker 使用滚动更新、PDB `minAvailable: 1` 与 preferred 反亲和；迁移由 `python -m induhub.migrate` 的 PostgreSQL 咨询锁串行化。MQTT 接入 Worker 固定单副本。
- **数据库与 Broker 仍是单实例**：PostgreSQL 单 StatefulSet/RWO，Mosquitto 单 Broker；它们故障时对应能力中断，需要恢复或从备份重建。
- **单 Broker 是硬单点**：默认拓扑只有一个 Mosquitto。Broker 故障会同时中断设备 MQTT 接入、驱动读数上报和下行命令；API 的 HTTP 接入不依赖 Broker，但仍依赖数据库。
- **单数据库是硬单点**：没有跨节点副本、自动故障转移或 WAL 归档；备份与恢复需按运行手册执行。
- **驱动宿主单副本**：驱动宿主由 Helm/Compose 管理，平台不负责跨节点调度或故障转移。
- **不做多集群容灾**：当前不提供跨机房双活或多集群编排。

### 9.2 仍未具备的能力

- 多集群/跨机房容灾、自动故障转移。
- MQTT Broker 集群；当前只有单 Broker。
- PostgreSQL 跨节点副本与 WAL 归档/时间点恢复；只有每日逻辑备份。
- 备份默认留在集群 PVC，需运维复制到集群外。

### 9.3 故障影响速查

| 故障 | 影响 | 恢复方式 |
| --- | --- | --- |
| Mosquitto 不可用 | MQTT 设备接入、驱动读数、下行命令中断；HTTP 接入不受直接影响 | 恢复 Broker；设备与驱动重连后继续上报 |
| PostgreSQL 不可用 | 全部读写、SSE 查询、规则与告警中断 | 恢复数据库；应用重连 |
| API 不可用 | 控制台与 HTTP 接入中断 | 重启 API；SSE 客户端自动重连 |
| Worker 不可用 | 命令超时、离线判定、通知投递延迟 | 重启 Worker；待投递记录保留在数据库 |
| 驱动宿主不可用 | 对应协议的采集中断；平台其他功能正常 | 重启宿主；实例健康转为 `error` |

## 10. 安全边界摘要

- **身份**：控制台使用 JWT；平台管理员与租户用户分离；连续失败登录会锁定账号并写审计。
- **设备**：HTTP 使用 `X-Device-Secret`；MQTT 使用设备凭证或可选 X.509/mTLS；设备必须启用且持有有效凭证。
- **消息层**：Helm 部署使用 Mosquitto 认证插件与内部主题 ACL；Compose 为演示栈，使用匿名 MQTT、无 TLS，禁止暴露到不可信网络。
- **秘密**：JWT、数据库、MQTT、SMTP 与通知渠道密钥通过 Kubernetes Secret 或环境变量注入；通知渠道配置使用 Fernet 加密。
- **公开分享**：令牌即访问权，持有链接即可只读访问看板及其授权设备；分享前应确认页面不含敏感信息。
- **Webhook**：发送前校验 DNS 并拒绝私网/环回/元数据地址，但不跟随重定向；DNS 重绑定窗口仍存在，生产需配合出口网络策略，不能宣称完整 SSRF 防护。
- **部署边界**：Compose 仅用于本地评估与演示；生产请使用 Helm Chart，并按运行手册配置密钥、认证、持久化与网络策略。

安全问题请通过 [SECURITY.md](../SECURITY.md) 中的私下渠道报告。
