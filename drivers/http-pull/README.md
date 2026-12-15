# HTTP Pull 参考驱动

`http-pull` 是一个参考驱动包：按固定周期向 HTTP 端点发起 `GET` 请求，读取 JSON 响应，按 `mapping.json` 将原始字段映射为平台测点编码，并把规范化读数发布到内部主题 `iot.internal.readings`。流程同时按相同周期向 `iot.internal.driver-health` 发布心跳，心跳内容为**最近一次轮询结果**：`connected` 或携带 `last_error` 的 `error`。

该包只描述驱动契约与流程，不包含任何真实地址、凭据或客户数据。Node-RED 宿主镜像与部署属于独立的宿主任务（C2）。

## 包结构

```
drivers/http-pull/
├─ driver.yaml        # 驱动清单：版本、协议、配置 schema、能力与资源
├─ mapping.json       # 原始字段 → 测点编码映射
├─ flow.json          # Node-RED 流程（仅使用核心节点）
├─ requirements.lock  # 依赖锁定说明
├─ README.md
└─ tests/
   └─ test_mapping.py # 映射辅助函数与示例测试
```

## 配置

`driver.yaml` 中的 `config_schema` 描述驱动实例可配置项：

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `url` | string | 是 | — | 要轮询的 JSON 端点 |
| `interval` | integer | 否 | `60` | 轮询间隔（秒）；流程 inject 节点默认 60，C2 部署时可覆盖 |
| `headers` | object | 否 | `{}` | 附加 HTTP 请求头 |

驱动实例的实际配置由平台 Driver Manager 保存并校验；本包不存储实例配置值。

## 环境变量

C2 宿主在启动 Node-RED 时注入以下环境变量。`INDUHUB_HTTP_PULL_URL`、`INDUHUB_HTTP_PULL_HEADERS` 与 `INDUHUB_DRIVER_*` 由流程在运行时读取；`INDUHUB_HTTP_PULL_INTERVAL` 由 C2 在部署时消费以覆盖 inject 的 `repeat`；`INDUHUB_INTERNAL_MQTT_*` 中的主机、端口和客户端 ID 由 `flow.json` 的 broker 配置引用，用户名/密码则由 `flows_cred.json` 消费（见下文），不由 `flow.json` 读取。

| 变量 | 必填 | 默认 | 消费方式 | 说明 |
|---|---|---|---|---|
| `INDUHUB_HTTP_PULL_URL` | 是 | — | 流程运行时 | 轮询目标 URL，来自实例配置 `url` |
| `INDUHUB_HTTP_PULL_INTERVAL` | 否 | `60` | C2 部署时 | 轮询间隔（秒）。流程 inject 节点默认写为 60；C2 部署时用该变量覆盖 inject 的 `repeat` |
| `INDUHUB_HTTP_PULL_HEADERS` | 否 | `{}` | 流程运行时 | JSON 对象形式的附加请求头，来自实例配置 `headers` |
| `INDUHUB_DRIVER_TENANT_ID` | 是 | — | 流程运行时 | 驱动实例所属租户 ID |
| `INDUHUB_DRIVER_INSTANCE_ID` | 是 | — | 流程运行时 | 驱动实例 ID |
| `INDUHUB_INTERNAL_MQTT_BROKER` | 是 | — | 流程 broker 配置 | 内部 MQTT broker 主机名 |
| `INDUHUB_INTERNAL_MQTT_PORT` | 否 | `1883` | 流程 broker 配置 | 内部 MQTT broker 端口 |
| `INDUHUB_INTERNAL_MQTT_CLIENT_ID` | 否 | 由宿主生成 | 流程 broker 配置 | 内部 MQTT 客户端 ID |
| `INDUHUB_INTERNAL_MQTT_USERNAME` | 由宿主决定 | — | `flows_cred.json` | 内部 MQTT 用户名，由宿主 Secret 注入 |
| `INDUHUB_INTERNAL_MQTT_PASSWORD` | 由宿主决定 | — | `flows_cred.json` | 内部 MQTT 密码，由宿主 Secret 注入 |

### 内部 MQTT 凭据（C2）

Node-RED 的 broker 凭据不来自 `flow.json`，而是保存在与流程同目录的 `flows_cred.json` 中，并以 broker 节点 ID 为键。本包的 broker 节点 ID 为 `0f1e2d3c4b5a6977`。凭据文件不应提交到仓库。

Node-RED 默认使用 `credentialSecret` 对 `flows_cred.json` 加密。**明文凭据文件在默认 `credentialSecret` 行为下不会加载。** C2 必须选择以下一种机制：

