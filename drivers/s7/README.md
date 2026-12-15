# Siemens S7 采集器

平台主动读取 S7-300/400/1200/1500 的标签，按周期写入内部读数主题。

## 数据源字段

- `ip_address`：PLC IPv4 地址。
- `rack_number` / `slot_number`：机架与槽位，S7-1200/1500 常用 `0/1`。
- `plc_type`：`300/400` 或 `1200/1500`。
- `device_code`：接收读数的平台设备编码，部署时自动创建。

## 标签地址

支持西门子写法，平台会转换为 Node-RED S7 节点的地址：

| 西门子地址 | 数据类型 | 转换结果 |
|---|---|---|
| `DB1.DBX0.0` | bool | `DB1,X0.0` |
| `DB1.DBB2` | byte | `DB1,B2` |
| `DB1.DBW4` | int | `DB1,I4` |
| `DB1.DBW4` | word | `DB1,WORD4` |
| `DB1.DBD6` | real | `DB1,REAL6` |
| `M0.0` / `I0.0` / `Q0.0` | bool | 原样 |

S7-1200/1500 需要在 CPU 属性中允许 PUT/GET，并关闭目标 DB 的优化访问。

## 运行方式

驱动宿主以 bundle 模式从平台拉取生成的 flow，修订变化时自动重启加载。运行时不安装任何 npm 包。
