"""Data model for the Python collector runtime."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

QUALITY_GOOD = "good"
QUALITY_BAD = "bad"
QUALITY_UNCERTAIN = "uncertain"
QUALITY_STALE = "stale"
QUALITY_COMM_FAIL = "comm_fail"
QUALITY_CONFIG_ERROR = "config_error"


@dataclass(frozen=True)
class TagConfig:
    id: int
    name: str
    address: str
    data_type: str
    cycle_ms: int
    acquisition_mode: str
    access: str
    point_code: str
    scale: float = 1.0
    offset: float = 0.0
    byte_order: str = "big"
    word_order: str = "big"
    bit: int | None = None
    deadband: float | None = None
    timestamp_source: str = "collector"
    write_min: float | None = None
    write_max: float | None = None
    write_values: list | None = None
    write_confirm: bool = False
    enabled: bool = True


@dataclass(frozen=True)
class InstanceConfig:
    id: int
    tenant_id: int
    name: str
    driver_code: str
    protocol: str
    device_code: str
    config: dict[str, Any]
    status: str
    trace_enabled: bool
    deploy_revision: int


@dataclass(frozen=True)
class RuntimeConfig:
    revision: str
    instance: InstanceConfig
    tags: list[TagConfig]


@dataclass
class Reading:
    point_code: str
    value: Any
    quality: str
    source_ts: datetime
    raw: dict[str, Any] | None = None


@dataclass
class Frame:
    direction: str
    protocol: str
    data: str
    duration_ms: float | None = None
    error: str | None = None
    ts: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class Health:
    status: str
    last_error: str | None
    metrics: dict[str, Any]
