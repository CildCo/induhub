# 贡献指南

感谢你考虑为 InduHub 做出贡献。本文说明本地开发、测试、提交规范以及如何提出改动。

## 行为准则

参与本项目即表示你同意遵守 [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md)。

## 环境要求

- Python 3.11+
- Node.js 22+（与持续集成环境保持一致）
- 可选：PostgreSQL 16 + TimescaleDB、Mosquitto 2、Helm 3.14+、Docker

不依赖外部服务的后端单元测试可以使用默认的 SQLite 配置运行；时序聚合、MQTT 接入与并发相关行为建议连接真实的 PostgreSQL/TimescaleDB 与 Mosquitto 验证。

## 本地开发

### 后端

```bash
cd backend
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows: .venv\Scripts\activate
python -m pip install -e ".[dev]"
python ../scripts/dev_seed.py
python -m uvicorn induhub.main:app --reload --port 8000
```

`dev_seed.py` 会创建默认租户与管理员。租户管理员密码通过 `INDUHUB_ADMIN_PASSWORD` 环境变量提供；未提供时使用脚本内的演示默认值，仅限本地开发。

常用环境变量（均以 `INDUHUB_` 为前缀）：

- `INDUHUB_DATABASE_URL`：数据库连接串，例如 `postgresql+psycopg://user:password@localhost:5432/induhub`。
- `INDUHUB_JWT_SECRET`：JWT 签名密钥，非本地环境必须替换默认值。
- `INDUHUB_MQTT_HOST`、`INDUHUB_MQTT_PORT`：MQTT Broker 地址。
- `INDUHUB_CORS_ORIGINS`：允许的前端来源。

配置项定义见 `backend/src/induhub/core/config.py`。

数据库迁移位于 `backend/migrations`，使用 Alembic：

```bash
cd backend
alembic upgrade head
```

### 前端

```bash
cd frontend
npm ci
npm run dev
```

开发服务器默认监听 `http://127.0.0.1:5173`，并将 `/api` 代理到 `http://127.0.0.1:8000`。可通过 `INDUHUB_API_URL` 覆盖后端地址。

## 测试

提交前请在本地运行与改动相关的检查。

后端静态检查与单元测试：

```bash
ruff check backend
cd backend && python -m pytest
```

驱动包测试（每个驱动包含独立的 `tests/test_mapping.py`）：

```bash
python -m pytest -c backend/pyproject.toml drivers/*/tests
```

也可以只运行单个驱动：

```bash
python -m pytest -c backend/pyproject.toml drivers/http-pull/tests
```

前端类型检查与构建：

```bash
cd frontend
npm ci
npm run build
```

端到端测试：

```bash
cd frontend
npx playwright test
```

端到端测试默认使用 `http://127.0.0.1:5173`，可通过 `INDUHUB_WEB_URL` 指向已经部署的环境。需要后端与数据库可用。

集成测试使用 `integration` 标记，依赖 PostgreSQL 或 Mosquitto，不属于默认单元测试范围。

## 提交规范

采用 [Conventional Commits](https://www.conventionalcommits.org/) 风格：

```text
feat: add device group scope filter
fix: reject expired OTA download tokens
docs: document driver test command
test: cover alarm acknowledgement
```

- 类型使用 `feat`、`fix`、`docs`、`test`、`refactor`、`chore` 等。
- 标题使用祈使语气，聚焦“为什么”和可观察的行为变化。
- 一个提交只做一件事，避免把格式化与行为改动混在一起。
- 不提交生成物、虚拟环境、数据库文件、构建产物或本地缓存。

## Pull Request

提交 PR 前请确认：

1. 改动范围清晰，标题与描述说明行为变化和原因。
2. 列出本地运行过的检查命令及结果。
3. UI 改动附带使用合成演示数据的截图或录屏，不包含真实客户数据。
4. 新增或修改行为时同步更新相关文档与测试。
5. 不包含密钥、令牌、证书私钥、内部主机名、IP 地址、账号或客户名称。

PR 描述建议包含：背景、改动内容、验证方式、风险与回滚方式。评审通过后再合并；大型改动请先开 Issue 对齐范围。

## 如何提出改动

- **缺陷与小改动**：直接提交 Issue 或 PR，附上复现步骤、期望行为与实际行为。
- **新功能或较大重构**：先开 Issue 描述使用场景、影响范围与替代方案，达成一致后再实现。
- **安全漏洞**：不要开公开 Issue，按 [`SECURITY.md`](SECURITY.md) 私下报告。
- **文档改进**：可以直接提交 PR，说明不准确或缺失的部分。

## 许可证

提交贡献即表示你同意按 [Apache License 2.0](LICENSE) 授权你的贡献。本项目不要求签署贡献者许可协议（CLA）。
