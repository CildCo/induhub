# MQTT Bridge 协议驱动

`drivers/mqtt-bridge` 是 InduHub 的 MQTT 桥接参考驱动：它订阅**外部** MQTT broker 的某个主题，把 JSON 消息按映射规则转换为规范化读数，再发布到平台内部主题 `iot.internal.readings`；同时按心跳间隔把最近一次订阅处理结果发布到 `iot.internal.driver-health`。

本包只使用 Node-RED 4.0.x 自带的核心节点（`mqtt in`、`mqtt out`、`function`、`inject`、`mqtt-broker`），不包含第三方节点包，也没有运行时 `npm install`。流程、镜像与仓库中**不含任何真实凭据、内部主机名或客户数据**。

## 文件

| 文件 | 作用 |
|---|---|
| `driver.yaml` | 驱动清单：编码、协议、配置 schema、能力与资源 |
| `flow.json` | Node-RED 流程：外部订阅 → 映射函数 → 内部读数；健康心跳与错误上报 |
| `mapping.json` | 字段映射样例：源字段 → 测点编码、设备编码路径、时间戳与质量字段 |
| `requirements.lock` | 依赖锁定说明：仅 Node-RED 4.0.x 核心节点，无第三方包 |
| `README.md` | 配置、环境变量、主题、载荷、健康语义与安全边界 |
| `tests/test_mapping.py` | 映射规格模型、JS 执行（成功/畸形/空载荷）、流程结构与宿主契约测试 |

## 构建

宿主镜像通过构建参数选择驱动包，构建上下文必须是仓库根目录：

```bash
docker build -f deploy/driver-host/Dockerfile \
  --build-arg DRIVER_PACKAGE=mqtt-bridge \
  -t induhub/driver-host:mqtt-bridge .
```

MQTT 桥接只需要核心节点，因此不需要 `EXTRA_NPM_PACKAGES`。基础镜像固定为 `nodered/node-red:4.0.9`，不使用 `latest`。

## 配置（`driver.yaml`）

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `broker` | string | 是 | — | 外部 MQTT broker 主机名 |
| `port` | integer | 否 | `1883` | 外部 MQTT broker 端口 |
| `topic` | string | 是 | — | 订阅主题，支持 MQTT 通配符 `+` 与 `#` |
| `username` | string | 否 | — | 外部 broker 用户名；密码只来自 Secret |
| `interval` | integer | 否 | `60` | 健康心跳间隔（秒） |

资源请求/限制为 `100m` / `128Mi`；能力为 `[subscribe, read]`。

## 环境变量

平台部署层把实例配置写入宿主环境；流程中的 `${...}` 占位符由 Node-RED 在加载时替换。

### 必填（MQTT Bridge 包）

| 变量 | 说明 |
|---|---|
| `INDUHUB_TENANT_ID` | 驱动实例所属租户 ID；宿主同时导出为流程使用的 `INDUHUB_DRIVER_TENANT_ID` |
| `INDUHUB_DRIVER_INSTANCE_ID` | 驱动实例 ID |
| `INDUHUB_MQTT_BRIDGE_BROKER` | 外部 MQTT broker 主机名 |
| `INDUHUB_MQTT_BRIDGE_TOPIC` | 外部订阅主题 |
| `INDUHUB_INTERNAL_MQTT_BROKER` | 内部 MQTT broker 主机名 |
| `INDUHUB_INTERNAL_MQTT_USERNAME` | 内部 MQTT 用户名，只写入凭据文件 |
| `INDUHUB_INTERNAL_MQTT_PASSWORD` | 内部 MQTT 密码，只写入凭据文件 |

### 可选

| 变量 | 默认 | 说明 |
|---|---|---|
| `INDUHUB_MQTT_BRIDGE_PORT` | `1883` | 外部 broker 端口，规范正整数，范围 1–65535 |
| `INDUHUB_MQTT_BRIDGE_CLIENT_ID` | `induhub-driver-<tenant>-<instance>-mqtt` | 外部 broker 客户端 ID |
| `INDUHUB_MQTT_BRIDGE_USERNAME` | — | 外部 broker 用户名；与密码必须同时设置 |
| `INDUHUB_MQTT_BRIDGE_PASSWORD` | — | 外部 broker 密码；与用户名必须同时设置，只写入凭据文件 |
| `INDUHUB_POLL_INTERVAL` | `60` | 采集/心跳周期（秒），规范正整数；用于覆盖健康 inject 节点的 `repeat` 与健康 `metrics.interval`。未设置时回退到 `INDUHUB_HTTP_PULL_INTERVAL` |
| `INDUHUB_INTERNAL_MQTT_PORT` | `1883` | 内部 broker 端口 |
| `INDUHUB_INTERNAL_MQTT_CLIENT_ID` | `induhub-driver-<tenant>-<instance>` | 内部 broker 客户端 ID |

外部 broker 凭据是可选的：两者都未设置时，流程以匿名方式连接；只设置其中一个会 fail fast。

## 主题与过滤

- 外部订阅主题取自 `INDUHUB_MQTT_BRIDGE_TOPIC`，QoS 1；可使用 MQTT 通配符，例如 `factory/+/telemetry` 或 `sensors/#`。
- 每条消息按 JSON 解析；`mqtt in` 节点以 `datatype: "auto"` 投递 Buffer 或字符串，流程会先安全解析再映射。
- 只有成功映射并发布至少一个测点时，才会把最近状态置为 `connected`。

