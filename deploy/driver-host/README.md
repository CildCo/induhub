# 无界面协议驱动宿主

本目录包含 InduHub 的静态协议驱动宿主：一个**无界面、非 root、无数据库**的 Node-RED 4.0.x 镜像。镜像在构建时通过 `DRIVER_PACKAGE` 选择一个驱动包（默认 `http-pull`），复制该包的 `flow.json`；需要第三方节点的协议包可通过 `EXTRA_NPM_PACKAGES` 在**构建期**安装到 `/opt/driver-extra`，运行期不做任何 `npm install`。宿主启动时从容器环境（或 Kubernetes Secret）读取配置和内部 MQTT 凭据，把流程与凭据写入可写的 `/data` 卷，然后以禁用编辑器和 HTTP 端点的方式启动 Node-RED。宿主按轮询/心跳间隔向 `iot.internal.driver-health` 发布**最近一次处理结果**（`connected` 或 `error`）；读数发布到 `iot.internal.readings`。

镜像内只包含流程、设置和启动脚本，**不包含任何真实凭据、内部主机名或客户数据**。

支持的驱动包：

| 包 | 协议 | 运行时节点 |
|---|---|---|
| `drivers/http-pull`（默认） | HTTP | Node-RED 核心节点 |
| `drivers/mqtt-bridge` | MQTT | Node-RED 核心节点 |
| `drivers/modbus-tcp` | Modbus TCP | `node-red-contrib-modbus`（构建期安装） |
| `drivers/opcua` | OPC UA | `node-red-contrib-opcua`（构建期安装；匿名/None） |

后续 Modbus TCP / OPC UA 包需要第三方节点时，用 `EXTRA_NPM_PACKAGES` 传入锁定版本，并由 `settings.js` 的 `nodesDir` 加载。

## 文件

| 文件 | 作用 |
|---|---|
| `Dockerfile` | 基于固定版本 `nodered/node-red:4.0.9` 构建，非 root 运行 |
| `settings.js` | 无界面设置：关闭编辑器、管理端点、节点端点、外部函数模块与数据库存储；从 `/opt/driver-extra` 加载构建期节点包 |
| `entrypoint.sh` | POSIX sh 启动脚本：校验环境变量、生成 `/data/flows.json` 与 `/data/flows_cred.json`、启动 Node-RED |
| `README.md` | 构建、运行、环境变量与 C2 边界说明 |

## 构建

构建上下文必须是仓库根目录，因为镜像需要复制 `drivers/<package>/flow.json`：

```bash
# 默认 HTTP Pull 包（不指定镜像标签）
docker build -f deploy/driver-host/Dockerfile .

# 或指定本地标签，便于下面的 docker run 示例引用
docker build -f deploy/driver-host/Dockerfile -t induhub/driver-host:local .

# 选择 MQTT Bridge 包
docker build -f deploy/driver-host/Dockerfile \
  --build-arg DRIVER_PACKAGE=mqtt-bridge \
  -t induhub/driver-host:mqtt-bridge .

# 需要第三方节点的协议包：在构建期锁定并安装到 /opt/driver-extra
# Modbus TCP 的 contrib 包要求 Node >= 22，因此显式选择 4.0.9 的 Node 22 变体
docker build -f deploy/driver-host/Dockerfile \
  --build-arg DRIVER_PACKAGE=modbus-tcp \
  --build-arg NODE_RED_IMAGE=nodered/node-red:4.0.9-22 \
  --build-arg EXTRA_NPM_PACKAGES="node-red-contrib-modbus@5.20.0" \
  -t induhub/driver-host:modbus-tcp .

# OPC UA：匿名/None 安全模式，contrib 包在 Node 22 变体上构建
docker build -f deploy/driver-host/Dockerfile \
  --build-arg DRIVER_PACKAGE=opcua \
  --build-arg NODE_RED_IMAGE=nodered/node-red:4.0.9-22 \
  --build-arg EXTRA_NPM_PACKAGES="node-red-contrib-opcua@0.2.355" \
  -t induhub/driver-host:opcua .
```

