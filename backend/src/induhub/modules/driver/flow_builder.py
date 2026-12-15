"""Node-RED flow generation for certified collectors (P4).

Flows are generated on the platform and pulled by the headless driver host.
Only certified protocols are generated here; user-supplied flows are a later
stage and never run in this process.
"""

# ruff: noqa: E501, RUF001 — Chinese messages and generated JS strings.

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from induhub.modules.driver.models import DriverInstance, DriverTag

HEX16 = re.compile(r"^[0-9a-f]{16}$")

DATA_TYPES = {
    "bool",
    "byte",
    "int",
    "dint",
    "word",
    "dword",
    "real",
    "string",
    "uint16",
    "int16",
    "uint32",
    "int32",
    "float32",
    "float64",
}

ACQUISITION_MODES = {"cyclic", "on_change", "cyclic_on_change", "subscribe"}
ACCESS_MODES = {"read", "readwrite", "write"}


def stable_id(*parts: Any) -> str:
    digest = hashlib.sha1(":".join(str(part) for part in parts).encode()).hexdigest()
    return digest[:16]


def normalize_data_type(value: str) -> str:
    return (value or "").strip().lower()


def convert_s7_address(address: str, data_type: str) -> str:
    """Translate a Siemens-style address to the Node-RED S7 node syntax.

    Already-converted Node-RED addresses (containing a comma, or plain M/I/Q
    bit addresses) are returned unchanged.
    """
    raw = (address or "").strip().upper().replace(" ", "")
    if not raw:
        raise ValueError("地址不能为空")
    dtype = normalize_data_type(data_type)
    if dtype not in DATA_TYPES:
        raise ValueError(f"不支持的数据类型：{data_type}")
    if "," in raw or (raw.startswith("DB") and "," in raw):
        return raw

    m = re.match(r"^DB(\d+)\.(DBX|DBB|DBW|DBD)(\d+)(?:\.(\d+))?$", raw)
    if m:
        db, kind, byte, bit = m.group(1), m.group(2), int(m.group(3)), m.group(4)
        if kind == "DBX":
            if dtype != "bool":
                raise ValueError("DBX 地址的数据类型必须是 bool")
            if bit is None:
                raise ValueError("DBX 地址必须包含位号，例如 DB1.DBX0.0")
            return f"DB{db},X{byte}.{bit}"
        if kind == "DBB":
            return f"DB{db},B{byte}"
        if kind == "DBW":
            suffix = "I" if dtype == "int" else "WORD"
            return f"DB{db},{suffix}{byte}"
        suffix = {"real": "REAL", "dint": "DI", "dword": "DWORD"}.get(dtype)
        if suffix is None:
            raise ValueError("DBD 地址的数据类型必须是 real、dint 或 dword")
        return f"DB{db},{suffix}{byte}"

    m = re.match(r"^([MIQ])(\d+)\.(\d+)$", raw)
    if m:
        if dtype != "bool":
            raise ValueError("位地址的数据类型必须是 bool")
        return f"{m.group(1)}{m.group(2)}.{m.group(3)}"

    m = re.match(r"^([MIQ])([BWD])(\d+)$", raw)
    if m:
        area, size, byte = m.group(1), m.group(2), int(m.group(3))
        if size == "B":
            return f"{area}B{byte}"
        if size == "W":
            suffix = "MI" if dtype == "int" else "MW"
            return f"{suffix}{byte}"
        suffix = {"real": "R", "dint": "DI", "dword": "D"}.get(dtype)
        if suffix is None:
            raise ValueError("MD 地址的数据类型必须是 real、dint 或 dword")
        return f"{area}{suffix}{byte}"

    raise ValueError(
        "地址格式不支持，请使用 DB1.DBX0.0、DB1.DBW2、DB1.DBD4、M0.0、I0.0、Q0.0 等写法"
    )


MODBUS_TYPES = {
    "bool": ("bool", 1),
    "uint16": ("uint16", 1),
    "int16": ("int16", 1),
    "uint32": ("uint32", 2),
    "int32": ("int32", 2),
    "float32": ("float32", 2),
    "float64": ("float64", 4),
}

