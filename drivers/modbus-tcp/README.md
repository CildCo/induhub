# Modbus TCP 驱动包

`modbus-tcp` 是一个参考驱动包：通过 `node-red-contrib-modbus` 的 `modbus-read` 节点按固定周期从 Modbus TCP 服务器读取保持寄存器（功能码 3），把寄存器值换算为测点，并按映射发布到内部主题 `iot.internal.readings`。流程按相同周期向 `iot.internal.driver-health` 发布**最近一次读取结果**：`connected` 或携带 `last_error` 的 `error`。心跳还负责检测读取停滞：首次心跳后超过 2 个轮询周期没有成功映射寄存器，或最近一次成功读取已超过 2 个轮询周期，都会报告 `error`；成功读取后自动恢复 `connected`。

该包只描述驱动契约、流程与映射，不包含任何真实 PLC 地址、凭据或客户数据。Node-RED 宿主镜像与部署属于宿主任务；Flow 中的 PLC 主机、端口、单元 ID、起始地址、寄存器数量与轮询周期由宿主在启动时写入（见下文“宿主替换”）。

## 包结构

```
drivers/modbus-tcp/
├─ driver.yaml        # 驱动清单：版本、协议、配置 schema、能力与资源
├─ mapping.json       # 平台映射契约：原始字段 → 测点编码
├─ registers.json     # 寄存器元数据：偏移、缩放、单位、寄存器类型
├─ flow.json          # Node-RED 流程（modbus-read + 核心节点）
├─ requirements.lock  # 依赖锁定、Node 运行时要求与许可证说明
├─ README.md
└─ tests/
   └─ test_mapping.py # 映射语义、流程结构与 mock 服务器测试
```

`mapping.json` 与 `registers.json` 在开发期被编译进 `flow.json` 的函数常量（属于包源码，不是每实例配置）；**镜像只携带 `flow.json`**，运行时不读取这两个文件。

## 配置

`driver.yaml` 中的 `config_schema` 描述驱动实例可配置项：

| 字段 | 类型 | 必填 | 默认 | 取值范围 | 说明 |
|---|---|---|---|---|---|
| `host` | string | 是 | — | — | Modbus TCP 服务器主机名或 IP |
| `port` | integer | 否 | `502` | 1–65535 | Modbus TCP 端口 |
| `unit_id` | integer | 否 | `1` | 0–247 | Modbus 单元 ID |
| `start_address` | integer | 否 | `0` | 0–65535 | 起始寄存器地址 |
| `quantity` | integer | 否 | `2` | 1–125 | 一次读取的寄存器数量 |
| `interval` | integer | 否 | `60` | ≥ 1 | 轮询与心跳间隔（秒） |
| `device_code` | string | 是 | — | — | 读数归属的设备编码 |
| `byte_order` | string | 否 | `big` | `big` / `little` | 16 位寄存器的字节序 |

驱动实例的实际配置由平台 Driver Manager 保存并校验；本包不存储实例配置值。

## 环境变量

宿主（C2）在启动 Node-RED 时注入以下环境变量。必填项缺失时，宿主在写入任何文件之前直接退出。