基础镜像固定为 `nodered/node-red:4.0.9`，不使用 `latest`。基础镜像可通过 `NODE_RED_IMAGE` 构建参数选择同一 Node-RED 版本的不同 Node 运行时变体：默认 `nodered/node-red:4.0.9`（Node 20）保持 HTTP Pull / MQTT Bridge 行为不变；Modbus TCP 的 `node-red-contrib-modbus@5.20.0` 从公共 npm 安装；构建时仍使用 `NODE_RED_IMAGE=nodered/node-red:4.0.9-22`，以兼容 S7/OPC UA 节点。`EXTRA_NPM_PACKAGES` 只在构建期安装，并使用 `--engine-strict`，因此 Node 版本不匹配会直接使构建失败，而不是只打印警告；运行期不执行 `npm install`。`settings.js` 的 `nodesDir: "/opt/driver-extra/node_modules"` 负责加载这些节点包。

Modbus TCP 包的 `modbus-client`/`modbus-read` 数值字段不会被 contrib 节点当作 `${ENV}` 占位符求值，因此 entrypoint 在校验后把这些值写入 `/data/flows.json`，并重新解析一次以确认 JSON 有效。HTTP Pull 与 MQTT Bridge 的行为保持不变。

OPC UA 包的 `OpcUa-Endpoint` 配置节点也不求值 `${ENV}`，因此 entrypoint 校验 `INDUHUB_OPCUA_ENDPOINT` 后写入流程；同一步解析并校验 `INDUHUB_OPCUA_NODE_IDS`（必须是非空 JSON 数组，`point` 唯一，`nodeId`/`datatype` 为非空字符串），任一非法即 fail fast。详见 [drivers/opcua/README.md](../../drivers/opcua/README.md)。

## 运行

先在宿主机启动本地 mock 端点（见下文“本地 mock 端点”），再让容器通过显式添加的主机别名访问它：

```bash
docker run --rm \
  --add-host=mock-host:host-gateway \
  -e INDUHUB_TENANT_ID=1 \
  -e INDUHUB_DRIVER_INSTANCE_ID=1 \
  -e INDUHUB_HTTP_PULL_URL=http://mock-host:18080/measurements \
  -e INDUHUB_INTERNAL_MQTT_BROKER=mqtt.internal.example \
  -e INDUHUB_INTERNAL_MQTT_PORT=1883 \
  -e INDUHUB_INTERNAL_MQTT_USERNAME=mqtt-user \
  -e INDUHUB_INTERNAL_MQTT_PASSWORD='<mqtt-password>' \
  induhub/driver-host:local
```

上述 broker 地址 `mqtt.internal.example:1883`、用户名 `mqtt-user` 和密码 `<mqtt-password>` 均为占位符，不是真实环境值。实际运行时请在 Secret 中提供 `INDUHUB_INTERNAL_MQTT_USERNAME` 和 `INDUHUB_INTERNAL_MQTT_PASSWORD`，不要把真实值写进命令历史、镜像或仓库。宿主不对外暴露 HTTP 端口，也没有 Service/Ingress。

`--add-host=mock-host:host-gateway` 示例假定使用 Docker Desktop（mock 绑定在 `127.0.0.1` 时也可从容器访问）。在 Linux Docker Engine 上，默认绑定 `127.0.0.1` 的 mock 对容器不可达，请改用 `python scripts/mock_http_pull.py --host 0.0.0.0` 启动 mock；`mock-host` 别名通过 `host-gateway` 仍可解析。

## 环境变量

### 必填（按驱动包）

所有驱动包都必填：`INDUHUB_TENANT_ID`、`INDUHUB_DRIVER_INSTANCE_ID`、`INDUHUB_INTERNAL_MQTT_BROKER`、`INDUHUB_INTERNAL_MQTT_USERNAME`、`INDUHUB_INTERNAL_MQTT_PASSWORD`。

HTTP Pull 包额外必填 `INDUHUB_HTTP_PULL_URL`；MQTT Bridge 包改用 `INDUHUB_MQTT_BRIDGE_BROKER` 与 `INDUHUB_MQTT_BRIDGE_TOPIC`；Modbus TCP 包额外必填 `INDUHUB_MODBUS_HOST` 与 `INDUHUB_MODBUS_DEVICE_CODE`；OPC UA 包额外必填 `INDUHUB_OPCUA_ENDPOINT`、`INDUHUB_OPCUA_DEVICE_CODE` 与 `INDUHUB_OPCUA_NODE_IDS`。

