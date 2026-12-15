# OPC UA 驱动包

`opcua` 是一个参考驱动包：通过 `node-red-contrib-opcua` 的 `OpcUa-Client` 节点，以 `readmultiple` 动作按固定周期批量读取一组 OPC UA 节点的 `Value` 属性，把返回值映射为测点，并发布到内部主题 `iot.internal.readings`。流程按相同周期向 `iot.internal.driver-health` 发布**最近一次读取结果**：`connected` 或携带 `last_error` 的 `error`。心跳还负责检测读取停滞：首次心跳后超过 2 个轮询周期没有成功读取，或最近一次成功读取已超过 2 个轮询周期，都会报告 `error`；成功读取后自动恢复 `connected`。

该包只描述驱动契约、流程与映射，不包含任何真实 OPC UA 端点、凭据或客户数据。Node-RED 宿主镜像与部署属于宿主任务；端点由宿主在启动时写入流程（见下文“宿主替换”）。

> **安全范围（本版本）：** 仅支持 **匿名访问 + SecurityPolicy `None` + SecurityMode `None`**。用户名/密码与证书认证是后续任务，本版本不提供。由于 SecurityMode 为 `None`，报文不加密也不签名，请仅在受信网络或已隔离的网段内使用；生产环境应同时遵循最小权限原则，仅暴露必要的只读节点。

## 包结构

```
drivers/opcua/
├─ driver.yaml        # 驱动清单：版本、协议、配置 schema、能力与资源
├─ mapping.json       # 平台映射契约：中间字段 → 测点编码
├─ nodes.json         # 节点元数据：中间字段 → {nodeId, datatype}
├─ flow.json          # Node-RED 流程（OpcUa-Client/Endpoint + 核心节点）
├─ requirements.lock  # 依赖锁定、Node 运行时要求与许可证说明
├─ README.md
└─ tests/
   └─ test_mapping.py # 映射语义、请求构建、watchdog 与流程结构测试
```

`mapping.json` 与 `nodes.json` 在开发期被编译进 `flow.json` 的函数常量；**镜像只携带 `flow.json`**，运行时不读取这两个文件。

## 配置

`driver.yaml` 中的 `config_schema` 描述驱动实例可配置项：

| 字段 | 类型 | 必填 | 默认 | 取值范围 | 说明 |
|---|---|---|---|---|---|
| `endpoint` | string | 是 | — | — | OPC UA 端点 URL，例如 `opc.tcp://host:4840` |
| `security_policy` | string | 否 | `None` | `None` | 本版本仅支持 `None` |
| `security_mode` | string | 否 | `None` | `None` | 本版本仅支持 `None`（匿名） |
| `interval` | integer | 否 | `60` | ≥ 1 | 轮询与心跳间隔（秒） |
| `device_code` | string | 是 | — | — | 读数归属的设备编码 |
| `node_ids` | array | 是 | — | ≥ 1 项 | 节点映射：`[{point, nodeId, datatype}]`，`point` 唯一 |

驱动实例的实际配置由平台 Driver Manager 保存并校验；本包不存储实例配置值。`node_ids` 运行期由宿主通过 `INDUHUB_OPCUA_NODE_IDS` 注入（JSON 数组字符串）。

### 节点映射示例

```json
[
  {"point": "temperature", "nodeId": "ns=3;s=Temperature", "datatype": "Double"},
  {"point": "humidity", "nodeId": "ns=3;s=Humidity", "datatype": "Double"}
]
```

