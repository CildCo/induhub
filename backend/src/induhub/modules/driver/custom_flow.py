"""Default Node-RED flow for custom drivers.

The skeleton keeps platform-owned input/output nodes around one user-authored
protocol function. Users may edit the flow, but deployment rejects it when the
required contract nodes are missing.
"""

# ruff: noqa: RUF001 — contract node names and hints use Chinese punctuation.

from __future__ import annotations

import json

from induhub.core.errors import AppError
from induhub.modules.driver.flow_builder import stable_id

INTERNAL_BROKER_ID = "675a300c5387ef38"
ACTIVE_GUARD = 'if (flow.get("induhub_active") !== true) return null;'
REQUIRED_NODES = (
    ("InduHub 配置请求", "function"),
    ("InduHub 配置", "function"),
    ("协议读取逻辑", "function"),
    ("InduHub 读数输出", "function"),
    ("InduHub 读数发布", "induhub-out"),
    ("InduHub 健康输出", "function"),
    ("InduHub 健康发布", "induhub-out"),
    ("InduHub 写入订阅", "mqtt in"),
    ("InduHub 写入输入", "function"),
    ("InduHub 写入结果", "function"),
    ("InduHub 写入结果发布", "mqtt out"),
)


def validate_flow(flow: list) -> None:
    if not isinstance(flow, list) or not flow:
        raise AppError(
            "VALID_CUSTOM_FLOW", "流程必须是非空节点数组", status_code=422
        )
    tabs = [node for node in flow if isinstance(node, dict) and node.get("type") == "tab"]
    if not tabs:
        raise AppError(
            "VALID_CUSTOM_FLOW", "流程必须包含至少一个页签", status_code=422
        )
    nodes = {
        (node.get("name"), node.get("type"))
        for node in flow
        if isinstance(node, dict)
    }
    missing = [name for name, node_type in REQUIRED_NODES if (name, node_type) not in nodes]
    if missing:
        raise AppError(
            "VALID_CUSTOM_FLOW",
            f"流程缺少平台契约节点: {', '.join(missing)}",
            status_code=422,
            details={"missing": missing},
        )


def _function(node_id: str, tab: str, name: str, code: str, x: int, y: int) -> dict:
    return {
        "id": node_id,
        "type": "function",
        "z": tab,
        "name": name,
        "func": code,
        "outputs": 1,
        "timeout": "",
        "noerr": 0,
        "initialize": "",
        "finalize": "",
        "libs": [],
        "x": x,
        "y": y,
        "wires": [[]],
    }


def _inject(node_id: str, tab: str, name: str, repeat: int, x: int, y: int, target: str) -> dict:
    return {
        "id": node_id,
        "type": "inject",
        "z": tab,
        "name": name,
        "props": [{"p": "payload"}],
        "repeat": str(max(1, repeat)),
        "crontab": "",
        "once": True,
        "onceDelay": 0.5,
        "topic": "",
        "payload": "",
        "payloadType": "date",
        "x": x,
        "y": y,
        "wires": [[target]],
    }


def _mqtt_out(node_id: str, tab: str, name: str, topic: str, x: int, y: int) -> dict:
    return {
        "id": node_id,
        "type": "mqtt out",
        "z": tab,
        "name": name,
        "topic": topic,
        "qos": "1",
        "retain": "false",
        "respTopic": "",
        "contentType": "",
        "userProps": "",
        "correl": "",
        "expiry": "",
        "broker": INTERNAL_BROKER_ID,
        "x": x,
        "y": y,
        "wires": [],
    }


def _mqtt_in(node_id: str, tab: str, name: str, topic: str, x: int, y: int, target: str) -> dict:
    return {
        "id": node_id,
        "type": "mqtt in",
        "z": tab,
        "name": name,
        "topic": topic,
        "qos": "1",
        "datatype": "auto",
        "broker": INTERNAL_BROKER_ID,
        "nl": False,
        "rap": True,
        "rh": 0,
        "inputs": 0,
        "x": x,
        "y": y,
        "wires": [[target]],
    }


def _induhub_out(
    node_id: str, tab: str, name: str, kind: str, instance_id: int, x: int, y: int
) -> dict:
    return {
        "id": node_id,
        "type": "induhub-out",
        "z": tab,
        "name": name,
        "kind": kind,
        "instance": str(instance_id),
        "x": x,
        "y": y,
        "wires": [],
    }


