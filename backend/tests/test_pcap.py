"""Modbus TCP pcap reconstruction."""

from __future__ import annotations

import struct
from datetime import UTC, datetime
from types import SimpleNamespace

from induhub.modules.driver.pcap import build_pcap


def _event(direction: str, hex_value: str, second: int):
    return SimpleNamespace(
        direction=direction,
        payload={"protocol": "modbus-tcp", "hex": hex_value},
        created_at=datetime(2026, 12, 3, 10, 0, second, tzinfo=UTC),
    )


def test_pcap_contains_modbus_packets_in_direction():
    request = "00 01 00 00 00 06 01 03 00 00 00 01"
    response = "00 01 00 00 00 05 01 03 02 00 2A"
    content = build_pcap(
        [
            _event("down", request, 0),
            _event("up", response, 1),
            _event("up", "not-hex", 2),
        ],
        local_ip="192.0.2.10",
        local_port=40000,
        remote_ip="192.0.2.20",
        remote_port=502,
    )
    magic, version_major, version_minor, _, _, _, network = struct.unpack(
        "<IHHIIII", content[:24]
    )
    assert magic == 0xA1B2C3D4
    assert (version_major, version_minor, network) == (2, 4, 1)

    offset = 24
    packets = []
    while offset < len(content):
        seconds, micros, incl_len, _orig_len = struct.unpack(
            "<IIII", content[offset : offset + 16]
        )
        frame = content[offset + 16 : offset + 16 + incl_len]
        packets.append((seconds, micros, frame))
        offset += 16 + incl_len
    assert len(packets) == 2
    first, second = packets[0][2], packets[1][2]
    assert first[12:14] == b"\x08\x00"
    assert first[23] == 6
    assert struct.unpack(">H", first[34:36])[0] == 40000
    assert struct.unpack(">H", first[36:38])[0] == 502
    assert bytes.fromhex(request.replace(" ", "")) in first
    assert struct.unpack(">H", second[34:36])[0] == 502
    assert struct.unpack(">H", second[36:38])[0] == 40000
    assert bytes.fromhex(response.replace(" ", "")) in second