- `point` 必须与 `mapping.json`、`nodes.json` 中的中间字段名一致，且在整个数组中唯一；
- `nodeId` 使用 OPC UA 节点 ID 字符串（`ns=<index>;s=<name>`，或 `i=`/`g=` 等标准形式）；
- `datatype` 使用**数值型** OPC UA 数据类型名（例如 `Double`、`Float`、`Int32`、`UInt16`）；本映射仅发布数值，非数值或布尔值会在运行期被逐点跳过；
- **`readmultiple` 的 `msg.payload` 只携带裸 nodeId 字符串**，不能附加 `;datatype=` 后缀：`node-opcua` 以贪婪的 `s=(.*)` 解析 NodeId，后缀会被并入标识符（得到 `Temperature;datatype=Double`），导致 `BadNodeIdUnknown`、永远读不到值。`datatype` 仅作为本地元数据写入读数 `raw`；
- **请求顺序**来自 `INDUHUB_OPCUA_NODE_IDS` 数组（`Build OPC UA request` 写入 `msg.pointOrder`），而不是 `nodes.json` 的键顺序；`nodes.json` 的键顺序仅作为回退。

## 环境变量

宿主（C2）在启动 Node-RED 时注入以下环境变量。必填项缺失时，宿主在写入任何文件之前直接退出。

| 变量 | 必填 | 默认 | 说明 |
|---|---|---|---|
| `INDUHUB_OPCUA_ENDPOINT` | 是 | — | OPC UA 端点 URL；宿主写入 `OpcUa-Endpoint` 配置节点 |
| `INDUHUB_OPCUA_DEVICE_CODE` | 是 | — | 读数归属的设备编码；流程运行时读取 |
| `INDUHUB_OPCUA_NODE_IDS` | 是 | — | 节点映射 JSON 数组（见上例）；流程运行时解析 |
| `INDUHUB_POLL_INTERVAL` | 否 | 同 `INDUHUB_HTTP_PULL_INTERVAL`（默认 `60`） | 轮询与心跳间隔（秒），规范正整数 |
| `INDUHUB_DRIVER_TENANT_ID` | 是 | — | 驱动实例所属租户 ID；宿主由 `INDUHUB_TENANT_ID` 派生 |
| `INDUHUB_DRIVER_INSTANCE_ID` | 是 | — | 驱动实例 ID |
| `INDUHUB_INTERNAL_MQTT_BROKER` | 是 | — | 内部 MQTT broker 主机名 |
| `INDUHUB_INTERNAL_MQTT_PORT` | 否 | `1883` | 内部 MQTT broker 端口 |
| `INDUHUB_INTERNAL_MQTT_CLIENT_ID` | 否 | 由宿主生成 | 内部 MQTT 客户端 ID |
| `INDUHUB_INTERNAL_MQTT_USERNAME` | 由宿主决定 | — | 内部 MQTT 用户名，只写入 `flows_cred.json` |
| `INDUHUB_INTERNAL_MQTT_PASSWORD` | 由宿主决定 | — | 内部 MQTT 密码，只写入 `flows_cred.json` |

### 宿主替换

`OpcUa-Endpoint` 配置节点不会把 `${ENV}` 占位符当作环境变量求值。宿主在把 `flow.json` 复制到 `/data/flows.json` 后：

- `INDUHUB_OPCUA_ENDPOINT` 必须以 `opc.tcp://` 开头且 host 部分非空，否则 entrypoint 在写入任何文件之前 fail fast（避免端点拼写错误被带入运行期）；
- 用一个 `node` 脚本校验 `INDUHUB_OPCUA_NODE_IDS`：必须是**非空 JSON 数组**，每项为对象，`point` 为唯一非空字符串，`nodeId` 与 `datatype` 为非空字符串；**且 `point` 集合必须与编译进流程的映射完全一致**（缺项、多项或改名都会 fail fast）；
- 把校验过的 `INDUHUB_OPCUA_ENDPOINT` 写入 `OpcUa-Endpoint` 配置节点（节点 ID `0f1e2d3c4b5a6991`），并重新解析文件确认 JSON 有效；
- 把两个 inject 节点的 `repeat` 改写为 `INDUHUB_POLL_INTERVAL`，并导出该变量供函数节点读取。

OPC UA 包没有其它需要宿主替换的数值字段。

### 内部 MQTT 凭据