MODBUS_AREAS = {
    "HR": "HoldingRegister",
    "IR": "InputRegister",
    "C": "Coil",
    "DI": "Input",
}


def parse_modbus_address(address: str, data_type: str) -> tuple[str, int, int, str]:
    """Return (node dataType, offset, quantity, decoded type)."""
    dtype = normalize_data_type(data_type)
    if dtype not in MODBUS_TYPES:
        raise ValueError(f"Modbus 不支持的数据类型：{data_type}")
    decode, quantity = MODBUS_TYPES[dtype]
    raw = (address or "").strip().upper().replace(" ", "")
    if not raw:
        raise ValueError("Modbus 地址不能为空")
    m = re.match(r"^(HR|IR|C|DI):(\d+)$", raw)
    if m:
        area, offset = m.group(1), int(m.group(2))
    elif re.match(r"^\d{5}$", raw):
        value = int(raw)
        if 1 <= value <= 9999:
            area, offset = "C", value - 1
        elif 10001 <= value <= 19999:
            area, offset = "DI", value - 10001
        elif 30001 <= value <= 39999:
            area, offset = "IR", value - 30001
        elif 40001 <= value <= 49999:
            area, offset = "HR", value - 40001
        else:
            raise ValueError("Modbus 五位地址不在支持范围内")
    elif re.match(r"^\d+$", raw):
        area, offset = "HR", int(raw)
    else:
        raise ValueError("Modbus 地址格式应为 HR:0、IR:10、C:0、DI:0 或 40001")
    if offset < 0 or offset > 65535:
        raise ValueError("Modbus 地址超出范围")
    if area in {"C", "DI"} and dtype != "bool":
        raise ValueError("线圈/离散输入的数据类型必须是 bool")
    if area in {"HR", "IR"} and dtype == "bool":
        quantity = 1
    return MODBUS_AREAS[area], offset, quantity, decode


def _modbus_decode_function(
    node_id: str,
    tab: str,
    instance: DriverInstance,
    tag: DriverTag,
    decode: str,
) -> dict:
    code = f"""const raw = Array.isArray(msg.payload) ? msg.payload : [msg.payload];
const dtype = {json.dumps(decode)};
if (raw.length === 0) {{
    throw new Error("Modbus 返回为空");
}}
let value;
if (dtype === "bool") {{
    value = Boolean(raw[0]);
}} else if (dtype === "uint16" || dtype === "int16") {{
    let v = Number(raw[0]) & 0xffff;
    if (dtype === "int16" && v > 0x7fff) v -= 0x10000;
    value = v;
}} else {{
    const count = dtype === "float64" ? 4 : 2;
    if (raw.length < count) {{
        throw new Error("Modbus 寄存器数量不足");
    }}
    const buffer = new ArrayBuffer(8);
    const view = new DataView(buffer);
    for (let i = 0; i < count; i += 1) {{
        view.setUint16(i * 2, Number(raw[i]) & 0xffff);
    }}
    if (dtype === "uint32") value = view.getUint32(0);
    else if (dtype === "int32") value = view.getInt32(0);
    else if (dtype === "float32") value = view.getFloat32(0);
    else value = view.getFloat64(0);
}}
const scaled = value * {float(tag.scale)} + {float(tag.offset)};
flow.set("lastReadingAt", Date.now());
return {{ payload: {{
    tenant_id: {int(instance.tenant_id)},
    driver_instance_id: {int(instance.id)},
    device_code: {json.dumps(instance.device_code or "", ensure_ascii=False)},
    point_code: {json.dumps(tag.point_code, ensure_ascii=False)},
    value: scaled,
    ts: new Date().toISOString(),
    quality: "good"
}} }};"""
    return _function_node(node_id, tab, "Decode Modbus value", code, 560, 120)


def _function_node(
    node_id: str, tab: str, name: str, code: str, x: int, y: int
) -> dict:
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
        "wires": [],
    }


