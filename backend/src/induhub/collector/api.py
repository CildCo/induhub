"""HTTP client for the collector runtime config endpoint."""

from __future__ import annotations

from typing import Any

import httpx

from induhub.collector.models import InstanceConfig, RuntimeConfig, TagConfig


class CollectorApiError(RuntimeError):
    """Raised when the platform rejects or cannot serve the config."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


def _parse_config(payload: dict[str, Any]) -> RuntimeConfig:
    instance_raw = payload.get("instance")
    tags_raw = payload.get("tags")
    if not isinstance(instance_raw, dict) or not isinstance(tags_raw, list):
        raise CollectorApiError("collector config payload is malformed")
    instance = InstanceConfig(
        id=int(instance_raw["id"]),
        tenant_id=int(instance_raw["tenant_id"]),
        name=str(instance_raw.get("name") or ""),
        driver_code=str(instance_raw.get("driver_code") or ""),
        protocol=str(instance_raw.get("protocol") or ""),
        device_code=str(instance_raw.get("device_code") or ""),
        config=dict(instance_raw.get("config") or {}),
        status=str(instance_raw.get("status") or "stopped"),
        trace_enabled=bool(instance_raw.get("trace_enabled")),
        deploy_revision=int(instance_raw.get("deploy_revision") or 0),
    )
    tags = [
        TagConfig(
            id=int(tag["id"]),
            name=str(tag.get("name") or ""),
            address=str(tag.get("address") or ""),
            data_type=str(tag.get("data_type") or ""),
            cycle_ms=int(tag.get("cycle_ms") or 1000),
            acquisition_mode=str(tag.get("acquisition_mode") or "cyclic"),
            access=str(tag.get("access") or "read"),
            point_code=str(tag.get("point_code") or ""),
            scale=float(tag.get("scale") or 1.0),
            offset=float(tag.get("offset") or 0.0),
            byte_order=str(tag.get("byte_order") or "big"),
            word_order=str(tag.get("word_order") or "big"),
            bit=tag.get("bit"),
            deadband=tag.get("deadband"),
            timestamp_source=str(tag.get("timestamp_source") or "collector"),
            write_min=tag.get("write_min"),
            write_max=tag.get("write_max"),
            write_values=tag.get("write_values"),
            write_confirm=bool(tag.get("write_confirm")),
            enabled=bool(tag.get("enabled", True)),
        )
        for tag in tags_raw
        if isinstance(tag, dict)
    ]
    return RuntimeConfig(
        revision=str(payload.get("revision") or ""),
        instance=instance,
        tags=tags,
    )


async def fetch_config(
    client: httpx.AsyncClient,
    api_url: str,
    token: str,
    instance_id: int,
    owner_id: str | None = None,
) -> RuntimeConfig:
    headers = {"X-Collector-Token": token}
    if owner_id:
        headers["X-Collector-Owner"] = owner_id
    response = await client.get(
        f"{api_url}/internal/collector-config",
        params={"instance_id": instance_id},
        headers=headers,
        timeout=10.0,
    )
    if response.status_code == 401 or response.status_code == 403:
        raise CollectorApiError("collector token rejected", response.status_code)
    if response.status_code == 404:
        raise CollectorApiError("driver instance not found", response.status_code)
    if response.status_code == 409:
        raise CollectorApiError("collector lease held", response.status_code)
    if response.status_code >= 400:
        raise CollectorApiError(
            f"collector config HTTP {response.status_code}", response.status_code
        )
    try:
        payload = response.json()
    except ValueError as exc:
        raise CollectorApiError("collector config is not JSON") from exc
    if not isinstance(payload, dict):
        raise CollectorApiError("collector config must be an object")
    return _parse_config(payload)
