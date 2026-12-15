"""One-instance collector runtime."""

# ruff: noqa: RUF001 — Chinese messages use fullwidth punctuation.

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from datetime import UTC, datetime
from uuid import uuid4

import aiomqtt
import httpx

from induhub.collector.api import CollectorApiError, fetch_config
from induhub.collector.buffer import ReadingBuffer
from induhub.collector.config import RuntimeSettings
from induhub.collector.driver import Driver
from induhub.collector.drivers import create_driver
from induhub.collector.models import (
    QUALITY_COMM_FAIL,
    QUALITY_GOOD,
    Frame,
    Reading,
    RuntimeConfig,
    TagConfig,
)
from induhub.collector.mqtt import MqttPublisher

logger = logging.getLogger("induhub.collector")

WRITE_TOPIC = "iot.internal.write"
WRITE_RESULT_TOPIC = "iot.internal.write-result"


class CollectorRuntime:
    def __init__(self, settings: RuntimeSettings) -> None:
        self.settings = settings
        self.mqtt = MqttPublisher(settings)
        self.buffer: ReadingBuffer | None = None
        self._driver: Driver | None = None
        self._config: RuntimeConfig | None = None
        self._tasks: list[asyncio.Task] = []
        self._stop = asyncio.Event()
        self._last_readings: dict[str, Reading] = {}
        self._deadband_values: dict[str, float] = {}
        self._last_error: str | None = None
        self._last_scan_at: datetime | None = None
        self._scan_count = 0
        self._error_count = 0
        self._sequence = 0
        self._reconnects = 0
        self._groups: dict[str, dict] = {}
        self._buffering = False
        self._last_log: dict[str, float] = {}
        self._standby = False
        self._last_dropped = 0

    async def run(self) -> None:
        if self.settings.buffer_path:
            try:
                self.buffer = ReadingBuffer(
                    self.settings.buffer_path,
                    max_bytes=self.settings.buffer_max_bytes,
                    max_rows=self.settings.buffer_max_rows,
                )
            except Exception as exc:
                logger.warning("collector buffer disabled: %s", exc)
        await self.mqtt.connect()
        async with httpx.AsyncClient() as client:
            health_task = asyncio.create_task(self._health_loop())
            write_task = asyncio.create_task(self._write_loop())
            replay_task = asyncio.create_task(self._replay_loop())
            try:
                while not self._stop.is_set():
                    try:
                        config = await fetch_config(
                            client,
                            self.settings.api_url,
                            self.settings.collector_token,
                            self.settings.instance_id,
                            self.settings.owner_id,
                        )
                        if (
                            self._config is None
                            or config.revision != self._config.revision
                        ):
                            await self._apply(config)
                    except CollectorApiError as exc:
                        if exc.status_code == 409:
                            if self._config is not None or self._driver is not None:
                                await self._stop_driver()
                                self._config = None
                            self._last_error = None
                            self._standby = True
                            logger.info("collector standby: lease held by another worker")
                        else:
                            await self._record_error(str(exc))
                            if "token rejected" in str(exc):
                                self.stop()
                    except Exception as exc:
                        await self._record_error(f"config fetch failed: {exc}")
                    with contextlib.suppress(asyncio.TimeoutError):
                        await asyncio.wait_for(
                            self._stop.wait(), timeout=self.settings.config_interval
                        )
            finally:
                health_task.cancel()
                write_task.cancel()
                replay_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await health_task
                with contextlib.suppress(asyncio.CancelledError):
                    await write_task
                with contextlib.suppress(asyncio.CancelledError):
                    await replay_task
                await self._stop_driver()
                await self.mqtt.close()
                if self.buffer is not None:
                    self.buffer.close()

    def stop(self) -> None:
        self._stop.set()

    async def _apply(self, config: RuntimeConfig) -> None:
        await self._stop_driver()
        self._config = config
        self._last_readings.clear()
        self._deadband_values.clear()
        self._groups = {}
        self._reconnects += 1
        self._standby = False
        if config.instance.status != "running":
            return
        try:
            driver = create_driver(
                config.instance.protocol,
                config.instance.config,
                trace_limit=self.settings.trace_limit,
            )
            await driver.connect()
        except Exception as exc:
            await self._record_error(f"driver connect failed: {exc}")
            return
        self._driver = driver
        groups: dict[int, list[TagConfig]] = {}
        subscribed: list[TagConfig] = []
        for tag in config.tags:
            if not tag.enabled:
                continue
            if driver.force_subscription or (
                tag.acquisition_mode == "subscribe"
                and driver.supports_subscription
            ):
                subscribed.append(tag)
            else:
                groups.setdefault(max(100, tag.cycle_ms), []).append(tag)
        if subscribed:
            self._groups["subscribe"] = {
                "cycle_ms": 0,
                "tags": len(subscribed),
                "scans": 0,
                "errors": 0,
                "last_duration_ms": None,
                "last_success_at": None,
                "last_error": None,
            }
            self._tasks.append(
                asyncio.create_task(
                    self._subscribe_loop(subscribed, config.revision)
                )
            )
        for cycle, tags in groups.items():
            self._groups[str(cycle)] = {
                "cycle_ms": cycle,
                "tags": len(tags),
                "scans": 0,
                "errors": 0,
                "last_duration_ms": None,
                "last_success_at": None,
                "last_error": None,
            }
            self._tasks.append(
                asyncio.create_task(self._scan_loop(cycle, tags, config.revision))
            )
        logger.info(
            "collector applied instance=%s revision=%s tags=%d groups=%d",
            config.instance.id,
            config.revision,
            len(config.tags),
            len(groups),
        )
        await self._log_event(
            "info",
            f"已加载配置 {config.revision}，标签 {len(config.tags)}，扫描组 {len(groups)}",
        )

    async def _stop_driver(self) -> None:
        for task in self._tasks:
            task.cancel()
        for task in self._tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task
        self._tasks.clear()
        driver, self._driver = self._driver, None
        if driver is not None:
            with contextlib.suppress(Exception):
                await driver.close()

    async def _scan_loop(
        self, cycle_ms: int, tags: list[TagConfig], revision: str
    ) -> None:
        logger.info(
            "collector scan loop instance=%s cycle_ms=%d tags=%d",
            self.settings.instance_id,
            cycle_ms,
            len(tags),
        )
        while not self._stop.is_set():
            if self._config is None or self._config.revision != revision:
                return
            driver = self._driver
            if driver is None:
                return
            started = time.perf_counter()
            success = False
            try:
                readings = await driver.read(tags)
                self._last_error = None
                self._last_scan_at = datetime.now(UTC)
                self._scan_count += 1
                for reading in readings:
                    self._last_readings[reading.point_code] = reading
                await self._publish_readings(
                    self._apply_deadband(tags, readings)
                )
                await self._publish_frames(driver)
                success = True
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._error_count += 1
                group = self._groups.get(str(cycle_ms))
                if group is not None:
                    group["errors"] += 1
                    group["last_error"] = str(exc)[:256]
                await self._record_error(f"scan failed: {exc}")
                await self._publish_comm_fail(tags)
                if _connection_error(exc):
                    await self._reconnect_driver()
            elapsed = (time.perf_counter() - started) * 1000
            group = self._groups.get(str(cycle_ms))
            if group is not None and success:
                group["scans"] += 1
                group["last_duration_ms"] = round(elapsed, 1)
                group["last_success_at"] = self._last_scan_at.isoformat()
            delay = max(0.05, cycle_ms / 1000 - elapsed / 1000)
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(self._stop.wait(), timeout=delay)

    async def _subscribe_loop(
        self, tags: list[TagConfig], revision: str
    ) -> None:
        driver = self._driver
        if driver is None or not driver.supports_subscription:
            return
        logger.info(
            "collector subscription instance=%s tags=%d",
            self.settings.instance_id,
            len(tags),
        )
        while not self._stop.is_set():
            if self._config is None or self._config.revision != revision:
                return
            try:
                async for readings in driver.subscribe(tags):
                    if self._stop.is_set() or self._config is None:
                        return
                    if self._config.revision != revision:
                        return
                    now = datetime.now(UTC)
                    self._last_scan_at = now
                    self._scan_count += 1
                    for reading in readings:
                        self._last_readings[reading.point_code] = reading
                    group = self._groups.get("subscribe")
                    if group is not None:
                        group["scans"] += 1
                        group["last_success_at"] = now.isoformat()
                    await self._publish_readings(
                        self._apply_deadband(tags, readings)
                    )
                    await self._publish_frames(driver)
                with contextlib.suppress(asyncio.TimeoutError):
                    await asyncio.wait_for(self._stop.wait(), timeout=1)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._error_count += 1
                await self._record_error(f"subscription failed: {exc}")
                if _connection_error(exc) or driver.force_subscription:
                    await self._reconnect_driver()
                with contextlib.suppress(asyncio.TimeoutError):
                    await asyncio.wait_for(self._stop.wait(), timeout=3)

    def _apply_deadband(
        self, tags: list[TagConfig], readings: list[Reading]
    ) -> list[Reading]:
        by_point = {tag.point_code: tag for tag in tags}
        kept: list[Reading] = []
        for reading in readings:
            tag = by_point.get(reading.point_code)
            if (
                tag is None
                or tag.deadband is None
                or tag.acquisition_mode not in {"on_change", "cyclic_on_change"}
                or reading.quality != QUALITY_GOOD
            ):
                kept.append(reading)
                continue
            try:
                value = float(reading.value)
            except (TypeError, ValueError):
                kept.append(reading)
                continue
            previous = self._deadband_values.get(reading.point_code)
            if previous is not None and abs(value - previous) <= tag.deadband:
                continue
            self._deadband_values[reading.point_code] = value
            kept.append(reading)
        return kept

    async def _publish_readings(self, readings: list[Reading]) -> None:
        if not readings or self._config is None:
            return
        self._sequence += 1
        batch_id = uuid4().hex
        payload = {
            "tenant_id": self._config.instance.tenant_id,
            "driver_instance_id": self._config.instance.id,
            "device_code": self._config.instance.device_code,
            "batch_id": batch_id,
            "sequence": self._sequence,
            "readings": [
                {
                    "point_code": reading.point_code,
                    "value": reading.value,
                    "ts": reading.source_ts.isoformat(),
                    "quality": reading.quality,
                }
                for reading in readings
            ],
        }
        try:
            await self.mqtt.publish("iot.internal.readings.batch", payload)
            if self._buffering:
                self._buffering = False
                self._last_error = None
                logger.info("collector broker recovered")
        except Exception as exc:
            if self.buffer is not None:
                stored = await asyncio.to_thread(
                    self.buffer.enqueue,
                    batch_id,
                    "iot.internal.readings.batch",
                    payload,
                )
                if stored:
                    stats = await asyncio.to_thread(self.buffer.stats)
                    if stats["dropped"] > self._last_dropped:
                        self._last_dropped = stats["dropped"]
                        await self._log_event(
                            "warning",
                            f"缓冲容量已满，丢弃最旧批次 {self._last_dropped} 个",
                        )
                    if not self._buffering:
                        self._buffering = True
                        await self._record_error(
                            "broker unavailable; readings buffered"
                        )
                    return
            await self._record_error(f"publish failed: {exc}")

    async def _publish_comm_fail(self, tags: list[TagConfig]) -> None:
        if self._config is None:
            return
        now = datetime.now(UTC)
        readings = [
            Reading(
                point_code=tag.point_code,
                value=self._last_readings[tag.point_code].value
                if tag.point_code in self._last_readings
                else 0,
                quality=QUALITY_COMM_FAIL,
                source_ts=now,
            )
            for tag in tags
        ]
        await self._publish_readings(readings)

    async def _publish_frames(self, driver: Driver) -> None:
        if self._config is None or not self._config.instance.trace_enabled:
            driver.drain_frames()
            return
        for frame in driver.drain_frames():
            direction = "down" if frame.direction == "tx" else "up"
            try:
                await self.mqtt.publish_trace(
                    self._config.instance.tenant_id,
                    self._config.instance.id,
                    direction,
                    "raw",
                    _frame_payload(frame),
                )
            except Exception as exc:
                logger.warning("trace publish failed: %s", exc)
                break

    async def _write_loop(self) -> None:
        while not self._stop.is_set():
            try:
                async with aiomqtt.Client(
                    hostname=self.settings.mqtt_host,
                    port=self.settings.mqtt_port,
                    username=self.settings.mqtt_username or None,
                    password=self.settings.mqtt_password or None,
                    identifier=f"{self.settings.mqtt_client_id}-write",
                ) as client:
                    await client.subscribe(WRITE_TOPIC, qos=1)
                    async for message in client.messages:
                        await self._handle_write_message(message.payload)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                await self._record_error(f"write channel: {exc}")
                with contextlib.suppress(asyncio.TimeoutError):
                    await asyncio.wait_for(self._stop.wait(), timeout=3)

    async def _handle_write_message(self, payload: bytes) -> None:
        try:
            data = json.loads(payload.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            logger.warning("collector ignored malformed write message")
            return
        if not isinstance(data, dict):
            return
        if data.get("driver_instance_id") != self.settings.instance_id:
            return
        if self._standby:
            return
        write_id = str(data.get("write_id") or "")
        config = self._config
        driver = self._driver
        if not write_id:
            return

        async def result(status: str, readback=None, error: str | None = None):
            await self.mqtt.publish(
                WRITE_RESULT_TOPIC,
                {
                    "write_id": write_id,
                    "tenant_id": data.get("tenant_id"),
                    "driver_instance_id": self.settings.instance_id,
                    "status": status,
                    "readback": readback,
                    "error": error,
                },
            )
            await self._log_event(
                "info" if status == "verified" else "warning",
                f"写入 {write_id} -> {status}"
                + (f"：{error}" if error else ""),
            )

        if config is None or driver is None:
            await result("unknown", error="采集器尚未就绪")
            return
        try:
            expires_at = datetime.fromisoformat(str(data.get("expires_at")))
        except ValueError:
            await result("unknown", error="写入请求缺少有效过期时间")
            return
        if expires_at < datetime.now(UTC):
            await result("unknown", error="写入请求已过期")
            return
        tag = next(
            (
                item
                for item in config.tags
                if item.id == data.get("tag_id")
                or item.point_code == data.get("point_code")
            ),
            None,
        )
        if tag is None or not tag.enabled:
            await result("failed", error="标签不存在或已停用")
            return
        if tag.access not in {"readwrite", "write"}:
            await result("failed", error="标签未开放写入")
            return
        try:
            await driver.write(
                [
                    {
                        "address": tag.address,
                        "data_type": tag.data_type,
                        "value": data.get("value"),
                        "scale": tag.scale,
                        "offset": tag.offset,
                        "byte_order": tag.byte_order,
                        "word_order": tag.word_order,
                    }
                ]
            )
            try:
                readback = (await driver.read([tag]))[0].value
            except Exception as exc:
                await self._publish_frames(driver)
                await result("unknown", error=f"写入后回读失败: {exc}")
                return
            if self._values_match(data.get("value"), readback):
                await result("verified", readback=readback)
            else:
                await result(
                    "failed",
                    readback=readback,
                    error="回读值与写入值不一致",
                )
        except Exception as exc:
            await result("failed", error=str(exc)[:512])
        finally:
            await self._publish_frames(driver)

    @staticmethod
    def _values_match(expected, actual) -> bool:
        if isinstance(expected, bool) or isinstance(actual, bool):
            return bool(expected) == bool(actual)
        if isinstance(expected, (int, float)) and isinstance(
            actual, (int, float)
        ):
            return abs(float(expected) - float(actual)) <= 0.001
        return str(expected) == str(actual)

    async def _replay_loop(self) -> None:
        while not self._stop.is_set():
            if self._standby:
                with contextlib.suppress(asyncio.TimeoutError):
                    await asyncio.wait_for(self._stop.wait(), timeout=3)
                continue
            if self.buffer is None:
                with contextlib.suppress(asyncio.TimeoutError):
                    await asyncio.wait_for(self._stop.wait(), timeout=5)
                continue
            rows = await asyncio.to_thread(self.buffer.peek, 200)
            if not rows:
                with contextlib.suppress(asyncio.TimeoutError):
                    await asyncio.wait_for(self._stop.wait(), timeout=1)
                continue
            for row_id, _batch_id, topic, raw in rows:
                try:
                    await self.mqtt.publish(topic, json.loads(raw))
                except Exception:
                    with contextlib.suppress(asyncio.TimeoutError):
                        await asyncio.wait_for(self._stop.wait(), timeout=3)
                    break
                await asyncio.to_thread(self.buffer.ack, [row_id])
            else:
                self._buffering = False
                self._last_error = None
                logger.info("collector replay drained buffered readings")
                await self._log_event("info", "离线缓冲已补传完成")

    async def _health_loop(self) -> None:
        while not self._stop.is_set():
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(
                    self._stop.wait(), timeout=self.settings.health_interval
                )
            if self._stop.is_set():
                return
            if self._standby:
                continue
            status = "error" if self._last_error else "connected"
            metrics = self._metrics()
            try:
                await self.mqtt.publish_health(
                    self.settings.instance_id,
                    status,
                    self._last_error,
                    metrics,
                )
            except Exception as exc:
                logger.warning("health publish failed: %s", exc)

    async def _log_event(self, level: str, message: str) -> None:
        if self._config is None:
            return
        key = f"{level}:{message[:80]}"
        now = time.monotonic()
        if now - self._last_log.get(key, 0) < 10:
            return
        self._last_log[key] = now
        try:
            await self.mqtt.publish(
                "iot.internal.driver-log",
                {
                    "tenant_id": self._config.instance.tenant_id,
                    "driver_instance_id": self._config.instance.id,
                    "level": level,
                    "message": message[:512],
                },
            )
        except Exception:
            pass

    async def _record_error(self, message: str) -> None:
        self._last_error = message[:512]
        logger.warning("%s", message)
        await self._log_event("warning", message)
        try:
            await self.mqtt.publish_health(
                self.settings.instance_id,
                "error",
                self._last_error,
                self._metrics(),
            )
        except Exception:
            pass

    def _metrics(self) -> dict:
        buffer_stats = self.buffer.stats() if self.buffer is not None else {}
        return {
            "tags": len(self._config.tags) if self._config else 0,
            "scans": self._scan_count,
            "errors": self._error_count,
            "reconnects": self._reconnects,
            "groups": list(self._groups.values()),
            "buffer": buffer_stats,
            "last_scan_at": self._last_scan_at.isoformat()
            if self._last_scan_at
            else None,
        }

    async def _reconnect_driver(self) -> None:
        driver = self._driver
        if driver is None:
            return
        try:
            await driver.close()
            await driver.connect()
            self._reconnects += 1
            logger.info("collector reopened driver connection")
            await self._log_event("info", "驱动连接已重新打开")
        except Exception as exc:
            await self._record_error(f"driver reconnect failed: {exc}")


def _connection_error(exc: Exception) -> bool:
    text = str(exc).lower()
    return any(
        marker in text
        for marker in (
            "not open",
            "connection closed",
            "i/o error",
            "connect failed",
            "connection refused",
            "eof",
        )
    )


def _frame_payload(frame: Frame) -> dict:
    return {
        "protocol": frame.protocol,
        "direction": frame.direction,
        "hex": frame.data,
        "duration_ms": frame.duration_ms,
        "error": frame.error,
    }
