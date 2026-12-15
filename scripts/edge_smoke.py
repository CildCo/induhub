#!/usr/bin/env python3
"""End-to-end smoke test for the P2-5 edge agent API.

The script registers a throwaway node through the admin API, reuses or creates
a driver instance, assigns it, runs two ticks of the reference edge agent with
the ``none`` runner, and verifies that:

* the node becomes online after the agent heartbeat;
* at least one edge metric row was stored;
* the agent desired state contains the assigned instance and its revision;
* the install task created by the assignment reports ``succeeded``.

It prints a short PASS summary, cleans up the node/assignment (best effort for
a locally created driver instance, because the driver API has no delete
endpoint), and exits non-zero on failure.

Environment:

* ``INDUHUB_API_URL`` - admin API base URL, default ``http://127.0.0.1:8000/api/v1``
* ``INDUHUB_ADMIN_USER`` - default ``admin``
* ``INDUHUB_ADMIN_PASSWORD`` - default ``admin123``

Usage::

    python scripts/edge_smoke.py
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
EDGE_ROOT = REPO_ROOT / "edge"
if str(EDGE_ROOT) not in sys.path:
    sys.path.insert(0, str(EDGE_ROOT))

from agent.agent import Agent
from agent.client import EdgeClient
from agent.config import Config
from agent.runner import NullRunner
from agent.state import StateCache

DEFAULT_API_URL = "http://127.0.0.1:8000/api/v1"
HTTP_TIMEOUT = 15.0
TICKS = 2

# Minimal, structurally valid http-pull manifest. Only used when the tenant has
# no driver at all; a tenant with drivers reuses its first driver instead.
DRIVER_MANIFEST: dict[str, Any] = {
    "code": "http-pull",
    "name": "HTTP Pull Smoke Driver",
    "version": "1.0.0",
    "protocol": "http",
    "config_schema": {"type": "object", "properties": {}},
    "capabilities": ["poll"],
    "resources": {"cpu": "0.1", "memory": "64Mi"},
    "image": "induhub/driver-host:http-pull-1.0.0",
}


class SmokeError(RuntimeError):
    """A smoke assertion or API call failed with an operator-readable message."""


class AdminAPI:
    """Tiny JSON client for the admin API using only the standard library."""

    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = ""
        self.last_status: int | None = None

    def login(self, username: str, password: str) -> None:
        payload = self.request(
            "POST",
            "auth/login",
            {"username": username, "password": password},
            auth=False,
        )
        token = payload.get("access_token") if isinstance(payload, dict) else None
        if not token:
            raise SmokeError("登录成功但响应中没有 access_token")
        self.token = str(token)

    def request(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        *,
        auth: bool = True,
        accepted: tuple[int, ...] = (200, 201, 204),
        allow_error: bool = False,
    ) -> Any:
        url = f"{self.base_url}/{path.lstrip('/')}"
        data = None if body is None else json.dumps(body).encode("utf-8")
        request = urllib.request.Request(url, data=data, method=method)
        request.add_header("Accept", "application/json")
        if data is not None:
            request.add_header("Content-Type", "application/json")
        if auth:
            if not self.token:
                raise SmokeError("尚未登录，无法调用管理 API")
            request.add_header("Authorization", f"Bearer {self.token}")

        try:
            with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT) as response:
                self.last_status = response.status
                raw = response.read()
        except urllib.error.HTTPError as exc:
            self.last_status = exc.code
            detail = exc.read().decode("utf-8", "replace")[:500]
            if allow_error:
                return None
            raise SmokeError(f"{method} {path} 返回 HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise SmokeError(
                f"无法连接 InduHub API（{self.base_url}）：{exc.reason}"
            ) from exc

        if self.last_status not in accepted:
            if allow_error:
                return None
            raise SmokeError(f"{method} {path} 返回未预期的 HTTP {self.last_status}")
        if not raw:
            return None
        try:
            return json.loads(raw)
        except ValueError as exc:
            raise SmokeError(f"{method} {path} 返回了非 JSON 响应") from exc


def list_items(api: AdminAPI, path: str) -> list[dict[str, Any]]:
    payload = api.request("GET", path)
    items = payload.get("items") if isinstance(payload, dict) else None
    return (
        [item for item in items if isinstance(item, dict)]
        if isinstance(items, list)
        else []
    )


def ensure_driver(api: AdminAPI) -> dict[str, Any]:
    drivers = list_items(api, "drivers")
    if drivers:
        return drivers[0]
    try:
        created = api.request(
            "POST",
            "drivers",
            {"manifest": DRIVER_MANIFEST, "checksum": "edge-smoke"},
        )
    except SmokeError:
        # A concurrent run may have created it in between; fall back to the list.
        drivers = list_items(api, "drivers")
        if drivers:
            return drivers[0]
        raise
    if not isinstance(created, dict) or "id" not in created:
        raise SmokeError("创建驱动后响应缺少 id")
    return created


def ensure_instance(
    api: AdminAPI, driver: dict[str, Any], stamp: int
) -> tuple[dict[str, Any], bool]:
    """Reuse the first unassigned instance, otherwise create a smoke instance."""
    for instance in list_items(api, "driver-instances"):
        if instance.get("edge_node_id") is None:
            return instance, False

    created = api.request(
        "POST",
        "driver-instances",
        {
            "driver_id": driver["id"],
            "name": f"SMOKE-EDGE-INST-{stamp}",
            "config": {},
        },
    )
    if not isinstance(created, dict) or "id" not in created:
        raise SmokeError("创建驱动实例后响应缺少 id")
    return created, True


def find_install_task(
    api: AdminAPI, node_id: int, instance_id: int
) -> dict[str, Any] | None:
    for task in list_items(api, f"edge/nodes/{node_id}/tasks"):
        if task.get("instance_id") == instance_id and task.get("action") == "install":
            return task
    return None


def build_agent(
    api_url: str,
    code: str,
    token: str,
    state_dir: Path,
) -> tuple[Agent, EdgeClient, NullRunner, list[str]]:
    config = Config.from_env(
        {
            "INDUHUB_API_URL": api_url,
            "INDUHUB_EDGE_CODE": code,
            "INDUHUB_EDGE_TOKEN": token,
            "INDUHUB_EDGE_RUNNER": "none",
            "INDUHUB_EDGE_STATE_DIR": str(state_dir),
            "INDUHUB_EDGE_INTERVAL": "1",
        }
    )
    events: list[str] = []

    def log(event: str, level: str = "info", **fields: Any) -> None:
        if level in {"warning", "error"}:
            events.append(f"{level}:{event}")

    client = EdgeClient(config.api_url, config.edge_code, config.edge_token)
    runner = NullRunner()
    cache = StateCache(state_dir / "state.json")
    agent = Agent(config, client, runner, cache, log=log)
    return agent, client, runner, events


def cleanup(
    api: AdminAPI | None,
    node_id: int | None,
    instance_id: int | None,
    instance_created: bool,
) -> None:
    if api is None or node_id is None:
        return

    if instance_id is not None:
        api.request(
            "DELETE",
            f"edge/nodes/{node_id}/instances/{instance_id}",
            accepted=(200, 204, 404, 409),
            allow_error=True,
        )
        if api.last_status in (200, 204):
            print("      已解绑驱动实例")
        elif api.last_status not in (404, 409):
            print(
                f"      警告: 解绑实例失败（HTTP {api.last_status}）",
                file=sys.stderr,
            )

    if instance_created and instance_id is not None:
        # The driver API currently exposes no delete endpoint; attempt it so
        # the script stays correct if one is added later.
        api.request(
            "DELETE",
            f"driver-instances/{instance_id}",
            accepted=(204,),
            allow_error=True,
        )
        if api.last_status == 204:
            print("      已删除冒烟驱动实例")
        elif api.last_status in (404, 405):
            print(
                f"      提示: 驱动实例 API 不支持删除，保留实例 "
                f"#{instance_id}（未分配，前缀 SMOKE-EDGE-INST-）"
            )
        else:
            print(
                f"      警告: 删除冒烟驱动实例失败（HTTP {api.last_status}）",
                file=sys.stderr,
            )

    api.request(
        "DELETE",
        f"edge/nodes/{node_id}",
        accepted=(204, 404),
        allow_error=True,
    )
    if api.last_status in (204, 404):
        print("      已删除边缘节点")
    else:
        print(
            f"      警告: 删除边缘节点失败（HTTP {api.last_status}）",
            file=sys.stderr,
        )


def run() -> int:
    api_url = os.environ.get("INDUHUB_API_URL", DEFAULT_API_URL).rstrip("/")
    username = os.environ.get("INDUHUB_ADMIN_USER", "admin")
    password = os.environ.get("INDUHUB_ADMIN_PASSWORD", "admin123")

    stamp = int(time.time() * 1000)
    code = f"SMOKE-EDGE-{stamp}"

    api: AdminAPI | None = None
    client: EdgeClient | None = None
    node_id: int | None = None
    instance_id: int | None = None
    instance_created = False

    try:
        api = AdminAPI(api_url)
        api.login(username, password)

        # 1. Register the node and prepare a driver instance.
        created = api.request(
            "POST",
            "edge/nodes",
            {"code": code, "name": f"冒烟边缘节点 {stamp}"},
        )
        if not isinstance(created, dict) or not isinstance(created.get("node"), dict):
            raise SmokeError("创建边缘节点后响应缺少 node")
        node = created["node"]
        token = created.get("token")
        if not token:
            raise SmokeError("创建边缘节点后没有返回一次性令牌")
        node_id = int(node["id"])
        print(f"[1/5] 节点已创建: {code} (id={node_id})")

        driver = ensure_driver(api)
        instance, instance_created = ensure_instance(api, driver, stamp)
        instance_id = int(instance["id"])
        origin = "新建" if instance_created else "复用"
        print(
            f"[2/5] {origin}驱动实例: {instance.get('name')} "
            f"(id={instance_id}, driver={driver.get('code')})"
        )

        # 2. Assign the instance and read the authoritative revision.
        assigned = api.request("PUT", f"edge/nodes/{node_id}/instances/{instance_id}")
        if not isinstance(assigned, dict):
            raise SmokeError("分配实例后响应不是对象")
        revision = int(assigned["desired_revision"])
        print(f"[3/5] 实例已分配; 期望修订 #{revision}")

        # 3-4. Run the reference agent twice with the no-op runner.
        state_dir = Path(tempfile.mkdtemp(prefix="induhub-edge-smoke-"))
        agent, client, runner, events = build_agent(
            api_url, code, str(token), state_dir
        )
        for index in range(TICKS):
            agent.tick()
            print(
                f"      tick {index + 1}/{TICKS}: "
                f"runner 调用 {len(runner.calls)} 次, 警告 {len(events)} 条"
            )

        # 4. Verify the observable state.
        node_now = api.request("GET", f"edge/nodes/{node_id}")
        if not isinstance(node_now, dict):
            raise SmokeError("读取节点详情失败")
        if node_now.get("status") != "online":
            raise SmokeError(
                f"节点未上线（status={node_now.get('status')!r}），"
                "请检查代理心跳是否成功"
            )

        metrics = list_items(api, f"edge/nodes/{node_id}/metrics?hours=24")
        if not metrics:
            raise SmokeError("节点没有心跳指标，代理心跳未写入 edge_metric")

        desired = client.desired_state()
        if int(desired.get("revision", -1)) != revision:
            raise SmokeError(
                f"期望状态修订不匹配：分配响应 #{revision}，"
                f"代理读取 #{desired.get('revision')}"
            )
        instances = desired.get("instances")
        if not isinstance(instances, list) or not any(
            item.get("instance_id") == instance_id
            for item in instances
            if isinstance(item, dict)
        ):
            raise SmokeError("期望状态中没有刚分配的驱动实例")

        task = find_install_task(api, node_id, instance_id)
        if task is None:
            raise SmokeError("分配实例后没有找到 install 任务")
        if task.get("status") != "succeeded":
            raise SmokeError(
                f"install 任务未成功（status={task.get('status')!r}, "
                f"error={task.get('error')!r}）"
            )

        print(
            "[4/5] 校验通过: 节点在线, 指标存在, 期望状态匹配, "
            f"install 任务 #{task.get('id')} succeeded"
        )
        print(
            f"PASS edge smoke: node={code} (id={node_id}), "
            f"instance={instance.get('name')} (id={instance_id}), "
            f"revision={revision}, metrics={len(metrics)}, status=online"
        )
        return 0
    finally:
        if node_id is not None:
            print("[5/5] 清理冒烟数据…")
            try:
                cleanup(api, node_id, instance_id, instance_created)
            except Exception as exc:  # noqa: BLE001 - cleanup must not mask the result
                print(f"      警告: 清理失败: {exc}", file=sys.stderr)
        if client is not None:
            client.close()


def main() -> int:
    try:
        return run()
    except SmokeError as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001 - a smoke must fail, not traceback
        print(f"FAIL: 未预期错误: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