def validate_tag(tag: DriverTag, protocol: str) -> None:
    if not tag.name.strip():
        raise ValueError("标签名不能为空")
    if tag.cycle_ms < 100 or tag.cycle_ms > 3_600_000:
        raise ValueError("采集周期必须在 100 到 3600000 毫秒之间")
    if tag.acquisition_mode not in ACQUISITION_MODES:
        raise ValueError("采集模式不合法")
    if tag.access not in ACCESS_MODES:
        raise ValueError("访问模式必须为 read、readwrite 或 write")
    dtype = normalize_data_type(tag.data_type)
    if dtype not in DATA_TYPES:
        raise ValueError(f"不支持的数据类型：{tag.data_type}")
    if tag.byte_order not in {"big", "little"}:
        raise ValueError("字节序必须是 big 或 little")
    if tag.word_order not in {"big", "little"}:
        raise ValueError("字序必须是 big 或 little")
    if tag.timestamp_source not in {"collector", "source"}:
        raise ValueError("时间戳来源必须是 collector 或 source")
    if tag.deadband is not None and tag.deadband < 0:
        raise ValueError("死区不能为负数")
    if tag.bit is not None:
        if dtype not in {
            "int16",
            "uint16",
            "int32",
            "uint32",
            "int",
            "dint",
            "word",
            "dword",
        }:
            raise ValueError("位提取只支持整数类型")
        if tag.bit < 0 or tag.bit > 31:
            raise ValueError("位序号必须在 0 到 31 之间")
        if tag.access != "read":
            raise ValueError("位提取标签只能只读")
    if protocol == "s7":
        convert_s7_address(tag.address, dtype)
    elif protocol in {
        "modbus-tcp",
        "mitsubishi-modbus",
        "omron-modbus",
        "delta-modbus",
    }:
        parse_modbus_address(tag.address, dtype)
    elif protocol in {
        "opcua",
        "http",
        "mqtt",
        "custom",
        "snmp",
        "ethernet-ip",
        "bacnet",
        "iec104",
    }:
        if not tag.address.strip():
            raise ValueError("地址不能为空")


def _mqtt_out(node_id: str, tab: str, broker: str, name: str, topic: str, x: int, y: int) -> dict:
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
        "broker": broker,
        "x": x,
        "y": y,
        "wires": [],
    }


def _broker_node(broker_id: str) -> dict:
    return {
        "id": broker_id,
        "type": "mqtt-broker",
        "name": "Internal broker",
        "broker": "${INDUHUB_INTERNAL_MQTT_BROKER}",
        "port": "${INDUHUB_INTERNAL_MQTT_PORT}",
        "clientid": "${INDUHUB_INTERNAL_MQTT_CLIENT_ID}",
        "autoConnect": True,
        "usetls": False,
        "protocolVersion": "4",
        "keepalive": "60",
        "cleansession": True,
        "birthTopic": "",
        "birthQos": "0",
        "birthPayload": "",
        "birthMsg": {},
        "closeTopic": "",
        "closeQos": "0",
        "closePayload": "",
        "closeMsg": {},
        "willTopic": "",
        "willQos": "0",
        "willPayload": "",
        "willMsg": {},
        "sessionExpiry": "",
    }


def _map_function(node_id: str, tab: str, instance: DriverInstance, tags: list[DriverTag]) -> dict:
    mapping = {tag.name: tag.point_code for tag in tags}
    device_code = (instance.device_code or "").strip()
    code = f"""const tags = {json.dumps(mapping, ensure_ascii=False)};
const tenantId = {int(instance.tenant_id)};
const instanceId = {int(instance.id)};
const deviceCode = {json.dumps(device_code, ensure_ascii=False)};
if (!msg.payload || typeof msg.payload !== "object") {{
    return null;
}}
const ts = new Date().toISOString();
flow.set("lastReadingAt", Date.now());
const out = [];
for (const name of Object.keys(tags)) {{
    if (!(name in msg.payload)) continue;
    const value = msg.payload[name];
    if (value === null || value === undefined) continue;
    out.push({{ payload: {{
        tenant_id: tenantId,
        driver_instance_id: instanceId,
        device_code: deviceCode,
        point_code: tags[name],
        value: value,
        ts: ts,
        quality: "good"
    }} }});
}}
return out;"""
    return {
        "id": node_id,
        "type": "function",
        "z": tab,
        "name": "Map to internal readings",
        "func": code,
        "outputs": 1,
        "timeout": "",
        "noerr": 0,
        "initialize": "",
        "finalize": "",
        "libs": [],
        "x": 640,
        "y": 120,
        "wires": [],
    }