| 变量 | 必填 | 默认 | 说明 |
|---|---|---|---|
| `INDUHUB_MODBUS_HOST` | 是 | — | Modbus TCP 服务器主机名或 IP |
| `INDUHUB_MODBUS_DEVICE_CODE` | 是 | — | 读数归属的设备编码；流程运行时读取 |
| `INDUHUB_MODBUS_PORT` | 否 | `502` | 端口，规范正整数，1–65535 |
| `INDUHUB_MODBUS_UNIT` | 否 | `1` | 单元 ID，规范非负整数，0–247 |
| `INDUHUB_MODBUS_START` | 否 | `0` | 起始寄存器地址，规范非负整数，0–65535 |
| `INDUHUB_MODBUS_QUANTITY` | 否 | `2` | 寄存器数量，规范正整数，1–125 |
| `INDUHUB_POLL_INTERVAL` | 否 | 同 `INDUHUB_HTTP_PULL_INTERVAL`（默认 `60`） | 轮询与心跳间隔（秒），规范正整数 |
| `INDUHUB_MODBUS_BYTE_ORDER` | 否 | `big` | 只接受 `big` 或 `little`；其他值由宿主 fail fast |
| `INDUHUB_DRIVER_TENANT_ID` | 是 | — | 驱动实例所属租户 ID；宿主由 `INDUHUB_TENANT_ID` 派生 |
| `INDUHUB_DRIVER_INSTANCE_ID` | 是 | — | 驱动实例 ID |
| `INDUHUB_INTERNAL_MQTT_BROKER` | 是 | — | 内部 MQTT broker 主机名 |
| `INDUHUB_INTERNAL_MQTT_PORT` | 否 | `1883` | 内部 MQTT broker 端口 |
| `INDUHUB_INTERNAL_MQTT_CLIENT_ID` | 否 | 由宿主生成 | 内部 MQTT 客户端 ID |
| `INDUHUB_INTERNAL_MQTT_USERNAME` | 由宿主决定 | — | 内部 MQTT 用户名，只写入 `flows_cred.json` |
| `INDUHUB_INTERNAL_MQTT_PASSWORD` | 由宿主决定 | — | 内部 MQTT 密码，只写入 `flows_cred.json` |

### 宿主替换

`modbus-client` 与 `modbus-read` 的数值字段不会被 contrib 节点当作 `${ENV}` 占位符求值。宿主在把 `flow.json` 复制到 `/data/flows.json` 后，用一个小型 `node` 脚本写入以下字段，并重新解析文件以确认 JSON 有效：

- `modbus-client`：`tcpHost`、`tcpPort`、`unit_id`、`clienttype: "tcp"`；
- `modbus-read`：`unitid`、`adr`、`quantity`、`rate`（= `INDUHUB_POLL_INTERVAL`）、`rateUnit: "s"`。

宿主同时把 inject 节点的 `repeat` 改写为同一间隔。HTTP Pull 与 MQTT Bridge 包的间隔变量与行为保持不变。

### 内部 MQTT 凭据

内部 broker 节点 ID 固定为 `0f1e2d3c4b5a6977`。凭据不来自 `flow.json`，而是由宿主写入 `/data/flows_cred.json`（模式 600），以 broker 节点 ID 为键，并在写入后从进程环境中移除。本包不使用外部 broker，因此不需要桥接凭据变量。凭据文件不得提交到仓库。

## 映射与寄存器元数据

`mapping.json` 使用平台通用的“原始字段 → 测点编码”契约，可直接通过后端 `validate_mapping`：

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

`registers.json` 保存寄存器元数据（不参与平台注册，仅包内使用）：

```json
{
  "points": {
    "temperature": {"offset": 0, "scale": 0.1, "unit": "°C"},
    "humidity": {"offset": 1, "scale": 0.1, "unit": "%"}
  },
  "register_type": "holding",
  "start_offset": 0
}
```

- `registers.json` 的 `points` 键是中间字段名，`offset` 是相对 `start_address` 的寄存器偏移，必须为非负整数；
- `scale` 为乘数（默认 `1`），读数 = `寄存器值 × scale`，结果四舍五入到 3 位小数；
- `unit` 仅写入读数的 `raw.unit`，不参与计算；
- `register_type` 当前固定为 `holding`（功能码 3）；
- `mapping.json` 的 `points` 把中间字段映射为平台测点编码（`temperature → T01`、`humidity → H01`）；
- `quantity` 必须覆盖最大的 `offset`（`quantity > 最大 offset`），且 `start_address + quantity` 不能超过 65536；寄存器数组短于映射所需时会报错并上报 `error` 健康。

### 输出形状与解码

`modbus-read` 节点输出 1 的 `msg.payload` 是**寄存器数组**（例如 `[235, 450]`），原始响应对象位于 `msg.responseBuffer`（`{data, buffer}`）。`Map registers` 只解码 `msg.payload`：