def build_template(instance, tags, interval: int = 5) -> list[dict]:
    tab = stable_id(instance.id, "custom-tab")
    ids = {
        key: stable_id(instance.id, f"custom-{key}")
        for key in (
            "config-inject",
            "config-request",
            "config-http",
            "config-map",
            "poll-inject",
            "poll",
            "readings",
            "readings-out",
            "health-inject",
            "health",
            "health-out",
            "write-in",
            "write-filter",
            "write",
            "write-result",
            "write-out",
            "trace",
            "trace-out",
        )
    }
    tenant_id = int(instance.tenant_id)
    instance_id = int(instance.id)
    device_code = json.dumps(instance.device_code or "", ensure_ascii=False)
    config_request = _function(
        ids["config-request"],
        tab,
        "InduHub 配置请求",
        f"""let base = (env.get("INDUHUB_API_URL") || "").replace(/\\/$/, "");
if (!base.endsWith("/api/v1")) base += "/api/v1";
msg.method = "GET";
msg.url = base + "/internal/custom-driver-config?instance_id={instance_id}";
msg.headers = {{
  "X-Collector-Token": env.get("INDUHUB_COLLECTOR_TOKEN") || "",
  "X-Collector-Owner": env.get("INDUHUB_COLLECTOR_OWNER") || env.get("HOSTNAME") || ""
}};
return msg;""",
        220,
        80,
    )
    config_http = {
        "id": ids["config-http"],
        "type": "http request",
        "z": tab,
        "name": "读取配置",
        "method": "use",
        "ret": "obj",
        "paytoqs": "ignore",
        "url": "",
        "tls": "",
        "persist": False,
        "proxy": "",
        "insecureHTTPParser": False,
        "authType": "",
        "senderr": True,
        "headers": [],
        "x": 430,
        "y": 80,
        "wires": [[ids["config-map"]]],
    }
    config_map = _function(
        ids["config-map"],
        tab,
        "InduHub 配置",
        f"""if (msg.statusCode === 409) {{
  flow.set("induhub_active", false);
  return null;
}}
if (msg.statusCode && msg.statusCode >= 400) {{
  flow.set("induhub_active", false);
  return null;
}}
const data = msg.payload || {{}};
if (!data || typeof data !== "object" || !data.instance) return null;
const meta = data.instance;
meta.id = meta.id || {instance_id};
meta.tenant_id = meta.tenant_id || {tenant_id};
meta.device_code = meta.device_code || {device_code};
flow.set("induhub_config", meta);
flow.set("induhub_tags", data.tags || []);
flow.set("induhub_active", true);
msg.induhub = {{instance: meta, tags: data.tags || []}};
return msg;""",
        650,
        80,
    )
    poll = _function(
        ids["poll"],
        tab,
        "协议读取逻辑",
        """// 在这里实现协议读取。
// 返回数组，元素形如 {point_code, value, ts?, quality?}。
// 可读取 flow.get("induhub_tags") 获取当前标签与地址。
msg.payload = [];
return msg;""",
        430,
        220,
    )
    readings = _function(
        ids["readings"],
        tab,
        "InduHub 读数输出",
        f"""{ACTIVE_GUARD}
const meta = flow.get("induhub_config") || {{}};
const items = Array.isArray(msg.payload) ? msg.payload : (msg.payload ? [msg.payload] : []);
const readings = items
  .filter((item) => item && item.point_code !== undefined)
  .map((item) => ({{
    point_code: String(item.point_code),
    value: item.value,
    ts: item.ts || new Date().toISOString(),
    quality: item.quality || "GOOD",
  }}));
if (!readings.length) return null;
msg.payload = {{
  tenant_id: meta.tenant_id || {tenant_id},
  driver_instance_id: meta.id || {instance_id},
  device_code: meta.device_code || {device_code},
  batch_id: "custom-" + Date.now() + "-" + Math.random().toString(16).slice(2),
  readings: readings,
}};
return msg;""",
        650,
        220,
    )
    health = _function(
        ids["health"],
        tab,
        "InduHub 健康输出",
        f"""{ACTIVE_GUARD}
const meta = flow.get("induhub_config") || {{}};
msg.payload = {{
  driver_instance_id: meta.id || {instance_id},
  status: msg.status || "connected",
  last_error: msg.last_error || null,
  metrics: msg.metrics || {{}},
}};
return msg;""",
        430,
        500,
    )
    write_filter = _function(
        ids["write-filter"],
        tab,
        "InduHub 写入输入",
        f"""{ACTIVE_GUARD}
let data = msg.payload;
if (typeof data === "string") {{
  try {{ data = JSON.parse(data); }} catch (err) {{ return null; }}
}}
if (!data || data.driver_instance_id !== {instance_id}) return null;
msg.write = data;
msg.induhub = {{
  instance: flow.get("induhub_config") || {{}},
  tags: flow.get("induhub_tags") || [],
}};
return msg;""",
        220,
        680,
    )
    write = _function(
        ids["write"],
        tab,
        "协议写入逻辑",
        """// 在这里实现协议写入。
// 返回 {write_id, status: "verified"|"failed"|"unknown", readback, error}。
msg.payload = {
  write_id: (msg.write || {}).write_id,
  status: "failed",
  readback: null,
  error: "协议写入尚未实现",
};
return msg;""",
        430,
        680,
    )
    write_result = _function(
        ids["write-result"],
        tab,
        "InduHub 写入结果",
        f"""const meta = flow.get("induhub_config") || {{}};
const out = msg.payload || {{}};
msg.topic = "iot.internal.write-result";
msg.payload = {{
  write_id: out.write_id,
  tenant_id: meta.tenant_id || {tenant_id},
  driver_instance_id: meta.id || {instance_id},
  status: out.status || "failed",
  readback: out.readback === undefined ? null : out.readback,
  error: out.error || null,
}};
return msg;""",
        650,
        680,
    )
    trace = _function(
        ids["trace"],
        tab,
        "InduHub Trace 输出",
        f"""{ACTIVE_GUARD}
const meta = flow.get("induhub_config") || {{}};
msg.topic = "iot.internal.trace";
msg.payload = {{
  tenant_id: meta.tenant_id || {tenant_id},
  driver_instance_id: meta.id || {instance_id},
  direction: msg.direction || "up",
  kind: msg.kind || "raw",
  payload: msg.trace || {{}},
}};
return msg;""",
        430,
        860,
    )
    nodes = [
        {"id": tab, "type": "tab", "label": instance.name, "disabled": False, "info": ""},
        _inject(ids["config-inject"], tab, "配置刷新", 30, 80, 80, ids["config-request"]),
        config_request,
        config_http,
        config_map,
        _inject(ids["poll-inject"], tab, "读取触发", interval, 80, 220, ids["poll"]),
        poll,
        readings,
        _induhub_out(
            ids["readings-out"],
            tab,
            "InduHub 读数发布",
            "readings",
            instance_id,
            860,
            220,
        ),
        _inject(ids["health-inject"], tab, "健康触发", 30, 80, 500, ids["health"]),
        health,
        _induhub_out(
            ids["health-out"],
            tab,
            "InduHub 健康发布",
            "health",
            instance_id,
            650,
            500,
        ),
        _mqtt_in(
            ids["write-in"],
            tab,
            "InduHub 写入订阅",
            "iot.internal.write",
            80,
            680,
            ids["write-filter"],
        ),
        write_filter,
        write,
        write_result,
        _mqtt_out(
            ids["write-out"],
            tab,
            "InduHub 写入结果发布",
            "iot.internal.write-result",
            860,
            680,
        ),
        trace,
        _mqtt_out(
            ids["trace-out"],
            tab,
            "InduHub Trace 发布",
            "iot.internal.trace",
            650,
            860,
        ),
    ]
    # Wire the output functions to their mqtt out nodes.
    by_name = {node["name"]: node for node in nodes if node.get("name")}
    by_name["InduHub 读数输出"]["wires"] = [[ids["readings-out"]]]
    by_name["InduHub 健康输出"]["wires"] = [[ids["health-out"]]]
    by_name["InduHub 写入结果"]["wires"] = [[ids["write-out"]]]
    by_name["InduHub Trace 输出"]["wires"] = [[ids["trace-out"]]]
    by_name["InduHub 配置"]["wires"] = [[ids["poll"]]]
    by_name["InduHub 配置请求"]["wires"] = [[ids["config-http"]]]
    by_name["InduHub 写入订阅"]["wires"] = [[ids["write-filter"]]]
    by_name["InduHub 写入输入"]["wires"] = [[ids["write"]]]
    by_name["协议写入逻辑"]["wires"] = [[ids["write-result"]]]
    by_name["协议读取逻辑"]["wires"] = [[ids["readings"]]]
    return nodes


