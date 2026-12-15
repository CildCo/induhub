# Changelog

## 0.1.0

首个生产候选版本，覆盖设备接入、采集、规则告警、看板、边缘与交付。

### 采集与驱动
- Python Collector：Modbus TCP、Siemens S7、OPC UA、HTTP Pull、MQTT Bridge。
- 新增 SNMP、EtherNet/IP、三菱/欧姆龙/台达 Modbus TCP 变体驱动。
- 点位端序/字序、位提取、死区、源时间戳、陈旧标记、原始帧与 pcap。
- 自定义 Node-RED 驱动：每实例 Pod、编辑器 SSO、流程回写、签名节点包。

### 告警与运营
- 告警去重、确认、静默、解决、分派、SLA、批量处理、交接。
- 维护窗口按设备/分组/站点/产品生效，支持写入 allow/block/approval。
- 风暴合并、多级升级、值班表、通知模板与投递看板。
- 定时 CSV/Excel 报表、租户保留策略。

### 安全
- 点位联锁与危险写/命令/部署审批（二人复核）。
- 租户 RBAC、API Key、审计哈希链、X.509/mTLS、OIDC、配置密钥轮换工具。

### 交付
- Helm chart、PDB/反亲和、备份 CronJob、恢复演练脚本。
- 离线安装包、发布流水线与 SBOM/镜像签名工作流。
- 平台健康页、worker 心跳、长稳/负载脚本。