- 每个元素必须是 **number 类型**的 0–65535 整数（UInt16）；字符串、`null`、布尔值、小数与越界值都会被拒绝；
- `byte_order: "big"`（默认）直接使用该值；
- `byte_order: "little"` 对每个寄存器交换高低字节（`((v & 0xff) << 8) | (v >> 8)`）；
- 按 `registers.json` 的 `offset` 取值，应用 `scale` 并四舍五入到 3 位小数；
- 生成中间对象 `{device_code, ts, temperature, humidity}`，再按 `mapping.json` 生成读数。

每个测点生成一条规范化读数：

```json
{
  "tenant_id": 1,
  "driver_instance_id": 12,
  "device_code": "PLC-001",
  "point_code": "T01",
  "ts": "2026-11-23T08:30:00.000Z",
  "value": 23.5,
  "quality": "GOOD",
  "raw": {"register": 0, "unit": "°C"}
}
```

`ts` 取当前 UTC 时间（ISO 8601），`quality` 固定为 `GOOD`，`raw.register` 为绝对寄存器地址（`start_address + offset`）。所有 `value` 均为数值类型。

以下情况由 `Map registers` 抛错，由 `Poll errors` catch 节点转为 `error` 健康：`msg.payload` 不是数组、数组为空、寄存器值不是 UInt16、寄存器数量不足以覆盖某个 `offset`、缺少设备编码、映射为空、租户/实例 ID 缺失或非法、`offset`/`scale` 非法。

`modbus-client` 的连接错误**不会**进入 catch：该配置节点调用 `error` 时不携带 `msg`，且不维护 `users`，catch 无法按节点 ID 命中，因此 catch 作用域只包含 `modbus-read` 与 `Map registers`。连接中断或读失败由心跳的停滞检测覆盖：`Map registers` 每次成功都会写入 `lastSuccessfulReadAt`，心跳在首次心跳后超过 2 个轮询周期仍无成功读取、或最近成功已超过 2 个轮询周期时，发布 `status:"error"` 且 `last_error` 为 `超过 2 个轮询周期未成功读取寄存器`（截断到 512 字符）；后续成功读取会重置为 `connected`。该检查只在心跳时执行，不按消息刷屏。

## 流程

1. `modbus-client`（`Modbus TCP PLC`）：TCP 客户端配置节点，节点 ID `0f1e2d3c4b5a6990`；数值字段由宿主写入。连接失败不会进入 catch，由心跳停滞检测覆盖。
2. `modbus-read`（`Read holding registers`）：功能码 3（`HoldingRegister`），`showErrors: true`；连接建立后按 `rate`/`rateUnit` 自动轮询，无需额外 inject 触发。第 1 路输出寄存器数组，第 2 路（错误/空消息）不接线。
3. `function`（`Map registers`）：按上文语义解码并生成读数；成功时把 `lastPollStatus` 写为 `connected`、`lastPollError` 写为 `null`。第 2 路仅在状态从非 `connected` 变为 `connected` 时输出一条即时 `connected` 健康消息。
4. `mqtt out`（`Publish internal readings`）：向 `iot.internal.readings` 发布，QoS 1，内部 broker。
5. `inject`（`Health timer`）：按同一间隔（启动后 5 秒首次）触发心跳。
6. `function`（`Build health from last poll`）：维护 `firstHealthAt`（首次心跳时间）与 `lastSuccessfulReadAt`（最近一次成功映射时间）。首次心跳后超过 2 个轮询周期仍无成功读取，或最近成功已超过 2 个轮询周期时，发布 `status:"error"`、`last_error:"超过 2 个轮询周期未成功读取寄存器"`；否则读取 `lastPollStatus`/`lastPollError`，状态为 `error` 时附带 `last_error`。`metrics.interval` 取 `INDUHUB_POLL_INTERVAL`。成功读取会重置为 `connected`。
7. `catch`（`Poll errors`）：作用域为 `modbus-read` 与 `Map registers`。
8. `function`（`Build error health`）：把状态写为 `error`，把错误信息截断到 512 字符，并立即发布带 `metrics.interval` 的 error 健康。
9. `mqtt out`（`Publish driver health`）：向 `iot.internal.driver-health` 发布，QoS 1，不保留。
10. `mqtt-broker`（`Internal broker`）：节点 ID `0f1e2d3c4b5a6977`，主机/端口/客户端 ID 来自 `${INDUHUB_INTERNAL_MQTT_*}`，凭据来自 `flows_cred.json`。

