"""Golden parity fixtures for the five packaged driver flows.

These fixtures are the baseline a future Python Collector Runtime must match:
same protocol address mapping, scan cycle/mode, security/quality-relevant fields
and publish/health wiring. Update them only with a deliberate behavior change:

    UPDATE_DRIVER_PARITY=1 pytest tests/test_driver_parity.py
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from induhub.modules.driver import flow_builder

FIXTURES = Path(__file__).parent / "fixtures" / "driver_parity"
BROKER = "induhub-mosquitto"

PROTOCOLS = {
    "s7": {
        "config": {"ip_address": "192.0.2.10", "rack_number": 0, "slot_number": 1},
        "tags": [
            ("T01", "DB1.DBD0", "real", 1000, "cyclic"),
            ("T02", "DB1.DBW4", "int16", 5000, "cyclic"),
        ],
    },
    "modbus-tcp": {
        "config": {"host": "192.0.2.11", "port": 502, "unit_id": 7},
        "tags": [
            ("T01", "HR:0", "uint16", 1000, "cyclic"),
            ("T02", "HR:1", "int16", 2000, "cyclic"),
        ],
    },
    "opcua": {
        "config": {"endpoint": "opc.tcp://192.0.2.12:4840"},
        "tags": [
            ("T01", "ns=2;s=Demo.Temperature", "float", 1000, "cyclic"),
            ("T02", "ns=2;s=Demo.Pressure", "float", 2000, "cyclic"),
        ],
    },
    "http": {
        "config": {"url": "http://192.0.2.13/data"},
        "tags": [
            ("T01", "temperature", "float", 5000, "cyclic"),
            ("T02", "pressure", "float", 5000, "cyclic"),
        ],
    },
    "mqtt": {
        "config": {"broker": "192.0.2.14", "port": 1883, "topic": "plant/a"},
        "tags": [
            ("T01", "temperature", "float", 5000, "cyclic"),
            ("T02", "pressure", "float", 5000, "cyclic"),
        ],
    },
}

SNAPSHOT_KEYS = (
    "type",
    "name",
    "label",
    "address",
    "port",
    "rack",
    "slot",
    "cycletime",
    "vartable",
    "mode",
    "diff",
    "rate",
    "rateUnit",
    "dataType",
    "adr",
    "quantity",
    "endpoint",
    "secpol",
    "secmode",
    "securitymode",
    "securitypolicy",
    "action",
    "deadbandvalue",
    "url",
    "method",
    "topic",
    "qos",
    "broker",
    "repeat",
)


def _instance(protocol: str) -> SimpleNamespace:
    return SimpleNamespace(
        id=11,
        tenant_id=1,
        driver_id=1,
        name=f"parity-{protocol}",
        device_code=f"PARITY-{protocol.upper()}",
        config=PROTOCOLS[protocol]["config"],
    )


def _tags(protocol: str) -> list[SimpleNamespace]:
    return [
        SimpleNamespace(
            id=index + 1,
            tenant_id=1,
            driver_instance_id=11,
            name=name,
            address=address,
            data_type=data_type,
            cycle_ms=cycle,
            acquisition_mode=mode,
            access="read",
            point_code=name,
            scale=1.0,
            offset=0.0,
            enabled=True,
        )
        for index, (name, address, data_type, cycle, mode) in enumerate(
            PROTOCOLS[protocol]["tags"]
        )
    ]


def _snapshot(protocol: str) -> dict:
    nodes = flow_builder.BUILDERS[protocol](
        _instance(protocol), _tags(protocol), BROKER
    )
    summarized = []
    for node in nodes:
        row = {
            key: node[key]
            for key in SNAPSHOT_KEYS
            if key in node
        }
        row["wires"] = len(node.get("wires", []))
        summarized.append(row)
    return {"protocol": protocol, "nodes": summarized}


@pytest.mark.parametrize("protocol", sorted(PROTOCOLS))
def test_driver_flow_matches_golden_parity(protocol: str) -> None:
    expected_path = FIXTURES / f"{protocol}.json"
    actual = _snapshot(protocol)
    if os.environ.get("UPDATE_DRIVER_PARITY") == "1":
        FIXTURES.mkdir(parents=True, exist_ok=True)
        expected_path.write_text(
            json.dumps(actual, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    expected = json.loads(expected_path.read_text(encoding="utf-8"))
    assert actual == expected, (
        f"driver parity changed for {protocol}; "
        "update fixtures deliberately if this is intended"
    )