内部 broker 节点 ID 固定为 `0f1e2d3c4b5a6977`。凭据不来自 `flow.json`，而是由宿主写入 `/data/flows_cred.json`（模式 600），以 broker 节点 ID 为键，并在写入后从进程环境中移除。本包不使用外部 broker，因此不需要桥接凭据变量。凭据文件不得提交到仓库。

## 映射与节点元数据

`mapping.json` 使用平台通用的“中间字段 → 测点编码”契约，可直接通过后端 `validate_mapping`：

```json
{
  "points": {
    "temperature": "T01",
    "humidity": "H01"
  },
  "device_code_path": "device_code",
  "ts_path": "ts"
}
```

`nodes.json` 保存节点元数据（不参与平台注册，仅包内使用）：

```json
{
  "points": {
    "temperature": {"nodeId": "ns=3;s=Temperature", "datatype": "Double"},
    "humidity": {"nodeId": "ns=3;s=Humidity", "datatype": "Double"}
  }
}
```

- `nodes.json` 的 `points` 键集合必须与 `mapping.json` 的 `points` 键集合一致；其键顺序只作为 `msg.pointOrder` 缺失时的回退，真实请求顺序来自 `INDUHUB_OPCUA_NODE_IDS`；
- `mapping.json` 的 `points` 把中间字段映射为平台测点编码（`temperature → T01`、`humidity → H01`）；
- `nodeId` 用于构造读取请求，`nodeId`/`datatype` 写入读数 `raw`；运行期优先使用 `INDUHUB_OPCUA_NODE_IDS` 提供的每实例节点映射。

## 输出形状与顺序

`OpcUa-Client` 的 3 路输出：

- **输出 1（索引 0）：** 当 `msg.payload` 是数组时，`readmultiple` 对**每个节点各发送一条消息**，`payload` 为标量值，`topic` 为该节点 ID；
- **输出 2（索引 1）：** 错误/状态监控消息（`{error, endpoint, status}`）；
- **输出 3（索引 2）：** 在逐个发送之后，再发送一条汇总消息，`payload` 为请求顺序的 **DataValue 数组**，`topic` 为请求项数组。

本流程把 **输出 3** 接到 `Map OPC UA values`（`flow.json` 中 `OpcUa-Client.wires[2]`），因为汇总数组才满足“请求顺序的数组 + 校验长度”的契约；输出 1 与输出 2 不接线。`Map OPC UA values` 的行为：

- `msg.payload` 必须是数组；为空数组或长度与当前映射（`msg.nodeMap`，缺省为 `nodes.json`）的测点数不一致时抛错；
- 若消息带有 `msg.pointOrder`（由 `Build OPC UA request` 写入，取自 `INDUHUB_OPCUA_NODE_IDS` 的 `point` 顺序），按该顺序把每个返回值映射到对应测点；缺失时退回 `nodes.json` 的键顺序；两者长度均与 `payload` 不一致时抛错；
- 每个元素既可以是 `{value: {value: <标量>}}` 的 DataValue 信封，也可以是 `{value: <标量>}` 或裸标量；函数会逐层解包 `value`；
- **逐点跳过规则：** 若某点的 `statusCode` 为坏（`isGoodish()` 为 false，或数值状态码置了 `0x80000000` 高位），或解包后的值不是有限数值（字符串、布尔、`null`、空串等），则**跳过该点**并记录 `node.warn`，不影响其它点；
- 若所有点都被跳过，则抛错 `no valid OPC UA values`，由 catch 转为 `error` 健康；
- 对保留下来的点生成读数，`ts` 取当前 UTC 时间（ISO 8601），`quality` 固定为 `GOOD`，`raw` 为 `{nodeId, datatype}`；所有 `value` 均为数值类型。

每个测点生成一条规范化读数：

```json
{
  "tenant_id": 1,
  "driver_instance_id": 12,
  "device_code": "OPC-001",
  "point_code": "T01",
  "ts": "2026-11-23T08:30:00.000Z",
  "value": 23.5,
  "quality": "GOOD",
  "raw": {"nodeId": "ns=3;s=Temperature", "datatype": "Double"}
}
```