| 变量 | 包 | 说明 |
|---|---|---|
| `INDUHUB_TENANT_ID` | 全部 | 驱动实例所属租户 ID；宿主会同时导出为流程使用的 `INDUHUB_DRIVER_TENANT_ID` |
| `INDUHUB_DRIVER_INSTANCE_ID` | 全部 | 驱动实例 ID |
| `INDUHUB_INTERNAL_MQTT_BROKER` | 全部 | 内部 MQTT broker 主机名 |
| `INDUHUB_INTERNAL_MQTT_USERNAME` | 全部 | 内部 MQTT 用户名，只写入凭据文件 |
| `INDUHUB_INTERNAL_MQTT_PASSWORD` | 全部 | 内部 MQTT 密码，只写入凭据文件 |
| `INDUHUB_HTTP_PULL_URL` | `http-pull` | 要轮询的 JSON 端点 |
| `INDUHUB_MQTT_BRIDGE_BROKER` | `mqtt-bridge` | 外部 MQTT broker 主机名 |
| `INDUHUB_MQTT_BRIDGE_TOPIC` | `mqtt-bridge` | 外部订阅主题，支持 `+`/`#` 通配符 |
| `INDUHUB_MODBUS_HOST` | `modbus-tcp` | Modbus TCP PLC 主机名或 IP |
| `INDUHUB_MODBUS_DEVICE_CODE` | `modbus-tcp` | 读取值归属的设备编码 |
| `INDUHUB_OPCUA_ENDPOINT` | `opcua` | OPC UA 端点 URL，例如 `opc.tcp://host:4840` |
| `INDUHUB_OPCUA_DEVICE_CODE` | `opcua` | 读取值归属的设备编码 |
| `INDUHUB_OPCUA_NODE_IDS` | `opcua` | 节点映射 JSON 数组：`[{point, nodeId, datatype}]` |

任一必填变量缺失时，entrypoint 会在写入任何文件之前直接退出（fail fast）。

### 可选

| 变量 | 默认 | 说明 |
|---|---|---|
| `INDUHUB_HTTP_PULL_INTERVAL` | `60` | HTTP Pull 包的轮询间隔（秒），必须是规范正整数（不允许 `0`、前导零、符号或小数）；用于覆盖 inject 节点的 `repeat`。未设置 `INDUHUB_POLL_INTERVAL` 时，它也是其他包该变量的回退值 |
| `INDUHUB_INTERNAL_MQTT_PORT` | `1883` | 内部 MQTT broker 端口，规范正整数，范围 1–65535 |
| `INDUHUB_INTERNAL_MQTT_CLIENT_ID` | `induhub-driver-<tenant>-<instance>` | MQTT 客户端 ID |
| `INDUHUB_MQTT_BRIDGE_PORT` | `1883` | MQTT Bridge 外部 broker 端口，规范正整数，范围 1–65535 |
| `INDUHUB_MQTT_BRIDGE_CLIENT_ID` | `induhub-driver-<tenant>-<instance>-mqtt` | MQTT Bridge 外部 broker 客户端 ID |
| `INDUHUB_MQTT_BRIDGE_USERNAME` | — | MQTT Bridge 外部 broker 用户名；与密码必须同时设置 |
| `INDUHUB_MQTT_BRIDGE_PASSWORD` | — | MQTT Bridge 外部 broker 密码；只写入凭据文件 |
| `INDUHUB_MODBUS_PORT` | `502` | Modbus TCP 端口，规范正整数，范围 1–65535 |
| `INDUHUB_MODBUS_UNIT` | `1` | Modbus 单元 ID，规范非负整数，范围 0–247 |
| `INDUHUB_MODBUS_START` | `0` | 起始寄存器地址，规范非负整数，范围 0–65535 |
| `INDUHUB_MODBUS_QUANTITY` | `2` | 读取寄存器数量，规范正整数，范围 1–125 |
| `INDUHUB_POLL_INTERVAL` | 回退到 `INDUHUB_HTTP_PULL_INTERVAL` | 非 HTTP 包（MQTT Bridge、Modbus TCP、OPC UA）的采集/心跳间隔（秒），规范正整数；用于覆盖 inject 的 `repeat` 与健康 `metrics.interval`（Modbus 还写入 `modbus-read.rate`）。Helm 为非 HTTP 包设置此变量 |
| `INDUHUB_MODBUS_BYTE_ORDER` | `big` | Modbus 寄存器字节序，只接受 `big` 或 `little`；其他值 fail fast |
| `INDUHUB_HTTP_PULL_HEADERS` | `{}` | HTTP Pull 包专用：JSON 对象形式的附加 HTTP 请求头，由流程运行时读取；其他包忽略 |
| `INDUHUB_COLLECTOR_OWNER` | Pod 名 | 自定义驱动租约持有者标识，最长 64 字符 |
| `INDUHUB_CUSTOM_BUFFER_BYTES` | `67108864` | 每个自定义实例的落盘缓冲上限（字节） |
| `INDUHUB_CUSTOM_BUFFER_FILES` | `20000` | 每个自定义实例的缓冲批次文件上限 |

