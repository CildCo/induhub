# InduHub 边缘代理（参考实现）

本目录是一个独立的参考边缘代理：它轮询 InduHub 云端为某个已注册边缘节点下发的期望状态，
用 Podman/Docker 管理 `induhub-driver-<instance_id>` 容器，并把任务结果、心跳和日志回传云端。

代理只负责“对齐期望状态”，不保存业务数据，也不会在本地推导或修改 revision。

## 运行要求

- Python 3.11+
- Podman 或 Docker（`INDUHUB_EDGE_RUNNER=none` 时不依赖容器运行时）
- 能访问 InduHub API（建议使用 HTTPS 或受控内网）

## 安装

```bash
cd edge/agent
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt

export INDUHUB_API_URL=http://induhub.example.internal:8000/api/v1
export INDUHUB_EDGE_CODE=edge-01
export INDUHUB_EDGE_TOKEN='创建节点时只显示一次的令牌'
python -m edge.agent.main
```

在仓库根目录运行时，`python -m edge.agent.main` 即可；也可以把 `edge/agent` 作为包安装到独立环境。

## 环境变量

| 变量 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `INDUHUB_API_URL` | 是 | — | 云端 API 根地址，含 `/api/v1`，例如 `http://host:8000/api/v1` |
| `INDUHUB_EDGE_CODE` | 是 | — | 边缘节点编码（创建节点时填写） |
| `INDUHUB_EDGE_TOKEN` | 是 | — | 节点令牌，只在创建/轮换时显示一次 |
| `INDUHUB_COLLECTOR_TOKEN` | 否 | — | 注入驱动容器的内部采集令牌；与平台 `collector_token` 一致 |
| `INDUHUB_EDGE_RUNNER` | 否 | `podman` | `podman` / `docker` / `none` |
| `INDUHUB_EDGE_STATE_DIR` | 否 | `/var/lib/induhub-edge` | 期望状态缓存目录，写入 `state.json` |
| `INDUHUB_EDGE_INTERVAL` | 否 | `15` | 每轮同步间隔（秒） |
| `INDUHUB_EDGE_LOG_LINES` | 否 | `100` | 每批上报的日志行数（云端单批最多 100 行） |
| `INDUHUB_INTERNAL_MQTT_BROKER` | 否 | — | 注入容器内的内部 MQTT 地址 |
| `INDUHUB_INTERNAL_MQTT_PORT` | 否 | `1883` | 注入容器内的内部 MQTT 端口 |
| `INDUHUB_INTERNAL_MQTT_USERNAME` | 否 | — | 注入容器内的内部 MQTT 用户名 |
| `INDUHUB_INTERNAL_MQTT_PASSWORD` | 否 | — | 注入容器内的内部 MQTT 密码 |

`INDUHUB_INTERNAL_MQTT_*` 只有在设置了 `INDUHUB_INTERNAL_MQTT_BROKER` 时才会注入容器；
驱动容器启动脚本要求内部 broker 的地址、用户名和密码同时存在。

每个运行中的驱动实例由 Agent 启动为独立容器。Agent 会注入
`INDUHUB_HOST_MODE=bundle`、`INDUHUB_API_URL`、`INDUHUB_COLLECTOR_TOKEN`、
`INDUHUB_DRIVER_INSTANCE_ID` 和唯一的 `INDUHUB_INTERNAL_MQTT_CLIENT_ID`；
驱动宿主只拉取该实例的 bundle（`/internal/collector-flows?instance_id=…`），
因此一个实例的修订不会重启其他实例。

## systemd 单元示例

```ini
# /etc/systemd/system/induhub-edge-agent.service
[Unit]
Description=InduHub Edge Agent
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=induhub-edge
Group=induhub-edge
WorkingDirectory=/opt/induhub-edge
EnvironmentFile=/etc/induhub-edge/agent.env
ExecStart=/opt/induhub-edge/.venv/bin/python -m edge.agent.main
Restart=always
RestartSec=5
# 代理需要访问容器运行时；按实际发行版调整
SupplementaryGroups=podman
NoNewPrivileges=yes
PrivateTmp=yes

[Install]
WantedBy=multi-user.target
```

