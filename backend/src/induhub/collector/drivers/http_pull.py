"""HTTP Pull driver for the Python collector runtime."""

from __future__ import annotations

from datetime import UTC, datetime

import httpx

from induhub.collector.driver import Driver, DriverError
from induhub.collector.models import QUALITY_GOOD, Frame, Reading, TagConfig
from induhub.collector.paths import resolve_path
from induhub.collector.timeutil import payload_timestamp


class HttpPullDriver(Driver):
    protocol = "http"

    def __init__(self, config: dict, trace_limit: int = 200) -> None:
        super().__init__(trace_limit)
        self.url = str(config.get("url") or "").strip()
        if not self.url.startswith(("http://", "https://")):
            raise DriverError("HTTP Pull 数据源缺少有效 URL")
        self.method = str(config.get("method") or "GET").upper()
        self.headers = config.get("headers")
        self.timeout = float(config.get("timeout") or 10)
        self._client: httpx.AsyncClient | None = None

    async def connect(self) -> None:
        self._client = httpx.AsyncClient(timeout=self.timeout)

    async def close(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            await client.aclose()

    async def read(self, tags: list[TagConfig]) -> list[Reading]:
        if self._client is None:
            raise DriverError("HTTP connection is not open")
        headers = self.headers if isinstance(self.headers, dict) else {}
        try:
            response = await self._client.request(
                self.method, self.url, headers=headers
            )
        except Exception as exc:
            raise DriverError(f"HTTP request failed: {exc}") from exc
        self.frames.append(
            Frame(
                direction="down",
                protocol=self.protocol,
                data=f"{self.method} {self.url}",
            )
        )
        self.frames.append(
            Frame(
                direction="up",
                protocol=self.protocol,
                data=f"HTTP {response.status_code} {len(response.content)}B",
            )
        )
        if response.status_code >= 400:
            raise DriverError(f"HTTP {response.status_code}")
        try:
            payload = response.json()
        except ValueError as exc:
            raise DriverError("HTTP 响应不是有效 JSON") from exc
        now = datetime.now(UTC)
        source_ts = payload_timestamp(payload, now)
        readings: list[Reading] = []
        for tag in tags:
            value = resolve_path(payload, tag.address)
            if value is None:
                continue
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                value = value * tag.scale + tag.offset
            readings.append(
                Reading(
                    point_code=tag.point_code,
                    value=value,
                    quality=QUALITY_GOOD,
                    source_ts=source_ts if tag.timestamp_source == "source" else now,
                    raw={"path": tag.address},
                )
            )
        if not readings:
            raise DriverError("HTTP 响应未匹配到任何标签路径")
        return readings