## 载荷示例

```json
{
  "deviceId": "DEV-001",
  "timestamp": "2026-11-23T08:30:00Z",
  "temperature": 23.5,
  "humidity": 45,
  "quality": "GOOD"
}
```

映射后发布到 `iot.internal.readings` 的单条读数：

```json
{
  "tenant_id": 1,
  "driver_instance_id": 2,
  "device_code": "DEV-001",
  "point_code": "T01",
  "ts": "2026-11-23T08:30:00Z",
  "value": 23.5,
  "quality": "GOOD",
  "raw": {"field": "temperature"}
}
```

## 映射

`mapping.json` 使用「源字段 → 测点编码」方向：

```json
{
  "points": {"temperature": "T01", "humidity": "H01"},
  "device_code_path": "deviceId",
  "ts_path": "timestamp",
  "quality_path": "quality"
}
```

- 路径支持点号分隔的嵌套字段，例如 `metrics.temperature`；
- `timestamp` 为数字时按毫秒时间戳转换，为字符串时原样使用，缺失时使用当前 UTC 时间；
- `quality` 缺失时默认为 `GOOD`；
- 源字段缺失或为 `null` 的测点会被跳过；若所有测点都缺失，则视为失败并上报 `error` 健康。

`mapping.json` 的字段目前在构建时**编译进 `flow.json` 的映射函数常量**（属于包源码，不是每实例配置）；宿主不会在运行期读取 `mapping.json`。因此修改点表或路径需要重新构建驱动流程/镜像，直到后续实现「配置 → 流程」的运行时注入为止。

## 健康语义

健康消息发布到 `iot.internal.driver-health`，QoS 1：

- 成功映射后，`Map external message` 把 `lastPollStatus` 置为 `connected`、`lastPollError` 置为 `null`；仅当上一条状态不是 `connected` 时（首条消息，或 `error` → 成功恢复）才立即补发一条 `connected` 健康，避免每条入站消息都重复发布。定时心跳仍按间隔发布；
- `Health timer` 按共享间隔触发，首次在启动后 5 秒执行；`Build health from last poll` 读取最近状态并发布 `metrics.interval`；启动后的前 2 个间隔内尚无消息时默认按 `connected` 上报（表示宿主存活），超过 2 个间隔仍无消息则转为 `error`；
- 消息解析或映射失败时（JSON 无效、非对象、缺少设备编码、无映射测点等），错误由 `Message errors` catch 节点捕获，`Build error health` 把状态置为 `error`，保存截断到 512 字符的 `last_error`，并立即发布 error 健康；
- **停滞看门狗**：`Build health from last poll` 维护 `firstHealthAt` 与 `lastMessageAt`（每条成功映射的消息都会刷新）。首次心跳后超过 2 个间隔仍无消息，或最近一条消息已超过 2 个间隔，心跳发布 `status:"error"`、`last_error:"超过 2 个轮询周期未收到外部 MQTT 消息"`（≤512 字符）。这能暴露外部 broker 不可达、订阅主题无数据或 topic 过滤器写错等静默故障；成功消息会刷新 `lastMessageAt` 并把状态恢复为 `connected`；
- 停滞检测只在**心跳**中产生 error 消息，不会对每条入站消息重复发布；心跳报告的是最近一次处理结果，持续失败期间保持 `error`，直到新消息到达或恢复后才能回到 `connected`。

健康载荷只包含 `driver_instance_id`、`status`、`last_error`（error 时）与 `metrics`，不接受 `tenant_id`。

## 凭据与安全

- 流程文件不包含凭据；内部 broker 节点 ID 为 `0f1e2d3c4b5a6977`，外部 broker 节点 ID 为 `0f1e2d3c4b5a6988`。
- 宿主 entrypoint 始终为内部 broker 写入凭据；当 `INDUHUB_MQTT_BRIDGE_USERNAME` 与 `INDUHUB_MQTT_BRIDGE_PASSWORD` 同时存在时，再为外部 broker 追加一条凭据。
- 凭据只写入 `/data/flows_cred.json`，以 `umask 077` 与 `chmod 600` 保护，写入后从进程环境移除，函数节点无法通过 `env.get` 读取。
- 日志不输出用户名或密码。
- 外部 broker 凭据只来自 Kubernetes Secret，不要写入 values、命令历史或镜像。
- 当前外部 broker 连接为**明文 MQTT**（`usetls: false`），未内置 TLS 证书、双向认证或凭据轮换配置。TLS 与相关安全加固属于后续任务；启用前不要把该桥接用于跨不可信网络的生产链路。

## 测试与 mock/live 边界

```bash
python -m pytest drivers/mqtt-bridge/tests/test_mapping.py -q
```

测试覆盖：

- Python 规格模型与 `mapping.json` 的一致性；
- 在安装 `node` 时执行流程内嵌 JS：合法 JSON 字符串、Buffer、畸形 JSON、非对象、缺少设备编码、无映射测点；
- 流程结构（外部/内部 broker、订阅主题与 QoS、健康/错误节点）与清单形状；
- 宿主契约（默认 `DRIVER_PACKAGE=http-pull`、外部 broker 凭据节点 ID）。

本包不连接真实 broker 或真实设备：测试只做静态检查与 JS 执行。真实 MQTT broker、主题 ACL 与设备联调属于 P1-E/P2 的环境验收范围，不在本包内声明已通过。
