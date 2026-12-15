"""Built-in certified collector manifests (P4)."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from induhub.modules.driver.models import Driver

BUILTINS = [
    {
        "code": "s7",
        "name": "Siemens S7",
        "version": "1.0.0",
        "protocol": "s7",
        "config_schema": {
            "type": "object",
            "required": ["ip_address", "device_code"],
            "properties": {
                "ip_address": {"type": "string"},
                "rack_number": {"type": "integer", "default": 0},
                "slot_number": {"type": "integer", "default": 1},
                "plc_type": {"type": "string", "default": "1200/1500"},
                "device_code": {"type": "string"},
            },
        },
        "capabilities": ["poll", "read", "write"],
        "resources": {"cpu": "100m", "memory": "128Mi"},
    },
    {
        "code": "modbus-tcp",
        "name": "Modbus TCP",
        "version": "1.0.0",
        "protocol": "modbus-tcp",
        "config_schema": {
            "type": "object",
            "required": ["host", "device_code"],
            "properties": {
                "host": {"type": "string"},
                "port": {"type": "integer", "default": 502},
                "unit_id": {"type": "integer", "default": 1},
                "interval": {"type": "integer", "default": 60},
                "device_code": {"type": "string"},
            },
        },
        "capabilities": ["poll", "read", "write"],
        "resources": {"cpu": "100m", "memory": "128Mi"},
    },
    {
        "code": "opcua",
        "name": "OPC UA",
        "version": "1.0.0",
        "protocol": "opcua",
        "config_schema": {
            "type": "object",
            "required": ["endpoint", "device_code"],
            "properties": {
                "endpoint": {"type": "string"},
                "interval": {"type": "integer", "default": 60},
                "username": {"type": "string"},
                "password": {"type": "string"},
                "security_policy": {
                    "type": "string",
                    "default": "None",
                },
                "security_mode": {
                    "type": "string",
                    "default": "None",
                },
                "certificate": {"type": "string"},
                "private_key": {"type": "string"},
                "timeout": {"type": "number", "default": 10},
                "device_code": {"type": "string"},
            },
        },
        "capabilities": ["poll", "read", "write", "subscribe"],
        "resources": {"cpu": "100m", "memory": "128Mi"},
    },
    {
        "code": "http-pull",
        "name": "HTTP Pull",
        "version": "1.0.0",
        "protocol": "http",
        "config_schema": {
            "type": "object",
            "required": ["url", "device_code"],
            "properties": {
                "url": {"type": "string"},
                "interval": {"type": "integer", "default": 60},
                "device_code": {"type": "string"},
            },
        },
        "capabilities": ["poll", "read"],
        "resources": {"cpu": "100m", "memory": "128Mi"},
    },
    {
        "code": "mqtt-bridge",
        "name": "MQTT Bridge",
        "version": "1.0.0",
        "protocol": "mqtt",
        "config_schema": {
            "type": "object",
            "required": ["broker", "topic", "device_code"],
            "properties": {
                "broker": {"type": "string"},
                "port": {"type": "integer", "default": 1883},
                "topic": {"type": "string"},
                "username": {"type": "string"},
                "password": {"type": "string"},
                "tls": {"type": "boolean", "default": False},
                "ca_cert": {"type": "string"},
                "client_cert": {"type": "string"},
                "client_key": {"type": "string"},
                "tls_insecure": {"type": "boolean", "default": False},
                "device_code": {"type": "string"},
            },
        },
        "capabilities": ["subscribe", "read"],
        "resources": {"cpu": "100m", "memory": "128Mi"},
    },
    {
        "code": "bacnet",
        "name": "BACnet/IP",
        "version": "1.0.0",
        "protocol": "bacnet",
        "config_schema": {
            "type": "object",
            "required": ["host", "device_code"],
            "properties": {
                "host": {"type": "string"},
                "port": {"type": "integer", "default": 47808},
                "local_address": {"type": "string", "default": "0.0.0.0"},
                "local_port": {"type": "integer", "default": 0},
                "timeout": {"type": "number", "default": 5},
                "device_code": {"type": "string"},
            },
        },
        "capabilities": ["poll", "read"],
        "resources": {"cpu": "100m", "memory": "128Mi"},
    },
    {
        "code": "iec104",
        "name": "IEC 60870-5-104",
        "version": "1.0.0",
        "protocol": "iec104",
        "config_schema": {
            "type": "object",
            "required": ["host", "device_code"],
            "properties": {
                "host": {"type": "string"},
                "port": {"type": "integer", "default": 2404},
                "common_address": {"type": "integer", "default": 1},
                "timeout": {"type": "number", "default": 10},
                "device_code": {"type": "string"},
            },
        },
        "capabilities": ["poll", "read"],
        "resources": {"cpu": "100m", "memory": "128Mi"},
    },
    {
        "code": "snmp",
        "name": "SNMP",
        "version": "1.0.0",
        "protocol": "snmp",
        "config_schema": {
            "type": "object",
            "required": ["host", "device_code"],
            "properties": {
                "host": {"type": "string"},
                "port": {"type": "integer", "default": 161},
                "version": {"type": "string", "default": "v2c"},
                "community": {"type": "string", "default": "public"},
                "username": {"type": "string"},
                "auth_key": {"type": "string"},
                "priv_key": {"type": "string"},
                "auth_protocol": {"type": "string", "default": "SHA"},
                "priv_protocol": {"type": "string", "default": "AES"},
                "timeout": {"type": "number", "default": 3},
                "device_code": {"type": "string"},
            },
        },
        "capabilities": ["poll", "read"],
        "resources": {"cpu": "100m", "memory": "128Mi"},
    },
    {
        "code": "ethernet-ip",
        "name": "EtherNet/IP",
        "version": "1.0.0",
        "protocol": "ethernet-ip",
        "config_schema": {
            "type": "object",
            "required": ["host", "device_code"],
            "properties": {
                "host": {"type": "string"},
                "port": {"type": "integer", "default": 44818},
                "slot": {"type": "integer", "default": 0},
                "timeout": {"type": "number", "default": 5},
                "device_code": {"type": "string"},
            },
        },
        "capabilities": ["poll", "read", "write"],
        "resources": {"cpu": "100m", "memory": "128Mi"},
    },
    {
        "code": "mitsubishi-modbus",
        "name": "三菱 Modbus TCP",
        "version": "1.0.0",
        "protocol": "mitsubishi-modbus",
        "config_schema": {
            "type": "object",
            "required": ["host", "device_code"],
            "properties": {
                "host": {"type": "string"},
                "port": {"type": "integer", "default": 502},
                "unit_id": {"type": "integer", "default": 1},
                "device_code": {"type": "string"},
            },
        },
        "capabilities": ["poll", "read", "write"],
        "resources": {"cpu": "100m", "memory": "128Mi"},
    },
    {
        "code": "omron-modbus",
        "name": "欧姆龙 Modbus TCP",
        "version": "1.0.0",
        "protocol": "omron-modbus",
        "config_schema": {
            "type": "object",
            "required": ["host", "device_code"],
            "properties": {
                "host": {"type": "string"},
                "port": {"type": "integer", "default": 502},
                "unit_id": {"type": "integer", "default": 1},
                "device_code": {"type": "string"},
            },
        },
        "capabilities": ["poll", "read", "write"],
        "resources": {"cpu": "100m", "memory": "128Mi"},
    },
    {
        "code": "delta-modbus",
        "name": "台达 Modbus TCP",
        "version": "1.0.0",
        "protocol": "delta-modbus",
        "config_schema": {
            "type": "object",
            "required": ["host", "device_code"],
            "properties": {
                "host": {"type": "string"},
                "port": {"type": "integer", "default": 502},
                "unit_id": {"type": "integer", "default": 1},
                "device_code": {"type": "string"},
            },
        },
        "capabilities": ["poll", "read", "write"],
        "resources": {"cpu": "100m", "memory": "128Mi"},
    },
    {
        "code": "custom-node-red",
        "name": "自定义 Node-RED 驱动",
        "version": "1.0.0",
        "protocol": "custom",
        "config_schema": {
            "type": "object",
            "required": ["device_code"],
            "properties": {
                "device_code": {"type": "string"},
                "interval": {"type": "integer", "default": 5},
                "config": {"type": "object"},
            },
        },
        "capabilities": ["read", "write", "custom"],
        "resources": {"cpu": "100m", "memory": "128Mi"},
    },
]


def ensure_builtins(db: Session, tenant_id: int) -> list[Driver]:
    result: list[Driver] = []
    for manifest in BUILTINS:
        driver = db.scalar(
            select(Driver).where(
                Driver.tenant_id == tenant_id,
                Driver.code == manifest["code"],
                Driver.version == manifest["version"],
            )
        )
        if driver is None:
            driver = Driver(
                tenant_id=tenant_id,
                code=manifest["code"],
                name=manifest["name"],
                version=manifest["version"],
                protocol=manifest["protocol"],
                manifest=manifest,
                checksum="builtin",
                status="active",
            )
            db.add(driver)
            db.flush()
        else:
            driver.name = manifest["name"]
            driver.protocol = manifest["protocol"]
            driver.manifest = manifest
            driver.checksum = "builtin"
        result.append(driver)
    db.commit()
    return result