以下情况由 `Build OPC UA request` 或 `Map OPC UA values` 抛错，由 `Poll errors` catch 节点转为 `error` 健康：`INDUHUB_OPCUA_NODE_IDS` 为空、非法 JSON、非数组、项非对象、缺少 `point`/`nodeId`/`datatype`、`point` 重复；`msg.payload` 非数组或为空；数组长度与配置不符；`pointOrder` 长度不符；消息中的测点没有对应映射；缺少设备编码；映射为空；租户/实例 ID 缺失或非法；全部值无效。

`OpcUa-Client` 的连接/会话错误走其输出 2，本流程不接线；`OpcUa-Client` 与 `OpcUa-Endpoint` 也不会进入 catch。因此 catch 作用域只包含 `Build OPC UA request` 与 `Map OPC UA values`（不含 client）。连接中断、服务端不可达或持续读失败由心跳的停滞检测覆盖：`Map OPC UA values` 每次成功都会写入 `lastSuccessfulReadAt`，心跳在首次心跳后超过 2 个轮询周期仍无成功读取、或最近成功已超过 2 个轮询周期时，发布 `status:"error"` 且 `last_error` 为 `超过 2 个轮询周期未成功读取 OPC UA 节点`（截断到 512 字符）；后续成功读取会重置为 `connected`。该检查只在心跳时执行，不按消息刷屏。

## 流程

1. `OpcUa-Endpoint`（`OPC UA Server`）：配置节点 ID `0f1e2d3c4b5a6991`，`secpol:"None"`、`secmode:"None"`、`none:true`（匿名）、`login:false`；`endpoint` 由宿主写入。
2. `inject`（`Poll timer`）：按 `INDUHUB_POLL_INTERVAL`（启动后 5 秒首次）触发；`repeat` 由宿主改写。
3. `function`（`Build OPC UA request`）：解析 `INDUHUB_OPCUA_NODE_IDS`，设置 `msg.action:"readmultiple"`、`msg.topic:"readmultiple"`、`msg.payload` 为**裸 nodeId 数组** `[nodeId, ...]`（不附加 `;datatype=`），并把 `point` 顺序与每实例节点映射写入 `msg.pointOrder` / `msg.nodeMap`。
4. `OpcUa-Client`（`Read OPC UA nodes`）：节点 ID `0f1e2d3c4b5a6992`，`action:"readmultiple"`、`time:60`、`timeUnit:"s"`、`keepsessionalive:true`、`setstatusandtime:false`；输出 3 接 `Map OPC UA values`。
5. `function`（`Map OPC UA values`）：按上文语义解包、跳过无效点、生成读数；成功时把 `lastPollStatus` 写为 `connected`、`lastPollError` 写为 `null`，并写入 `lastSuccessfulReadAt`。第 2 路仅在状态从非 `connected` 变为 `connected` 时输出一条即时 `connected` 健康消息。
6. `mqtt out`（`Publish internal readings`）：向 `iot.internal.readings` 发布，QoS 1，内部 broker。
7. `inject`（`Health timer`）：按同一间隔（启动后 5 秒首次）触发心跳。
8. `function`（`Build health from last poll`）：维护 `firstHealthAt` 与 `lastSuccessfulReadAt`，按上文的 2 周期停滞语义发布健康。
9. `catch`（`Poll errors`）：作用域为 `Build OPC UA request` 与 `Map OPC UA values`。
10. `function`（`Build error health`）：把状态写为 `error`，错误信息截断到 512 字符，并立即发布带 `metrics.interval` 的 error 健康。
11. `mqtt out`（`Publish driver health`）：向 `iot.internal.driver-health` 发布，QoS 1，不保留。
12. `mqtt-broker`（`Internal broker`）：节点 ID `0f1e2d3c4b5a6977`，主机/端口/客户端 ID 来自 `${INDUHUB_INTERNAL_MQTT_*}`，凭据来自 `flows_cred.json`。