1. **固定 `credentialSecret`：** 宿主以固定 Secret 启动 Node-RED，并使用同一 secret 加密/写入凭据文件。凭据值可使用 `${ENV_VAR}` 占位符，由 Node-RED 在加载时替换（示例仅为占位符，仓库不包含该文件）：

```json
{
  "0f1e2d3c4b5a6977": {
    "user": "${INDUHUB_INTERNAL_MQTT_USERNAME}",
    "password": "${INDUHUB_INTERNAL_MQTT_PASSWORD}"
  }
}
```

2. **关闭加密（受控容器）：** 在受控容器中设置 `credentialSecret: false`，此时可加载明文凭据文件；必须评估并接受明文文件的风险，并用文件权限或只读 Secret 挂载保护。
3. **部署时通过 Node-RED Admin API 写入（优先）：** 宿主在部署阶段通过 Admin API 写入 broker 凭据，避免在磁盘上放置静态凭据文件。

无论采用哪种方式，都必须保护 `flows_cred.json` 或其对应 Secret，并禁止把真实凭据或该文件提交到驱动包。`INDUHUB_INTERNAL_MQTT_USERNAME` 与 `INDUHUB_INTERNAL_MQTT_PASSWORD` 由凭据文件或 Admin API 消费，而不是由 `flow.json` 读取。

## 映射

`mapping.json` 的 `points` 是“原始字段 → 平台测点编码”：

```json
{
  "points": {"temperature": "T01", "humidity": "H01"},
  "device_code_path": "deviceId",
  "ts_path": "timestamp",
  "quality_path": "quality"
}
```

- `device_code_path`：响应中设备编码所在的字段路径，支持点号分隔的嵌套路径。
- `ts_path`：设备时间戳字段路径；数值按毫秒时间戳处理，缺失时使用当前时间。
- `quality_path`：可选质量字段路径；缺失时默认 `GOOD`。
- `points` 的键同样是字段路径：支持点号分隔的嵌套路径（如 `payload.temperature`）；路径中的数字段也可作为数组下标（如 `readings.0.value`）。

示例响应：

```json
{
  "deviceId": "D-001",
  "timestamp": "2026-11-20T08:30:00Z",
  "temperature": 23.5,
  "humidity": 45
}
```

对应规范化读数：

```json
[
  {
    "tenant_id": 1,
    "driver_instance_id": 12,
    "device_code": "D-001",
    "point_code": "T01",
    "ts": "2026-11-20T08:30:00Z",
    "value": 23.5,
    "quality": "GOOD",
    "raw": {"field": "temperature"}
  },
  {
    "tenant_id": 1,
    "driver_instance_id": 12,
    "device_code": "D-001",
    "point_code": "H01",
    "ts": "2026-11-20T08:30:00Z",
    "value": 45,
    "quality": "GOOD",
    "raw": {"field": "humidity"}
  }
]
```

流程按 QoS 1 将每条读数发布到 `iot.internal.readings`。平台内部接入服务会校验 `tenant_id`、驱动实例、设备、测点、时间戳与质量，再写入时序数据。

## 流程

`flow.json` 只使用 Node-RED 核心节点：

1. `inject`（`Poll timer`）：默认每 60 秒触发一次（与 `driver.yaml` 的 `interval` 默认值一致），启动后立即执行一次；C2 部署时可用 `INDUHUB_HTTP_PULL_INTERVAL` 覆盖 inject 的 `repeat`。
2. `function`（Configure request headers）：始终设置 `Accept: application/json`，并在 `INDUHUB_HTTP_PULL_HEADERS` 存在时合并其中请求头，通过 `msg.headers` 传给请求节点；`http request` 节点自身不重复配置 `Accept`。
3. `http request`：`GET ${INDUHUB_HTTP_PULL_URL}`，响应解析为对象；启用 `senderr`，传输层错误由 catch 节点捕获（节点配置为 `throwHttpErrors:false`，不会自行抛出 HTTP 状态错误）。
4. `function`（Map to internal readings）：先检查 `msg.statusCode`，非 2xx（如 500）直接抛出 `poll failed with HTTP <code>`；否则按内嵌映射生成规范化读数消息。成功时把 `lastPollStatus` 写为 `connected`、`lastPollError` 写为 `null`，并输出两路：第 1 路为读数，第 2 路为即时的 `connected` 健康消息。
5. `mqtt out`（Publish internal readings）：连接内部 broker，向 `iot.internal.readings` 发布，QoS 1。
6. `inject`（`Health timer`）：与轮询相同的 `repeat`（启动后 5 秒首次执行），触发健康心跳。
7. `function`（Build health from last poll）：读取 `lastPollStatus`/`lastPollError` 生成心跳；首次轮询前没有状态，默认 `connected`（宿主存活）；状态为 `error` 时附带 `last_error`。
8. `catch`（Poll errors）：捕获 `GET measurements` 的传输错误，以及 `Map to internal readings` 抛出的非 2xx/无效载荷错误。
9. `function`（Build error health）：把 `lastPollStatus` 写为 `error`、保存截断到 512 字符的 `lastPollError`，并生成带 `metrics.interval` 的 `status: "error"` 健康消息，`last_error` 同样截断到 512 字符。
10. `mqtt out`（Publish driver health）：接收心跳与映射节点第 2 路的即时成功健康，向 `iot.internal.driver-health` 发布，QoS 1，不保留。

