# 高可用与恢复边界

## 当前 chart 能力

- API/Worker/Web 支持多副本，配置 PodDisruptionBudget 与 podAntiAffinity。
- PostgreSQL/TimescaleDB 默认单实例 StatefulSet；Mosquitto 默认单实例。
- 备份由 `induhub-backup` CronJob 执行 `pg_dump -Fc`，保留天数可配置。

## 单节点边界

单控制面 + 单数据库适合试点和中小现场，但不满足节点故障自动切换。节点故障时：

1. 恢复节点或重新调度 Pod；
2. 从最近备份恢复到新数据库；
3. 用 `scripts/restore_drill.sh` 在临时库验证后再切换。

## 多节点建议

- 至少 3 个控制面/工作节点，API/Web/Worker 已有反亲和与 PDB；
- PostgreSQL 使用外部高可用集群（Patroni/CloudNativePG 或托管实例），通过 values 覆盖连接串；
- Mosquitto 使用外部 broker 或集群化方案；
- 定期执行恢复演练，记录 RPO/RTO；
- 升级前先备份，再按 `docs/guides/upgrade.md` 滚动。

## 尚未验证

- 真实双节点故障切换；
- 数据库主从/Patroni 自动 failover；
- 72 小时长稳与 6000 标签@1s 负载。