```bash
sudo install -d -m 0750 -o induhub-edge -g induhub-edge /etc/induhub-edge
sudo install -m 0600 -o induhub-edge -g induhub-edge agent.env /etc/induhub-edge/agent.env
sudo systemctl daemon-reload
sudo systemctl enable --now induhub-edge-agent
journalctl -u induhub-edge-agent -f
```

`agent.env` 示例：

```bash
INDUHUB_API_URL=https://induhub.example.internal/api/v1
INDUHUB_EDGE_CODE=edge-01
INDUHUB_EDGE_TOKEN=替换为节点令牌
INDUHUB_EDGE_RUNNER=podman
INDUHUB_EDGE_STATE_DIR=/var/lib/induhub-edge
INDUHUB_INTERNAL_MQTT_BROKER=induhub-mqtt.induhub.svc
INDUHUB_INTERNAL_MQTT_PORT=1883
INDUHUB_INTERNAL_MQTT_USERNAME=edge-driver
INDUHUB_INTERNAL_MQTT_PASSWORD=替换为密码
```

## Runner 选择

- `podman` / `docker`：调用对应 CLI，命令以参数数组形式执行，**不经过 shell**。
  - 容器名固定为 `induhub-driver-<instance_id>`。
  - 容器标签：`induhub.edge.managed=true`、`induhub.edge.node=<节点编码>`、
    `induhub.edge.hash=<镜像+环境变量哈希>`。
  - 每轮同步都会计算“镜像 + 环境变量”的哈希。哈希未变化时保留现有容器，不会重启；
    哈希变化或镜像升级时先 `rm -f` 再以 `run -d --restart unless-stopped` 重建。
  - 只清理带本节点标签且不在期望状态中的容器。
- `none`：空实现，只在内存中记录动作。适合联调 API、离线演练和 E2E 冒烟测试，
  不会实际启动容器。

## 行为说明

每一轮 `tick` 依次执行：

1. 发送心跳（版本、runner 能力）。失败只记录告警，不退出进程。
2. 拉取期望状态并原子写入 `state.json`；API 不可用时改用缓存继续对齐。
3. 对齐实例：期望 `running` 则创建/保持容器，其余状态则移除；
   同时清理本节点已不存在的受管容器。
4. 拉取 `pending` 任务，先上报 `running`，执行后上报 `succeeded` 或 `failed`。
   动作映射：`install` / `start` / `restart` / `upgrade` → 创建或更新容器；
   `stop` / `remove` → 移除容器。
5. 为运行中的实例上报最近 `INDUHUB_EDGE_LOG_LINES` 行日志，每轮最多一批。

revision 完全由云端维护：心跳、上报和日志都不会改变它。容器哈希相同则不会重启。

## 离线行为

- 网关/云端不可达时，代理不会停止或删除容器，而是继续按 `state.json` 中的最后期望状态对齐。
- 进程重启后如果 API 仍不可达，会直接读取 `state.json`。
- 任务、日志和上报在失败后会在下一轮重试；已经完成的任务由云端状态过滤，不会重复执行。
- 云端根据节点 `last_seen_at` 的年龄（90 秒）在读取时派生 `offline`，代理本身不需要上报离线。
- 所有网络请求超时为 15 秒，避免单轮阻塞过久。

## 安全建议

- 节点令牌等同于该节点的控制凭据：放在权限 `0600` 的 `EnvironmentFile` 中，
  不要写入仓库、镜像或命令行参数。怀疑泄露时立即在云端轮换令牌。
- 容器环境变量通过 `-e KEY=VALUE` 传入，拥有主机 root 权限或容器运行时权限的用户
  可以通过 `ps`/`inspect` 看到这些值。请把边缘主机视为受信边界，并限制运行时访问权限。
- 代理不拼接 shell 字符串，所有容器命令都是 argv 列表；日志与错误信息中的环境变量值会被脱敏。
- 驱动镜像应为受控仓库中的固定版本；代理只按云端下发的镜像名启动，不执行镜像内的自定义命令。
- 建议为 API 启用 TLS，并限制边缘主机只能访问云端 API 和内部 MQTT。