以下内部变量用于测试或自定义挂载路径，生产环境应使用默认值：

| 变量 | 默认 | 说明 |
|---|---|---|
| `DRIVER_HOST_DATA_DIR` | `/data` | 流程与凭据的输出目录（自定义时需同步调整 `settings.js` 的 `flowFile`） |
| `DRIVER_HOST_PACKAGE_DIR` | `/opt/driver-package` | 流程包所在目录 |
| `DRIVER_HOST_SETTINGS_DIR` | `/opt/driver-host` | `settings.js` 所在目录 |
| `DRIVER_HOST_NODE_RED_BIN` | 自动解析 | Node-RED 可执行文件路径，主要用于测试 |

## 凭据处理

- 流程文件 `flow.json` 不包含 MQTT 凭据，broker 节点只引用主机、端口和客户端 ID 环境变量。
- entrypoint 依据内部 broker 节点 ID `0f1e2d3c4b5a6977` 生成 `/data/flows_cred.json`，内容形如 `{"0f1e2d3c4b5a6977": {"user": "...", "password": "..."}}`。
- 当 `INDUHUB_MQTT_BRIDGE_USERNAME` 与 `INDUHUB_MQTT_BRIDGE_PASSWORD` 同时设置时，entrypoint 再为外部 broker 节点 ID `0f1e2d3c4b5a6988` 追加一条凭据：`{"0f1e2d3c4b5a6988": {"user": "...", "password": "..."}}`。只设置其中一个变量会 fail fast。HTTP Pull 不设置这两个变量，因此凭据文件只含内部 broker。
- 凭据值只来自环境/Secret，写入后以 `umask 077` 和 `chmod 600` 保护；写入完成后从进程环境中移除，避免函数节点通过 `env.get` 读取。
- 设置中 `credentialSecret: false` 是 **C2 在受控容器内的明确选择**（Node-RED 默认使用 `credentialSecret` 加密，明文文件在默认行为下不会加载），并非默认行为；C2 已评估并接受明文文件的剩余风险。该文件位于 `/data` 卷内，仅 node-red 用户可读；请同时依赖 Pod/Secret 边界。若需要更严格的模型，可改用固定 `credentialSecret` 或部署阶段通过 Admin API 写入。
- 日志不会输出密码；入口只记录驱动包名、租户、实例和间隔。

## 无界面运行

`settings.js` 默认关闭以下能力，仅在显式开启编辑器时例外：

- `disableEditor`：默认 `true`；设置 `INDUHUB_RED_EDITOR=1` 后启用编辑器；
- `httpAdminRoot`：默认 `false`；开启编辑器后为 `/red`；
- `httpNodeRoot: false`：不提供节点 HTTP 端点；
- `functionExternalModules: false`：函数节点不能加载外部模块；
- `nodesDir: "/opt/driver-extra/node_modules"`：只加载镜像构建期安装的协议节点包，运行期不安装新包；
- 不配置数据库存储模块，流程上下文使用内存。