def _health_nodes(tab: str, instance: DriverInstance, interval_s: int, broker: str, tag_count: int) -> tuple[list[dict], str]:
    inject_id = stable_id(instance.id, "health-inject")
    fn_id = stable_id(instance.id, "health-fn")
    out_id = stable_id(instance.id, "health-out")
    catch_id = stable_id(instance.id, "catch")
    err_id = stable_id(instance.id, "error-fn")
    inject = {
        "id": inject_id,
        "type": "inject",
        "z": tab,
        "name": "Health timer",
        "props": [{"p": "payload"}, {"p": "topic", "vt": "str"}],
        "repeat": str(interval_s),
        "crontab": "",
        "once": True,
        "onceDelay": 0.1,
        "topic": "",
        "payload": "",
        "payloadType": "date",
        "x": 180,
        "y": 260,
        "wires": [[fn_id]],
    }
    fn = {
        "id": fn_id,
        "type": "function",
        "z": tab,
        "name": "Build health",
        "func": f"""const now = Date.now();
let first = Number(flow.get("firstHealthAt"));
if (!first) {{ first = now; flow.set("firstHealthAt", first); }}
const last = Number(flow.get("lastReadingAt")) || 0;
const reference = last || first;
const staleAfter = {interval_s * 2000};
const stale = now - reference > staleAfter;
msg.payload = {{
    driver_instance_id: {int(instance.id)},
    status: stale ? "error" : "connected",
    metrics: {{ interval: {interval_s}, tags: {tag_count} }}
}};
if (stale) msg.payload.last_error = "超过 2 个采集周期未读到数据";
return msg;""",
        "outputs": 1,
        "timeout": "",
        "noerr": 0,
        "initialize": "",
        "finalize": "",
        "libs": [],
        "x": 400,
        "y": 260,
        "wires": [[out_id]],
    }
    catch = {
        "id": catch_id,
        "type": "catch",
        "z": tab,
        "name": "Catch errors",
        "scope": None,
        "uncaught": False,
        "x": 180,
        "y": 360,
        "wires": [[err_id]],
    }
    err_fn = {
        "id": err_id,
        "type": "function",
        "z": tab,
        "name": "Build error health",
        "func": f"""const reason = msg.error && msg.error.message ? String(msg.error.message) : "采集失败";
msg.payload = {{
    driver_instance_id: {int(instance.id)},
    status: "error",
    last_error: reason.slice(0, 512),
    metrics: {{ interval: {interval_s} }}
}};
return msg;""",
        "outputs": 1,
        "timeout": "",
        "noerr": 0,
        "initialize": "",
        "finalize": "",
        "libs": [],
        "x": 400,
        "y": 360,
        "wires": [[out_id]],
    }
    out = _mqtt_out(out_id, tab, broker, "Publish health", "iot.internal.driver-health", 640, 300)
    return [inject, fn, catch, err_fn, out], out_id


