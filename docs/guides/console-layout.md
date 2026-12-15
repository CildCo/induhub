# 双壳层控制台：业务工作台与管理后台

日期：2026-12-08

## 定位

InduHub 采用常见的 B 端双壳层：

- **业务工作台**：根路径 `/`，面向设备、采集、告警、规则、报表、看板等日常运维。
- **管理后台**：`/admin`，面向用户、角色、API Key、SSO、通知渠道、数据保留、审计、配额、模板和平台租户。

两者是**同一个 Vue 应用、同一套 API、同一套组件库**，不是两个前端工程，也不是第二套技术栈。

```text
/login                 登录
/                      业务工作台
/admin                 管理后台
/admin/users           用户管理
/admin/roles           角色管理
/admin/api-keys        API Key
/admin/sso             单点登录
/admin/channels        通知渠道
/admin/retention       数据保留
/admin/audit           审计日志
/admin/health          平台健康
/admin/quota           配额与用量
/admin/packages        设备包
/admin/tenants         租户管理（平台管理员）
/rules                 规则（业务）
/ota                   OTA 升级（业务）
```

## 权限

- `ADMIN_PERMISSIONS` 决定是否可以进入管理后台；平台管理员始终可以进入。
- 管理后台页面仍逐项使用 `iam.*`、`system.settings.*`、`audit.event.read`、`quota.quota.read` 等权限。
- 业务用户不会看到管理后台入口；租户管理员在顶栏看到“管理后台”，平台管理员只看到平台后台。
- 管理后台顶栏提供“业务工作台”，按 `auth.landingPath` 返回。

## 旧链接

旧 `/system/*` 保留重定向：

- `/system/users` → `/admin/users`
- `/system/audit` → `/admin/audit`
- `/system/packages` → `/admin/packages`
- `/system/rules` → `/rules`
- `/system/ota` → `/ota`

外部书签和既有 E2E 不需要同步改。

## 新增页面约定

- 业务页面放 `views/` 并在 `TENANT_NAV_ITEMS` 注册。
- 管理页面放 `views/system/` 并在 `ADMIN_NAV_ITEMS` 注册，路由 meta 必须带 `shell: "admin"` 和 `workspace: false`。
- 管理页面不要被业务页面直接 import；共享内容放 `components/`。
- 新路由必须有 `permission` 或 `permissionAny`，不要只靠菜单隐藏。

## 列表页与详情页

一个页面只承担一件事：列表页只做列表，记录的详情走独立路由。

- 列表：`/collectors`、`/devices`、`/products`，只放搜索、筛选和表格。
- 详情：`/collectors/:id`、`/devices/:id`，用页签分区，页签样式取 `base.css` 里的 `.detail-tabs` / `.tab-button` / `.tab-panel`。
- 同一页面上不要并列第二个不相关的列表；确属同一主题的（如平台采集与外部采集器、驱动实例与连接通道）用页签切换，不要上下堆叠。
- 列表可能变长时加分页：客户端列表用 `useClientPager` 搭配 `ListSurface` 底部的 `el-pagination`，只有超过一页时才出现。
- 记录级操作放在详情页头部或工具条，不要既在列表行又在详情页重复两套。

## 构建

管理后台是同 SPA 的懒加载路由，不新增构建产物。镜像构建支持 npm 镜像：

```bash
podman build \
  --build-arg REGISTRY=docker.m.daocloud.io \
  --build-arg NPM_REGISTRY=https://registry.npmmirror.com \
  -t induhub/web:local -f frontend/Dockerfile .
```