_OWNED_NODES = frozenset(
    {
        "InduHub 配置请求",
        "InduHub 配置",
        "InduHub 读数输出",
        "InduHub 读数发布",
        "InduHub 健康输出",
        "InduHub 健康发布",
        "InduHub 写入订阅",
        "InduHub 写入输入",
        "InduHub 写入结果",
        "InduHub 写入结果发布",
        "InduHub Trace 输出",
        "InduHub Trace 发布",
    }
)


def _poll_interval(flow: list) -> int:
    for node in flow:
        if (
            isinstance(node, dict)
            and node.get("name") == "读取触发"
            and node.get("type") == "inject"
        ):
            try:
                value = int(node.get("repeat") or 0)
            except (TypeError, ValueError):
                continue
            if value > 0:
                return value
    return 5


def refresh_platform_nodes(instance, tags, flow: list, interval: int | None = None) -> list:
    """Replace platform-owned contract nodes with the current template.

    User-authored protocol functions are left untouched. Old flows pick up the
    lease guard, the spool output nodes and the write gate at deploy time
    without a manual template reset.
    """
    if not isinstance(flow, list):
        return []
    template = build_template(instance, tags, interval or _poll_interval(flow))
    sources = {
        node.get("name"): node
        for node in template
        if isinstance(node, dict) and node.get("name")
    }
    refreshed = []
    for node in flow:
        if not isinstance(node, dict):
            refreshed.append(node)
            continue
        name = node.get("name")
        source = sources.get(name)
        if source is None or name not in _OWNED_NODES:
            refreshed.append(node)
            continue
        updated = dict(source)
        for key in ("id", "z", "x", "y", "wires"):
            if key in node:
                updated[key] = node[key]
        refreshed.append(updated)
    return refreshed