def build_s7_flow(instance: DriverInstance, tags: list[DriverTag], broker: str) -> list[dict]:
    tab = stable_id(instance.id, "tab")
    endpoint_id = stable_id(instance.id, "s7-endpoint")
    reader_id = stable_id(instance.id, "s7-read")
    map_id = stable_id(instance.id, "map")
    readings_id = stable_id(instance.id, "readings-out")

    config = instance.config or {}
    address = str(config.get("ip_address") or config.get("host") or "").strip()
    if not address:
        raise ValueError("S7 数据源缺少 IPv4 地址")
    rack = int(config.get("rack_number", 0))
    slot = int(config.get("slot_number", 1))
    cycle = max(100, min(tag.cycle_ms for tag in tags))
    on_change = any(tag.acquisition_mode in {"on_change", "cyclic_on_change"} for tag in tags)

    vartable = [
        {"name": tag.name, "addr": convert_s7_address(tag.address, tag.data_type)}
        for tag in tags
    ]

    endpoint = {
        "id": endpoint_id,
        "type": "s7 endpoint",
        "transport": "iso-on-tcp",
        "address": address,
        "port": "102",
        "rack": str(rack),
        "slot": str(slot),
        "localtsaphi": "01",
        "localtsaplo": "00",
        "remotetsaphi": "01",
        "remotetsaplo": "00",
        "connmode": "rack-slot",
        "cycletime": cycle,
        "timeout": "2000",
        "name": instance.name,
        "vartable": vartable,
    }
    reader = {
        "id": reader_id,
        "type": "s7 in",
        "z": tab,
        "endpoint": endpoint_id,
        "mode": "all",
        "variable": "",
        "diff": bool(on_change),
        "name": "Read tags",
        "x": 400,
        "y": 120,
        "wires": [[map_id]],
    }
    mapper = _map_function(map_id, tab, instance, tags)
    mapper["wires"] = [[readings_id]]
    readings = _mqtt_out(
        readings_id, tab, broker, "Publish readings", "iot.internal.readings", 860, 120
    )
    health, _ = _health_nodes(tab, instance, max(5, cycle // 1000), broker, len(tags))
    return [
        {"id": tab, "type": "tab", "label": instance.name, "disabled": False, "info": ""},
        endpoint,
        reader,
        mapper,
        readings,
        *health,
    ]


def build_modbus_flow(
    instance: DriverInstance, tags: list[DriverTag], broker: str
) -> list[dict]:
    tab = stable_id(instance.id, "tab")
    client_id = stable_id(instance.id, "modbus-client")
    readings_id = stable_id(instance.id, "readings-out")
    config = instance.config or {}
    host = str(config.get("host") or "").strip()
    port = int(config.get("port") or 502)
    unit = str(config.get("unit_id") or 1)
    cycle = max(100, min(tag.cycle_ms for tag in tags))
    client = {
        "id": client_id,
        "type": "modbus-client",
        "name": instance.name,
        "clienttype": "tcp",
        "bufferCommands": True,
        "stateLogEnabled": False,
        "queueLogEnabled": False,
        "failureLogEnabled": True,
        "tcpHost": host,
        "tcpPort": str(port),
        "tcpType": "DEFAULT",
        "serialPort": "/dev/ttyUSB0",
        "serialType": "RTU-BUFFERD",
        "serialBaudrate": "9600",
        "serialDatabits": "8",
        "serialStopbits": "1",
        "serialParity": "none",
        "serialConnectionDelay": "100",
        "serialAsciiResponseStartDelimiter": "0x3A",
        "unit_id": unit,
        "commandDelay": "1",
        "clientTimeout": "1000",
        "reconnectOnTimeout": True,
        "reconnectTimeout": "2000",
        "parallelUnitIdsAllowed": True,
    }
    nodes: list[dict] = [
        {"id": tab, "type": "tab", "label": instance.name, "disabled": False, "info": ""},
        client,
        _mqtt_out(readings_id, tab, broker, "Publish readings", "iot.internal.readings", 880, 120),
    ]
    for index, tag in enumerate(tags, start=1):
        node_type, offset, quantity, decode = parse_modbus_address(
            tag.address, tag.data_type
        )
        read_id = stable_id(instance.id, "modbus-read", index)
        decode_id = stable_id(instance.id, "modbus-decode", index)
        read = {
            "id": read_id,
            "type": "modbus-read",
            "z": tab,
            "name": f"Read {tag.name}",
            "topic": "",
            "showStatusActivities": False,
            "logIOActivities": False,
            "showErrors": True,
            "showWarnings": True,
            "unitid": unit,
            "dataType": node_type,
            "adr": str(offset),
            "quantity": str(quantity),
            "rate": str(tag.cycle_ms),
            "rateUnit": "ms",
            "delayOnStart": True,
            "startDelayTime": "1",
            "server": client_id,
            "useIOFile": False,
            "ioFile": "",
            "useIOForPayload": False,
            "emptyMsgOnFail": False,
            "x": 220,
            "y": 80 + index * 80,
            "wires": [[decode_id], []],
        }
        decoder = _modbus_decode_function(decode_id, tab, instance, tag, decode)
        decoder["wires"] = [[readings_id]]
        nodes.extend([read, decoder])
    health, _ = _health_nodes(tab, instance, max(5, cycle // 1000), broker, len(tags))
    return nodes + health


def _opcua_request_function(
    node_id: str, tab: str, tags: list[DriverTag], cycle: int
) -> dict:
    node_ids = [tag.address for tag in tags]
    code = f"""msg.payload = {json.dumps(node_ids, ensure_ascii=False)};
return msg;"""
    return _function_node(node_id, tab, "Build OPC UA request", code, 220, 120)


def _opcua_map_function(
    node_id: str, tab: str, instance: DriverInstance, tags: list[DriverTag], cycle: int
) -> dict:
    points = [tag.point_code for tag in tags]
    code = f"""const points = {json.dumps(points, ensure_ascii=False)};
const values = Array.isArray(msg.payload) ? msg.payload : [];
if (values.length !== points.length) {{
    throw new Error("OPC UA 返回数量与标签数量不一致");
}}
flow.set("lastReadingAt", Date.now());
const ts = new Date().toISOString();
const out = [];
for (let i = 0; i < points.length; i += 1) {{
    const value = values[i] && values[i].value !== undefined ? values[i].value : values[i];
    out.push({{ payload: {{
        tenant_id: {int(instance.tenant_id)},
        driver_instance_id: {int(instance.id)},
        device_code: {json.dumps(instance.device_code or "", ensure_ascii=False)},
        point_code: points[i],
        value: value,
        ts: ts,
        quality: "good"
    }} }});
}}
return out;"""
    return _function_node(node_id, tab, "Map OPC UA values", code, 560, 120)


def build_opcua_flow(
    instance: DriverInstance, tags: list[DriverTag], broker: str
) -> list[dict]:
    tab = stable_id(instance.id, "tab")
    endpoint_id = stable_id(instance.id, "opcua-endpoint")
    inject_id = stable_id(instance.id, "opcua-inject")
    request_id = stable_id(instance.id, "opcua-request")
    client_id = stable_id(instance.id, "opcua-client")
    map_id = stable_id(instance.id, "opcua-map")
    readings_id = stable_id(instance.id, "readings-out")
    config = instance.config or {}
    endpoint = str(config.get("endpoint") or "").strip()
    cycle = max(100, min(tag.cycle_ms for tag in tags))
    endpoint_node = {
        "id": endpoint_id,
        "type": "OpcUa-Endpoint",
        "name": instance.name,
        "endpoint": endpoint,
        "secpol": "None",
        "secmode": "None",
        "none": True,
        "login": False,
        "usercert": False,
        "usercertificate": "",
        "userprivatekey": "",
    }
    inject = {
        "id": inject_id,
        "type": "inject",
        "z": tab,
        "name": "Poll timer",
        "props": [{"p": "payload"}],
        "repeat": str(max(0.1, cycle / 1000)),
        "crontab": "",
        "once": True,
        "onceDelay": 0.5,
        "topic": "",
        "payload": "",
        "payloadType": "date",
        "x": 120,
        "y": 120,
        "wires": [[request_id]],
    }
    request = _opcua_request_function(request_id, tab, tags, cycle)
    request["wires"] = [[client_id]]
    client = {
        "id": client_id,
        "type": "OpcUa-Client",
        "z": tab,
        "name": "Read OPC UA nodes",
        "endpoint": endpoint_id,
        "action": "readmultiple",
        "deadbandtype": "a",
        "deadbandvalue": 1,
        "time": max(1, cycle // 1000),
        "timeUnit": "s",
        "certificate": "n",
        "localfile": "",
        "localkeyfile": "",
        "securitymode": "None",
        "securitypolicy": "None",
        "useTransport": False,
        "maxChunkCount": 1,
        "maxMessageSize": 8192,
        "receiveBufferSize": 8192,
        "sendBufferSize": 8192,
        "setstatusandtime": False,
        "keepsessionalive": True,
        "applicationName": "",
        "applicationUri": "",
        "x": 380,
        "y": 120,
        "wires": [[], [], [map_id]],
    }
    mapper = _opcua_map_function(map_id, tab, instance, tags, cycle)
    mapper["wires"] = [[readings_id]]
    readings = _mqtt_out(readings_id, tab, broker, "Publish readings", "iot.internal.readings", 860, 120)
    health, _ = _health_nodes(tab, instance, max(5, cycle // 1000), broker, len(tags))
    return [
        {"id": tab, "type": "tab", "label": instance.name, "disabled": False, "info": ""},
        endpoint_node,
        inject,
        request,
        client,
        mapper,
        readings,
        *health,
    ]


def _path_map_function(
    node_id: str,
    tab: str,
    instance: DriverInstance,
    tags: list[DriverTag],
    source: str,
) -> dict:
    paths = {tag.point_code: tag.address for tag in tags}
    code = f"""const paths = {json.dumps(paths, ensure_ascii=False)};
function getPath(obj, path) {{
    return String(path).split(".").reduce(function (current, part) {{
        if (current === null || current === undefined) return undefined;
        return current[part];
    }}, obj);
}}
let data = msg.payload;
if (typeof data === "string") {{
    try {{ data = JSON.parse(data); }} catch (err) {{ throw new Error("载荷不是有效 JSON"); }}
}}
if (!data || typeof data !== "object") {{
    throw new Error("载荷不是对象");
}}
const ts = new Date().toISOString();
const out = [];
for (const point of Object.keys(paths)) {{
    const value = getPath(data, paths[point]);
    if (value === undefined || value === null) continue;
    out.push({{ payload: {{
        tenant_id: {int(instance.tenant_id)},
        driver_instance_id: {int(instance.id)},
        device_code: {json.dumps(instance.device_code or "", ensure_ascii=False)},
        point_code: point,
        value: value,
        ts: ts,
        quality: "good"
    }} }});
}}
if (out.length === 0) {{
    throw new Error("{source} 未匹配到任何标签路径");
}}
flow.set("lastReadingAt", Date.now());
return out;"""
    return _function_node(node_id, tab, f"Map {source} values", code, 560, 120)


def build_http_flow(
    instance: DriverInstance, tags: list[DriverTag], broker: str
) -> list[dict]:
    tab = stable_id(instance.id, "tab")
    inject_id = stable_id(instance.id, "http-inject")
    request_id = stable_id(instance.id, "http-request")
    map_id = stable_id(instance.id, "http-map")
    readings_id = stable_id(instance.id, "readings-out")
    config = instance.config or {}
    url = str(config.get("url") or "").strip()
    cycle = max(1, min(tag.cycle_ms for tag in tags) // 1000)
    inject = {
        "id": inject_id,
        "type": "inject",
        "z": tab,
        "name": "Poll timer",
        "props": [{"p": "payload"}],
        "repeat": str(max(1, cycle)),
        "crontab": "",
        "once": True,
        "onceDelay": 0.5,
        "topic": "",
        "payload": "",
        "payloadType": "date",
        "x": 120,
        "y": 120,
        "wires": [[request_id]],
    }
    request = {
        "id": request_id,
        "type": "http request",
        "z": tab,
        "name": "GET data",
        "method": "GET",
        "ret": "obj",
        "paytoqs": "ignore",
        "url": url,
        "tls": "",
        "persist": False,
        "proxy": "",
        "insecureHTTPParser": False,
        "authType": "",
        "senderr": True,
        "headers": [],
        "x": 340,
        "y": 120,
        "wires": [[map_id]],
    }
    mapper = _path_map_function(map_id, tab, instance, tags, "HTTP")
    mapper["wires"] = [[readings_id]]
    readings = _mqtt_out(readings_id, tab, broker, "Publish readings", "iot.internal.readings", 820, 120)
    health, _ = _health_nodes(tab, instance, max(5, cycle), broker, len(tags))
    return [
        {"id": tab, "type": "tab", "label": instance.name, "disabled": False, "info": ""},
        inject,
        request,
        mapper,
        readings,
        *health,
    ]


def _external_broker(node_id: str, config: dict) -> dict:
    return {
        "id": node_id,
        "type": "mqtt-broker",
        "name": "External broker",
        "broker": str(config.get("broker") or ""),
        "port": str(config.get("port") or 1883),
        "clientid": "",
        "autoConnect": True,
        "usetls": False,
        "protocolVersion": "4",
        "keepalive": "60",
        "cleansession": True,
        "birthTopic": "",
        "birthQos": "0",
        "birthPayload": "",
        "birthMsg": {},
        "closeTopic": "",
        "closeQos": "0",
        "closePayload": "",
        "closeMsg": {},
        "willTopic": "",
        "willQos": "0",
        "willPayload": "",
        "willMsg": {},
        "sessionExpiry": "",
    }


def build_mqtt_flow(
    instance: DriverInstance, tags: list[DriverTag], broker: str
) -> list[dict]:
    tab = stable_id(instance.id, "tab")
    external_id = stable_id(instance.id, "external-broker")
    in_id = stable_id(instance.id, "mqtt-in")
    map_id = stable_id(instance.id, "mqtt-map")
    readings_id = stable_id(instance.id, "readings-out")
    config = instance.config or {}
    topic = str(config.get("topic") or "").strip()
    mqtt_in = {
        "id": in_id,
        "type": "mqtt in",
        "z": tab,
        "name": "External MQTT in",
        "topic": topic,
        "qos": "1",
        "datatype": "auto",
        "broker": external_id,
        "nl": False,
        "rap": True,
        "rh": 0,
        "inputs": 0,
        "x": 160,
        "y": 120,
        "wires": [[map_id]],
    }
    mapper = _path_map_function(map_id, tab, instance, tags, "MQTT")
    mapper["wires"] = [[readings_id]]
    readings = _mqtt_out(readings_id, tab, broker, "Publish readings", "iot.internal.readings", 820, 120)
    health, _ = _health_nodes(tab, instance, 30, broker, len(tags))
    return [
        {"id": tab, "type": "tab", "label": instance.name, "disabled": False, "info": ""},
        _external_broker(external_id, config),
        mqtt_in,
        mapper,
        readings,
        *health,
    ]


BUILDERS = {
    "s7": build_s7_flow,
    "modbus-tcp": build_modbus_flow,
    "opcua": build_opcua_flow,
    "http": build_http_flow,
    "mqtt": build_mqtt_flow,
}


def build_runtime(instances: list[tuple[DriverInstance, list[DriverTag]]]) -> dict:
    """Build a runtime bundle for all active certified instances.

    Returns ``{"revision": str, "flows": [...]}``. The revision changes when
    any instance, tag or config changes.
    """
    broker = stable_id("collector", "broker")
    flows: list[dict] = [_broker_node(broker)]
    snapshot: list[dict] = []
    for instance, tags in sorted(instances, key=lambda item: item[0].id):
        protocol = (instance.driver.protocol if instance.driver else "").lower()
        builder = BUILDERS.get(protocol)
        enabled = [tag for tag in tags if tag.enabled]
        custom_flow = None
        if protocol == "custom" and isinstance(instance.custom_flow, list):
            from induhub.modules.driver.custom_flow import refresh_platform_nodes

            custom_flow = refresh_platform_nodes(instance, tags, instance.custom_flow)
        snapshot.append(
            {
                "id": instance.id,
                "revision": instance.deploy_revision,
                "config": instance.config,
                "device_code": instance.device_code,
                "protocol": protocol,
                "custom_flow": custom_flow,
                "tags": [
                    {
                        "name": tag.name,
                        "address": tag.address,
                        "data_type": tag.data_type,
                        "cycle_ms": tag.cycle_ms,
                        "acquisition_mode": tag.acquisition_mode,
                        "access": tag.access,
                        "point_code": tag.point_code,
                        "scale": tag.scale,
                        "offset": tag.offset,
                        "enabled": tag.enabled,
                    }
                    for tag in tags
                ],
            }
        )
        if custom_flow is not None:
            flows.extend(custom_flow)
            continue
        if builder is None or not enabled:
            continue
        flows.extend(builder(instance, enabled, broker))
    revision = hashlib.sha256(
        json.dumps(snapshot, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()[:12]
    return {"revision": revision, "flows": flows}
