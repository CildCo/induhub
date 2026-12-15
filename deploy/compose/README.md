# InduHub 本地评估栈（Docker Compose）

本目录提供一套用于**本地评估和演示**的单机 Compose 拓扑：一个 TimescaleDB、一个 Mosquitto、API、后台 Worker、MQTT 接入 Worker、Web 前端和一次性种子任务。它不是生产部署方案。

> **安全警告（演示专用）**
>
> `mosquitto.conf` 使用 `allow_anonymous true`，没有密码、ACL 或 TLS。请不要把 1883 端口暴露到不可信网络，也不要把这套配置用于任何真实环境。需要认证或 mTLS 时，请使用 Helm 部署或自行配置 broker。

## 快速开始

前置条件：Docker Engine 24+，并带 Compose v2（`docker compose version`）。

```bash
cd deploy/compose
cp .env.example .env        # 修改其中的密码和密钥
docker compose up --build
```

首次启动会依次完成：

1. `db` 启动 TimescaleDB 并通过 `pg_isready` 健康检查。
2. `api` 执行 `alembic upgrade head`，再启动 uvicorn，健康检查通过 `/api/v1/system/health`。
3. `web` 构建前端并以 Nginx 提供静态页面，把 `/api/` 反向代理到 `api:8000`。
4. `seed` 在 API 健康后执行 `scripts/dev_seed.py` 和 `scripts/seed_demo.py`，创建演示租户、管理员、站点、产品、设备、测点、最近 24 小时的读数和一张演示看板，然后正常退出（退出码 0）。

打开 <http://localhost:8080>，使用下表的演示账号登录。

## 演示凭证

| 项目 | 值 |
| --- | --- |
| 用户名 | `admin` |
| 密码 | `.env` 中的 `INDUHUB_ADMIN_PASSWORD`（示例文件为 `admin123`） |
| 租户 | `default` |
| 站点 | `DEMO-SITE` |
| 产品 | `DEMO-TEMP`（数值属性 `t01`/`h01`，对应测点 `T01`/`H01`） |
| 设备 | `DEMO-001`、`DEMO-002` |
| 看板 | `demo-overview`（趋势图、仪表盘、数值卡、告警列表） |

演示数据由 `scripts/seed_demo.py` 按业务编码幂等写入：重复执行不会产生重复的租户、站点、产品、设备、测点、读数和看板。种子脚本只打印摘要，不打印任何密码。

## 服务与端口

| 服务 | 镜像 | 说明 |
| --- | --- | --- |
| `db` | `timescale/timescaledb:2.17.2-pg16` | 数据卷 `db-data`；数据库名/用户/密码来自 `.env` |
| `mosquitto` | `eclipse-mosquitto:2` | 数据卷 `mqtt-data`；匿名、无 TLS，**仅限本地** |
| `api` | 由 `backend/Dockerfile` 构建（`induhub-api:local`） | 启动前自动迁移；健康检查 `/api/v1/system/health` |
| `worker` | 同上 | `python -m induhub.worker.main` |
| `mqtt-worker` | 同上 | `python -m induhub.ingest.mqtt` |
| `web` | 由 `frontend/Dockerfile` 构建（`induhub-web:local`） | 映射到宿主机 `8080` |
| `seed` | 同上（API 镜像） | 一次性任务，成功后退出 |
| `driver-host` | 由 `deploy/driver-host/Dockerfile` 构建 | 可选，profile `drivers` |

宿主机只发布 `8080`（Web）。数据库和 MQTT 端口没有映射到宿主机；需要从宿主机调试时，可按需临时添加端口映射。

## 可选：HTTP Pull 驱动宿主

`driver-host` 使用 profile `drivers`，默认构建 `http-pull` 驱动包，并连接到栈内 `mosquitto`。它需要能访问一个返回测量 JSON 的 HTTP 端点；示例假设宿主机上的 mock 服务：

```bash
# 另开一个终端，在仓库根目录启动本机 mock 端点
python scripts/mock_http_pull.py --host 0.0.0.0

# 在 deploy/compose 目录启动驱动宿主
docker compose --profile drivers up --build driver-host
```

`docker-compose.yml` 通过 `extra_hosts` 把 `mock-host` 指向宿主机，`INDUHUB_HTTP_PULL_URL` 的默认值为 `http://mock-host:18080/measurements`。mock 端点固定上报设备编码 `DEV-001`、测点 `T01`/`H01`。演示种子只创建 `DEMO-001`/`DEMO-002`，因此若要让读数被平台接收，需要额外注册 `DEV-001` 设备并授予有效凭证；未注册时平台会记录并拒绝该读数，驱动健康状态仍会上报。

`INDUHUB_TENANT_ID` 和 `INDUHUB_DRIVER_INSTANCE_ID` 必须在 `.env` 中与平台内实际存在的租户/驱动实例 ID 一致（默认 `1` 仅适用于全新空库）。驱动宿主只持有内部 MQTT 凭据，不持有数据库凭据。

## 数据与卷

- `db-data`：PostgreSQL/TimescaleDB 数据。删除该卷等于重置平台。
- `mqtt-data`：Mosquitto 持久化消息。
- 首次从空卷启动才会执行数据库初始化；`alembic upgrade head` 每次 API 启动都会运行，可安全重复执行。

## 限制

- 单副本：API、Worker、数据库、MQTT 都没有高可用；任一组件故障会导致对应能力中断。
- 匿名 MQTT：没有认证和传输加密，仅用于单机演示。
- 演示凭证：`admin` 与示例密码是公开的演示值，禁止用于生产或任何可被外部访问的环境。
- 单机资源：默认未设置 CPU/内存限制，适合开发笔记本，不适合压测或长期运行。
- 生产部署：请使用 `charts/induhub` Helm Chart，并按 `docs/` 中的运行手册配置密钥、认证、持久化和网络策略。

## 停止与清理

```bash
cd deploy/compose

# 停止并删除容器和网络，保留数据卷
docker compose down

# 连同数据卷一起删除（不可恢复）
docker compose down -v
```

可选择删除本地构建的镜像：

```bash
docker image rm induhub-api:local induhub-web:local induhub-driver-host:local
```

## 排障

| 现象 | 排查 |
| --- | --- |
| `api` 一直不健康 | `docker compose logs api`；确认 `db` 已通过 `pg_isready`，并检查 `INDUHUB_DATABASE_URL` 中的密码是否含 URL 保留字符。 |
| `seed` 失败 | `docker compose logs seed`；确认 API 已健康，且 `.env` 中的 `INDUHUB_ADMIN_PASSWORD` 已设置。 |
| 登录失败 | 使用 `.env` 中的密码；若曾用不同的密码启动过种子，请重置数据卷后重试。 |
| 页面能打开但接口 502 | `docker compose ps` 确认 `api` 健康；查看 `docker compose logs web`。 |
| 看板趋势图暂无数据 | 等待约一分钟并刷新页面；种子脚本会尝试刷新连续聚合。若仍为空，检查 `DEMO-001`/`T01` 的读数是否存在。 |
