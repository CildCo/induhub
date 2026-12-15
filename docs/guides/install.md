# 安装与首次启动

## 前置

- Kubernetes 1.28+（或 k3s），Helm 3.14+；
- 至少 4 CPU / 8 GiB 内存 / 40 GiB 磁盘；
- 可用的 PostgreSQL/TimescaleDB、Mosquitto（可用 chart 内置）；
- 离线环境先使用 `scripts/make_offline_bundle.sh` 生成镜像与 chart 包。

## 在线安装

```bash
helm repo add induhub <your-chart-repo>
helm upgrade --install induhub induhub/induhub \
  -n induhub --create-namespace \
  --set image.api=ghcr.io/<owner>/induhub-api:0.1.0 \
  --set image.worker=ghcr.io/<owner>/induhub-api:0.1.0 \
  --set image.web=ghcr.io/<owner>/induhub-web:0.1.0
```

首次部署后，API 的 init 容器会执行 Alembic 迁移；等待 `induhub-api`、`induhub-worker`、`induhub-web` 全部 Ready。

## 离线安装

```bash
TAG=0.1.0 scripts/make_offline_bundle.sh
# 将 dist/induhub-offline-0.1.0.tar.gz 拷到目标机
tar xzf induhub-offline-0.1.0.tar.gz
sudo k3s ctr images import induhub-offline-0.1.0/images/induhub-api-0.1.0.tar
sudo k3s ctr images import induhub-offline-0.1.0/images/induhub-web-0.1.0.tar
helm upgrade --install induhub induhub-offline-0.1.0/chart/induhub-0.1.0.tgz \
  -n induhub --create-namespace \
  --set image.api=induhub/api:0.1.0 \
  --set image.worker=induhub/api:0.1.0 \
  --set image.web=induhub/web:0.1.0
```

## 首次登录

按 chart 的 values 读取管理员初始账号；如使用测试种子，运行 `python scripts/dev_seed.py`。
登录后先修改默认密码，再创建租户、站点、产品和第一台设备。

## 验收

- `GET /api/v1/system/health` 返回 200；
- `/system/health` 显示 worker 心跳；
- 设备接入后遥测页出现读数，告警页可创建规则；
- 备份 CronJob 至少成功一次，并按 `docs/guides/ha.md` 做恢复演练。