默认无界面模式下，Node-RED 不启动对外 HTTP 服务；容器不映射端口，也不创建 Service/Ingress。开启编辑器后，Service 暴露 1880，并由 Web 反向代理到 `/red/`。镜像显式设置 `HEALTHCHECK NONE`，因为继承的 Node-RED 健康检查依赖 HTTP 管理端点，在无界面模式下必然失败。

### 编辑器认证

- 默认使用平台账号校验：编辑器把用户名/密码提交给 `/api/v1/auth/login`，再调用 `/api/v1/me`，只允许 `driver.driver.write`、`*` 或平台管理员的账号进入；
- Node-RED 会话有效期 8 小时；账号被停用后，最长 8 小时内仍可能使用既有会话；
- 平台接口不可用或需要应急入口时，可设置 `INDUHUB_RED_EDITOR_LOCAL_FALLBACK=1`，回退到 `INDUHUB_RED_EDITOR_USER` / `INDUHUB_RED_EDITOR_PASSWORD` 的本地凭据；生产默认关闭；
- 平台登录请求走集群内 `INDUHUB_API_URL`，不经过公网。

## 每实例隔离

设置 `driverHost.perInstance=true` 后，平台不再把所有自定义驱动放进同一个 driver-host：

- API/worker 通过 Kubernetes API 为每个运行中的自定义实例创建 `induhub-driver-<id>` Deployment、同名 Service 和 `induhub-driver-<id>-data` PVC；
- 容器只注入 `INDUHUB_DRIVER_INSTANCE_ID`，bundle-runner 只拉取该实例的流程，一个实例的修订不会重启其他实例；
- 编辑器地址为 `/red/<id>/`，Web 反向代理按实例 ID 解析对应 Service（`kube-dns`）；
- 停止实例把 Deployment 缩到 0；删除实例删除 Deployment、Service 与 PVC；
- 编辑器点击“部署”后，`bundle-runner` 检测 `/data/flows.json` 变化，把流程回写到平台内部接口；平台刷新契约节点并校验后保存，实例的路由与工具节点由平台维护，用户协议函数与新增节点保留；
- 回写使用实例凭据，不把全局采集令牌放进实例 Pod；回写只移除平台内部 broker 节点，用户自建的外部 broker 节点保留；
- 平台拒绝的流程（缺少契约节点等）只记录日志，本地编辑器仍可继续修改；凭据文件 `flows_cred.json` 不回写；
- worker 每 60 秒对账一次，自动修复缺失资源并清理不属于任何实例的受管 Deployment；
- 控制面使用专用 ServiceAccount `induhub-control`，只授予本命名空间的 Deployment、Service、PVC 读写权限。

共享 bundle 在该模式下不再包含自定义实例；未开启时仍保持单 host 模式。

## 离线节点包

- 平台“节点包”页上传 `.tar.gz`，内容根目录必须是 `node_modules/`，并包含依赖；不接受符号链接、硬链接、设备文件和路径穿越，默认上限 20 MiB；
- 至少有一个 `node_modules/<package>/package.json` 声明 `node-red` 节点；
- 审核通过时平台用 OTA Ed25519 签名密钥对 SHA-256 摘要签名；未配置该密钥时审核返回 503；拒绝/停用的包不会被下发；
- 每个自定义实例可绑定一组已审核节点包；实例 Pod 的 `node-packages` init 容器使用实例凭据拉取清单，校验 SHA-256 与签名后解压到 emptyDir；
- Node-RED 的 `nodesDir` 同时包含镜像内置节点和该 emptyDir；包内依赖不会被 npm 在线安装；
- 节点包内容不含 `flows_cred.json` 或设备凭据；需要外部 broker 凭据的流程仍应通过平台配置；
- 打包示例：`tar -czf bundle.tar.gz node_modules/<节点包> node_modules/<依赖…>`，先排除 `node_modules/.bin` 等符号链接；原生模块需与镜像的 Alpine / Node 22 ABI 匹配。

## 自定义驱动缓冲与租约

Bundle 模式的宿主同时运行一个 `reliability.js` 工作进程，为 `custom-node-red` 实例提供与 Python 采集器等价的离线能力：