健康消息只包含 `driver_instance_id`、`status`、`last_error`（仅 error）和 `metrics`，不需要也不接受 `tenant_id`。健康与读数是两个独立 MQTT 发布，投递顺序不做保证。

## Mock / 真实设备边界

本包**不包含也不声称已完成**任何 OPC UA 服务器或真实设备的联调。测试直接执行嵌入式 JS 映射函数（构造 `readmultiple` 的 DataValue 输出形状），并静态校验流程结构；不会连接真实 OPC UA 端点。匿名/None 安全模式在真实服务器上是否被允许、节点 ID 与数据类型是否匹配、连接/重连/超时行为、命名空间索引，均属于后续环境门禁（P1-E/P2）范围。

如需本地验证，可自行搭建受控的 OPC UA 测试服务器（例如 Prosys 或 node-opcua 示例服务器），把 `INDUHUB_OPCUA_ENDPOINT` 指向其可达地址、`INDUHUB_OPCUA_NODE_IDS` 指向其命名空间下的只读变量。此类服务器不随仓库提供。

## 依赖与许可证

- 运行时：Node-RED 4.0.x；
- 第三方节点：`node-red-contrib-opcua` **0.2.355**，许可证 **Apache-2.0**；
- 该包仅在镜像构建期通过 `EXTRA_NPM_PACKAGES` 安装到 `/opt/driver-extra`，由 `settings.js` 的 `nodesDir` 加载；运行期不执行 `npm install`；
- **Node 版本要求：** 该包声明 `engines.node >= 15`，但固定依赖 `node-opcua 2.160.0` 与 `node-opcua-crypto 4.16.0`，按计划在 Node 22 线上验证。构建时使用同一 Node-RED 补丁版本的 Node 22 变体：`NODE_RED_IMAGE=nodered/node-red:4.0.9-22`；宿主的 extras 安装使用 `--engine-strict`，版本不匹配会使构建失败。真实构建时需确认该 tag 存在，若不存在则使用最接近的 Node 22 变体并记录；
- 构建期需要访问 npm registry 以及 `node-opcua` 依赖的 tarball；运行期不下载任何依赖；
- 构建示例：

```bash
docker build -f deploy/driver-host/Dockerfile \
  --build-arg DRIVER_PACKAGE=opcua \
  --build-arg NODE_RED_IMAGE=nodered/node-red:4.0.9-22 \
  --build-arg EXTRA_NPM_PACKAGES="node-red-contrib-opcua@0.2.355" \
  -t induhub/driver-host:opcua .
```

## 本地测试

```bash
python -m pytest drivers/opcua/tests/test_mapping.py
```

多个驱动包一起运行时，需显式加载后端配置以启用 importlib 导入模式（各包测试文件同名）：

```bash
python -m pytest -c backend/pyproject.toml \
  drivers/opcua/tests/test_mapping.py \
  drivers/modbus-tcp/tests/test_mapping.py \
  drivers/mqtt-bridge/tests/test_mapping.py \
  drivers/http-pull/tests/test_mapping.py
```

测试覆盖：合法数值数组、DataValue `{value:{value:...}}` 解包、`pointOrder` 顺序重排、长度不符、非数组、空数组、非数值/坏状态逐点跳过（及全无效抛错）、缺少设备编码、租户/实例缺失、健康状态迁移、停滞 watchdog（首次心跳后超时、最近成功超时、成功恢复）、错误截断、`Build OPC UA request` 的节点配置解析与各类非法配置拒绝、流程结构（端点/客户端/`readmultiple`/聚合输出接线/主题/QoS/catch 作用域不含 client/watchdog）、`driver.yaml` 通过 `validate_driver_manifest`、`mapping.json` 通过 `validate_mapping`、`nodes.json` 与编译常量和映射键一致，以及 `requirements.lock` 的依赖/许可证锁定。

宿主契约（构建参数、环境变量校验、端点与节点映射替换）见 `backend/tests/test_driver_host_contract.py`。
