# 升级、回滚与恢复

## 升级

1. 备份：确认 `induhub-backup` CronJob 最近一次成功，或手工执行 `pg_dump -Fc`。
2. 阅读目标版本的 changelog 与迁移说明。
3. 升级镜像与 chart：

```bash
helm upgrade induhub <chart> -n induhub --reuse-values \
  --set image.api=<registry>/induhub-api:<tag> \
  --set image.worker=<registry>/induhub-api:<tag> \
  --set image.web=<registry>/induhub-web:<tag>
```

4. 等待 API init 容器完成迁移；检查 `/api/v1/system/health` 和 `/system/health`。
5. 抽查设备最新值、告警、报表与审批页面。

## 回滚

```bash
helm history induhub -n induhub
helm rollback induhub <revision> -n induhub
```

数据库迁移默认不自动回滚；回滚前确认目标版本能读取当前 schema，必要时从备份恢复。

## 恢复演练

```bash
PGHOST=... PGUSER=... PGPASSWORD=... \
  scripts/restore_drill.sh /backup/induhub-YYYYMMDDTHHMMSSZ.dump induhub_restore_drill
```

脚本会恢复到临时库、校验核心表并在结束时删除临时库。生产恢复使用 `scripts/pg_restore.sh --yes`，先恢复到 scratch 库验证。
