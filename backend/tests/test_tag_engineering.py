"""Tag engineering: byte/word order, bit extraction, deadband and timestamps."""

from __future__ import annotations

from datetime import UTC, datetime

from induhub.collector.drivers.modbus import _decode_value, _encode_value
from induhub.collector.models import QUALITY_GOOD, Reading, TagConfig
from induhub.collector.runtime import CollectorRuntime
from induhub.collector.timeutil import parse_timestamp, payload_timestamp


def _tag(**overrides) -> TagConfig:
    values = {
        "id": 1,
        "name": "T01",
        "address": "HR:0",
        "data_type": "uint32",
        "cycle_ms": 1000,
        "acquisition_mode": "on_change",
        "access": "read",
        "point_code": "T01",
    }
    values.update(overrides)
    return TagConfig(**values)


def test_modbus_word_and_byte_order():
    assert _decode_value([0x1234, 0x5678], "uint32", "big", "big") == 0x12345678
    assert _decode_value([0x1234, 0x5678], "uint32", "big", "little") == 0x56781234
    assert _decode_value([0x3412], "uint16", "little", "big") == 0x1234
    assert _decode_value([0x0A], "uint16", "big", "big", bit=1) is True
    assert _decode_value([0x08], "uint16", "big", "big", bit=3) is True


def test_modbus_encode_round_trip():
    raw = _encode_value(1.5, "float32", "little", "little")
    words = [
        int.from_bytes(raw[index : index + 2], "big")
        for index in range(0, len(raw), 2)
    ]
    assert _decode_value(words, "float32", "little", "little") == 1.5


def test_deadband_only_applies_to_change_modes():
    runtime = object.__new__(CollectorRuntime)
    runtime._deadband_values = {}
    tags = [_tag(deadband=0.5)]
    now = datetime.now(UTC)
    readings = [
        Reading("T01", 10.0, QUALITY_GOOD, now),
        Reading("T01", 10.2, QUALITY_GOOD, now),
        Reading("T01", 10.7, QUALITY_GOOD, now),
    ]
    kept = runtime._apply_deadband(tags, readings)
    assert [item.value for item in kept] == [10.0, 10.7]
    cyclic = [_tag(deadband=0.5, acquisition_mode="cyclic")]
    assert len(runtime._apply_deadband(cyclic, readings)) == 3


def test_source_timestamp_parsing():
    fallback = datetime(2026, 1, 2, 3, 0, tzinfo=UTC)
    assert parse_timestamp("2026-01-02T03:04:05Z", fallback).year == 2026
    assert parse_timestamp(1767225600, fallback).year == 2026
    assert parse_timestamp("bad", fallback) is fallback
    payload = {"ts": "2026-01-02T03:04:05Z", "value": 1}
    assert payload_timestamp(payload, fallback).day == 2