健康消息只包含 `driver_instance_id`、`status`、`last_error`（仅 error）和 `metrics`，不需要也不接受 `tenant_id`。健康与读数是两个独立 MQTT 发布，投递顺序不做保证。

## Mock / 真实设备边界

仓库根目录的 `scripts/mock_modbus_server.py` 是仅依赖 Python 标准库的本机 mock 服务器：

```bash
python scripts/mock_modbus_server.py
# 可选：python scripts/mock_modbus_server.py --port 15020 --temperature 23.5 --humidity 45
```

默认监听 `127.0.0.1:15020`，只实现功能码 3，返回两个大端寄存器（温度 ×10、湿度 ×10），其他功能码返回异常码 1；数量/长度非法返回异常码 3，地址越界返回异常码 2；每个请求打印一行日志。它只用于本地验证映射、轮询与健康路径，**不模拟真实 PLC 的全部行为**（无认证、无写操作、无完整异常矩阵），也不参与平台状态。真实 PLC 的验收（连接稳定性、重连、超时、字节序、寄存器窗口）属于 P1-E/P2 后续环境门禁，本包不声称已完成硬件验收。

## 依赖与许可证

- 运行时：Node-RED 4.0.x；
- 第三方节点：`node-red-contrib-modbus` **5.20.0**，许可证 **BSD-3-Clause**；
- 该包仅在镜像构建期通过 `EXTRA_NPM_PACKAGES` 安装到 `/opt/driver-extra`，由 `settings.js` 的 `nodesDir` 加载；运行期不执行 `npm install`；
- **Node 版本要求：** `node-red-contrib-modbus` 5.20.0 从公共 npm 安装；更高版本 5.4x–5.62 依赖一个 Cloudsmith 私有 tarball，离线/受限网络无法构建。宿主仍使用 Node 22 变体 `NODE_RED_IMAGE=nodered/node-red:4.0.9-22`，宿主的 extras 安装使用 `--engine-strict`，版本不匹配会使构建失败；
- 构建期需要访问 npm registry 以及该包依赖的 `@openp4nr/modbus-serial` tarball URL；运行期不下载任何依赖；
- 构建示例：

```bash
docker build -f deploy/driver-host/Dockerfile \
  --build-arg DRIVER_PACKAGE=modbus-tcp \
  --build-arg NODE_RED_IMAGE=nodered/node-red:4.0.9-22 \
  --build-arg EXTRA_NPM_PACKAGES="node-red-contrib-modbus@5.20.0" \
  -t induhub/driver-host:modbus-tcp .
```

## 本地测试

```bash
python -m pytest drivers/modbus-tcp/tests/test_mapping.py
```

多个驱动包一起运行时，需显式加载后端配置以启用 importlib 导入模式（各包测试文件同名）：

```bash
python -m pytest -c backend/pyproject.toml \
  drivers/modbus-tcp/tests/test_mapping.py \
  drivers/mqtt-bridge/tests/test_mapping.py \
  drivers/http-pull/tests/test_mapping.py
```

测试覆盖：真实 `modbus-read` 输出形状（`payload` 寄存器数组、`responseBuffer` 信封且两者取不同值）、严格 UInt16 类型、大端/小端、缩放与四舍五入、短/空/非数组输入、缺少设备编码、空映射、健康状态迁移、断读 watchdog（首次心跳后超时、最近成功超时、成功恢复）、错误截断、流程结构与 catch 作用域（不含 client）、`driver.yaml` 通过 `validate_driver_manifest`、`mapping.json` 通过 `validate_mapping`、`registers.json` 元数据一致性，以及用标准库 Modbus 客户端对 mock 服务器做真实回环套接字测试（功能码 3、异常码 1/2/3）。

宿主契约（构建参数、环境变量校验、数值替换）见 `backend/tests/test_driver_host_contract.py`。