- 自定义流程使用平台自带的 `induhub-out` 输出节点（`kind=readings|health`），读取/健康数据由该节点**直接写入** `/data/custom-spool/<instance>/`，不先经过 broker；
- 读数先以原子写入加 `fsync` 落到 `pending/`（`0600`），QoS 1 发布成功后删除；broker 恢复后按时间顺序补传，批次 `batch_id` 由流程生成，平台侧幂等；
- 健康快照写到 `health/latest.json`，工作进程转发到 `iot.internal.driver-health` 时合并 `metrics.buffer = {depth, dropped, bytes, max_bytes}`，缓冲丢弃会触发平台的采集器缓冲告警；
- 每个实例通过 `X-Collector-Owner`（取自 Pod 名）续租 45 秒；续租返回 409 时停止发布并清空该实例的待发批次，避免多副本重复上报；
- 单实例缓冲上限由 `INDUHUB_CUSTOM_BUFFER_BYTES`（默认 64 MiB）和 `INDUHUB_CUSTOM_BUFFER_FILES`（默认 20000）控制，超出后淘汰最旧批次并累加 `dropped`；
- Helm 默认为 `/data` 创建 `induhub-driver-host-data` PVC（`driverHost.persistence`），Pod 重启后补传未发送批次。

静态模式（`driverHost.mode=static`）不启用该工作进程。

## 健康上报（HTTP Pull 包）

以下为 **HTTP Pull 包**的健康心跳与错误上报语义，均发布到 `iot.internal.driver-health`，QoS 1。其他驱动包（例如 [MQTT Bridge](../../drivers/mqtt-bridge/README.md)、[Modbus TCP](../../drivers/modbus-tcp/README.md)、[OPC UA](../../drivers/opcua/README.md)）的映射节点名、成功判定与心跳条件见各自包的 README。

- `Map to internal readings` 成功生成读数后，把 `lastPollStatus` 写为 `connected`、`lastPollError` 写为 `null`；
- `Health timer` inject 节点按 `INDUHUB_HTTP_PULL_INTERVAL`（与轮询相同的间隔）触发，首次在启动后 5 秒执行；`Build health from last poll` 读取上述状态并发布，`metrics.interval` 为当前轮询间隔。首次轮询前没有状态，默认发布 `connected`（表示宿主存活）；
- 每次成功轮询时，`Map to internal readings` 还会通过第 2 路输出立即发布 `connected` 健康；健康与读数是两次独立 MQTT 发布，投递顺序不做保证，失败恢复后的首条读数仍可能先到达并被平台拒绝，下一次轮询即恢复正常；
- 轮询失败时（HTTP 请求节点启用了 `senderr`，仅覆盖传输层错误；HTTP 4xx/5xx 由映射节点检查 `msg.statusCode` 后抛错，映射函数抛错也会被 `Poll errors` catch 节点捕获），`Build error health` 把状态写为 `error` 并保存截断到 512 字符的 `last_error`，同时立即发布带 `metrics.interval` 的 error 健康；
- 心跳报告的是**最近一次轮询结果**，因此持续失败期间心跳保持 `error`，直到下一次轮询成功后才恢复 `connected`。

健康消息只包含 `driver_instance_id`、`status`、`last_error`（error 时）和 `metrics`；不需要也不接受 `tenant_id`。平台通过 `GET /api/v1/driver-instances/<instance-id>/health` 返回最新健康状态。

手动用 `mosquitto_pub` 发布健康消息仅用于**故障注入或排障**，不是正常运行时上报健康的方式。

## C2 静态宿主边界

C2 只部署**一个静态驱动宿主**（默认 HTTP Pull 包）：镜像固定、环境变量由 Helm values 与 Secret 提供、单副本运行。宿主会自动发布读数与最近一次处理结果的健康心跳；平台侧驱动实例的启动/停止、按实例动态编排多租户宿主属于 P1-E 的集成范围。在 P1-E 的宿主编排落地之前，平台 `start`/`stop` 仅更新平台状态，C2 不为每个实例动态启停宿主。Helm 模板与本地 mock 端点只是静态部署与验证手段。

