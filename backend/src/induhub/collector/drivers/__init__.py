"""Built-in protocol drivers for the Python collector runtime."""

from __future__ import annotations

from induhub.collector.driver import Driver, DriverError
from induhub.collector.drivers.bacnet import BacnetDriver
from induhub.collector.drivers.ethernet_ip import EtherNetIpDriver
from induhub.collector.drivers.http_pull import HttpPullDriver
from induhub.collector.drivers.iec104 import Iec104Driver
from induhub.collector.drivers.modbus import ModbusTcpDriver
from induhub.collector.drivers.mqtt_bridge import MqttBridgeDriver
from induhub.collector.drivers.opcua import OpcUaDriver
from induhub.collector.drivers.s7 import S7Driver
from induhub.collector.drivers.snmp import SnmpDriver


def create_driver(protocol: str, config: dict, trace_limit: int = 200) -> Driver:
    normalized = (protocol or "").strip().lower()
    if normalized == "modbus-tcp":
        return ModbusTcpDriver(config, trace_limit)
    if normalized == "s7":
        return S7Driver(config, trace_limit)
    if normalized == "opcua":
        return OpcUaDriver(config, trace_limit)
    if normalized in {"http", "http-pull"}:
        return HttpPullDriver(config, trace_limit)
    if normalized in {"mqtt", "mqtt-bridge"}:
        return MqttBridgeDriver(config, trace_limit)
    if normalized == "snmp":
        return SnmpDriver(config, trace_limit)
    if normalized in {"ethernet-ip", "ethernet_ip", "enip"}:
        return EtherNetIpDriver(config, trace_limit)
    if normalized == "bacnet":
        return BacnetDriver(config, trace_limit)
    if normalized in {"iec104", "iec-104", "iec60870"}:
        return Iec104Driver(config, trace_limit)
    if normalized in {"mitsubishi-modbus", "omron-modbus", "delta-modbus"}:
        driver = ModbusTcpDriver(config, trace_limit)
        driver.protocol = normalized
        return driver
    raise DriverError(f"unsupported protocol: {protocol}")


__all__ = [
    "BacnetDriver",
    "Driver",
    "DriverError",
    "EtherNetIpDriver",
    "HttpPullDriver",
    "Iec104Driver",
    "ModbusTcpDriver",
    "MqttBridgeDriver",
    "OpcUaDriver",
    "S7Driver",
    "SnmpDriver",
    "create_driver",
]