成功轮询会通过第 2 路输出立即发布 `connected` 健康；健康与读数是两次独立 MQTT 发布，投递顺序不做保证，失败恢复后的首条读数仍可能先到达并被平台拒绝，下一次轮询即恢复。心跳报告最近一次轮询结果：持续失败期间心跳保持 `error`，直到下一次轮询成功写回 `connected`。健康消息只包含 `driver_instance_id`、`status`、`last_error`（仅 error）和 `metrics`；不需要也不接受 `tenant_id`。手动用 `mosquitto_pub` 发布健康消息仅用于故障注入或排障，正常运行时由宿主自动发布。

`requirements.lock` 声明运行时为 Node-RED 4.0.x core，且只使用核心节点（inject、http request、function、mqtt out、mqtt-broker），不需要第三方节点包。生产环境不执行运行时 `npm install`，依赖在宿主镜像构建时锁定。

## 平台注册与部署（C2）

1. 平台在 C1 阶段只登记 `driver.yaml`（manifest）与包校验和；`mapping.json` 属于驱动包内容，不随清单注册、也不由平台在 C1 校验，而是在包内离线校验（见“本地测试”）后由 C2 宿主读取并消费。
2. 平台计算驱动包校验和（C1 仅校验和登记，不抓取包内容）。
3. 创建驱动实例并填写 `url`、`interval`、`headers`；平台按租户/站点隔离实例。
4. C2 宿主读取 `flow.json`，注入上表环境变量，并按“内部 MQTT 凭据”写入 `flows_cred.json` 后启动无界面 Node-RED。
5. 实例启动后，宿主按本流程轮询并发布内部读数与最近一次轮询结果的心跳健康；平台内部接入服务完成校验与入库。

驱动宿主不得持有数据库凭据，只持有内部消息总线凭据；生产环境禁用 Node-RED 编辑器与 HTTP 管理端点。

## 本地测试

`tests/test_mapping.py` 中的 Python 辅助函数是**规范模型（spec model）**，用于独立验证映射语义；它不是运行时实现。测试同时从 `flow.json` 提取内嵌 JS 函数，核对其中的 `getPath` 辅助函数、点位映射与 `mapping.json` 一致；若本机存在 `node`，还会执行该 JS（含扁平路径与点号分隔的嵌套路径样例），校验 T01/H01、GOOD、ISO 时间戳与嵌套字段解析。

```bash
python drivers/http-pull/tests/test_mapping.py
```

也可使用 pytest：

```bash
python -m pytest drivers/http-pull/tests/test_mapping.py
```

### 本地 mock 端点验证

仓库根目录的 `scripts/mock_http_pull.py` 提供一个仅依赖 Python 标准库的本机 mock 端点，用于在不接入真实设备或外部网络的情况下验证本驱动包：

```bash
python scripts/mock_http_pull.py
```

默认监听 `localhost:18080`，可通过 `--host` / `--port` 修改。每次 `GET` 返回 HTTP 200、`Content-Type: application/json`，响应字段与本包 `mapping.json` 完全对应：

```json
{"deviceId": "DEV-001", "timestamp": "2026-11-23T08:30:00.123456+00:00", "temperature": 23.5, "humidity": 45}
```

即 `deviceId` → 设备编码、`timestamp` → 时间戳、`temperature` → `T01`、`humidity` → `H01`；`quality` 为可选字段，mock 未提供时按 `GOOD` 处理。时间戳在每次请求时重新生成。`POST`、`PUT`、`PATCH`、`DELETE`、`OPTIONS` 返回 405。把 `INDUHUB_HTTP_PULL_URL` 指向 `localhost:18080/measurements`（容器内运行时改为容器可达的主机别名）即可联调；宿主也会按轮询间隔自动向 `iot.internal.driver-health` 发布健康。手动 `mosquitto_pub` 只用于故障注入/排障。该端点只用于本地验证，不参与平台状态；按实例动态启停宿主仍属 P1-E 宿主编排范围。
