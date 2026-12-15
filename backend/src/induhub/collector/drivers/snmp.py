"""SNMP poll driver (v2c and v3 GET)."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

from pysnmp.hlapi.v3arch.asyncio import (
    CommunityData,
    ContextData,
    ObjectIdentity,
    ObjectType,
    SnmpEngine,
    UdpTransportTarget,
    UsmUserData,
    get_cmd,
    usmAesCfb128Protocol,
    usmDESPrivProtocol,
    usmHMACMD5AuthProtocol,
    usmHMACSHAAuthProtocol,
    usmNoAuthProtocol,
    usmNoPrivProtocol,
)

from induhub.collector.driver import Driver, DriverError
from induhub.collector.models import QUALITY_BAD, QUALITY_GOOD, Frame, Reading, TagConfig

_AUTH = {
    "MD5": usmHMACMD5AuthProtocol,
    "SHA": usmHMACSHAAuthProtocol,
}
_PRIV = {
    "DES": usmDESPrivProtocol,
    "AES": usmAesCfb128Protocol,
}


def _value(raw: Any) -> Any:
    text = raw.prettyPrint() if hasattr(raw, "prettyPrint") else str(raw)
    try:
        number = float(text)
    except (TypeError, ValueError):
        return text
    return int(number) if number.is_integer() else number


class SnmpDriver(Driver):
    protocol = "snmp"

    def __init__(self, config: dict, trace_limit: int = 200) -> None:
        super().__init__(trace_limit)
        self.host = str(config.get("host") or "").strip()
        self.port = int(config.get("port") or 161)
        if not self.host:
            raise DriverError("SNMP 数据源缺少 host")
        self.timeout = float(config.get("timeout") or 3)
        self.retries = int(config.get("retries") or 0)
        version = str(config.get("version") or "v2c").lower()
        if version == "v3":
            auth_name = str(config.get("auth_protocol") or "SHA").upper()
            priv_name = str(config.get("priv_protocol") or "AES").upper()
            self.auth = UsmUserData(
                str(config.get("username") or ""),
                str(config.get("auth_key") or ""),
                str(config.get("priv_key") or "") or None,
                authProtocol=_AUTH.get(auth_name, usmNoAuthProtocol),
                privProtocol=_PRIV.get(priv_name, usmNoPrivProtocol),
            )
        else:
            self.auth = CommunityData(
                str(config.get("community") or "public"), mpModel=1
            )
        self.engine = SnmpEngine()
        self.target: UdpTransportTarget | None = None
        self._lock = asyncio.Lock()

    async def connect(self) -> None:
        self.target = await UdpTransportTarget.create(
            (self.host, self.port), timeout=self.timeout, retries=self.retries
        )

    async def close(self) -> None:
        self.target = None
        self.engine.close_dispatcher()

    async def read(self, tags: list[TagConfig]) -> list[Reading]:
        if self.target is None:
            raise DriverError("SNMP connection is not open")
        async with self._lock:
            readings: list[Reading] = []
            for tag in tags:
                started = datetime.now(UTC)
                try:
                    error, status, _index, var_binds = await get_cmd(
                        self.engine,
                        self.auth,
                        self.target,
                        ContextData(),
                        ObjectType(ObjectIdentity(tag.address)),
                        lookupMib=False,
                    )
                    if error or status:
                        raise DriverError(f"SNMP error: {error or status}")
                    value = _value(var_binds[0][1])
                    readings.append(
                        Reading(tag.point_code, value, QUALITY_GOOD, started)
                    )
                    self.frames.append(
                        Frame(
                            direction="rx",
                            protocol=self.protocol,
                            data=f"{tag.address}={value!r}",
                            duration_ms=round(
                                (datetime.now(UTC) - started).total_seconds()
                                * 1000,
                                1,
                            ),
                        )
                    )
                except Exception as exc:
                    readings.append(
                        Reading(tag.point_code, None, QUALITY_BAD, started)
                    )
                    self.frames.append(
                        Frame(
                            direction="rx",
                            protocol=self.protocol,
                            data=tag.address,
                            error=str(exc)[:200],
                        )
                    )
            return readings