宿主只持有内部消息总线凭据，不持有数据库凭据。驱动运行时向内部主题 `iot.internal.readings` 发布规范化读数，向 `iot.internal.driver-health` 发布实例健康，由平台内部接入服务校验入库。

## HTTP Pull 本地 mock 端点

`scripts/mock_http_pull.py` 是仅依赖 Python 标准库的本机 mock 服务（**仅用于 HTTP Pull 包**），默认监听 `127.0.0.1:18080`，不需要 Docker、外部网络或真实 broker：

```bash
python scripts/mock_http_pull.py
# 可选：python scripts/mock_http_pull.py --host 127.0.0.1 --port 18080
```

每次 `GET` 都返回 HTTP 200、`Content-Type: application/json`，并在请求时生成新的 UTC 时间戳：

```json
{"deviceId": "DEV-001", "timestamp": "2026-11-23T08:30:00.123456+00:00", "temperature": 23.5, "humidity": 45}
```

字段名与 `drivers/http-pull/mapping.json` 一致（`deviceId`、`timestamp`、`temperature` → `T01`、`humidity` → `H01`，`quality` 可选）。`POST`、`PUT`、`PATCH`、`DELETE`、`OPTIONS` 返回 405，`HEAD`、`TRACE` 返回 501，每个请求向 stdout 打印一行日志。把 `INDUHUB_HTTP_PULL_URL` 指向该端点的可达地址即可联调；容器内的 `127.0.0.1` 指向容器自身，因此上面的 `docker run` 示例用 `--add-host=mock-host:host-gateway` 把宿主机映射为 `mock-host`，再访问 `http://mock-host:18080/measurements`。mock 端点不使用外部网络，也不包含真实数据，仅用于本地验证，不参与平台状态。自动化验证见 `backend/tests/test_driver_host_contract.py` 中的 `test_mock_http_pull_serves_json_contract_and_rejects_post`。

## Modbus TCP 本地 mock 服务

`scripts/mock_modbus_server.py` 是仅依赖 Python 标准库的本机 Modbus TCP mock 服务（**仅用于 Modbus TCP 包**），默认监听 `127.0.0.1:15020`：

```bash
python scripts/mock_modbus_server.py
# 可选：python scripts/mock_modbus_server.py --port 15020 --temperature 23.5 --humidity 45
```

它只实现功能码 3（读保持寄存器），返回两个大端寄存器（温度 ×10、湿度 ×10），其他功能码返回异常码 1；每个请求打印一行日志。把 `INDUHUB_MODBUS_HOST` 指向该端点的可达地址、`INDUHUB_MODBUS_PORT=15020` 即可联调。该服务不模拟真实 PLC 的全部行为（无认证、无写操作、无异常注入矩阵），仅用于本地验证；真实设备验收属于 P1-E/P2 后续环境门禁。

## 驱动包测试

驱动包各自的 `tests/test_mapping.py` 同名。把多个驱动目录直接传给 pytest 时，pytest 不会自动发现 `backend/pyproject.toml`，需要显式用 `-c` 加载后端配置以启用 importlib 导入模式：

```bash
python -m pytest -c backend/pyproject.toml \
  drivers/modbus-tcp/tests/test_mapping.py \
  drivers/mqtt-bridge/tests/test_mapping.py \
  drivers/http-pull/tests/test_mapping.py
```

包含 `backend/tests` 路径的调用（例如宿主契约测试）会自动发现 `backend/pyproject.toml`；Task 5 验收使用带 `-c backend/pyproject.toml` 的驱动测试命令。不要新增仓库根目录的 pytest 配置，否则会丢失 `asyncio_mode=auto` 等后端设置。

## 安全约束

- 非 root 运行（`USER node-red`，uid 1000），`/data` 为可写卷；Kubernetes 以 emptyDir 挂载 `/data` 时会遮蔽镜像内的属主设置，需由 Pod 安全上下文（如 `fsGroup: 1000`）或初始化步骤确保 node-red 用户可写；
- 镜像和流程不含凭据、内部主机名或客户数据；
- 不含数据库依赖；静态模式不启用编辑器或管理员端点，bundle 模式的编辑器按开关启用并走平台账号认证；
- 不在启动日志或错误信息中打印密码。
