"""Environment configuration for the collector runtime."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from uuid import uuid4


class CollectorConfigError(ValueError):
    """Raised when the runtime environment is incomplete or invalid."""


def _required(env: dict[str, str], name: str) -> str:
    value = (env.get(name) or "").strip()
    if not value:
        raise CollectorConfigError(f"{name} is required")
    return value


def _positive_int(env: dict[str, str], name: str, default: int) -> int:
    raw = (env.get(name) or "").strip()
    if not raw:
        return default
    if not raw.isdigit() or int(raw) <= 0:
        raise CollectorConfigError(f"{name} must be a positive integer")
    return int(raw)


@dataclass(frozen=True)
class RuntimeSettings:
    api_url: str
    collector_token: str = field(repr=False)
    instance_id: int
    mqtt_host: str
    mqtt_port: int = 1883
    mqtt_username: str = ""
    mqtt_password: str = field(default="", repr=False)
    mqtt_client_id: str = ""
    owner_id: str = field(default_factory=lambda: uuid4().hex)
    config_interval: int = 15
    health_interval: int = 30
    trace_limit: int = 200
    buffer_path: str = ""
    buffer_max_bytes: int = 10 * 1024**3
    buffer_max_rows: int = 1_000_000

    @classmethod
    def from_env(cls, environ: dict[str, str] | None = None) -> RuntimeSettings:
        import os

        env = os.environ if environ is None else environ
        api_url = _required(env, "INDUHUB_API_URL").rstrip("/")
        instance_raw = _required(env, "INDUHUB_DRIVER_INSTANCE_ID")
        if not instance_raw.isdigit() or int(instance_raw) <= 0:
            raise CollectorConfigError(
                "INDUHUB_DRIVER_INSTANCE_ID must be a positive integer"
            )
        mqtt_host = _required(env, "INDUHUB_INTERNAL_MQTT_BROKER")
        mqtt_port = _positive_int(
            env, "INDUHUB_INTERNAL_MQTT_PORT", 1883
        )
        if mqtt_port > 65535:
            raise CollectorConfigError(
                "INDUHUB_INTERNAL_MQTT_PORT must be between 1 and 65535"
            )
        instance_id = int(instance_raw)
        client_id = (
            env.get("INDUHUB_INTERNAL_MQTT_CLIENT_ID") or ""
        ).strip() or f"induhub-collector-{instance_id}"
        return cls(
            api_url=api_url,
            collector_token=_required(env, "INDUHUB_COLLECTOR_TOKEN"),
            instance_id=instance_id,
            mqtt_host=mqtt_host,
            mqtt_port=mqtt_port,
            mqtt_username=(
                env.get("INDUHUB_INTERNAL_MQTT_USERNAME") or ""
            ).strip(),
            mqtt_password=env.get("INDUHUB_INTERNAL_MQTT_PASSWORD") or "",
            mqtt_client_id=client_id,
            owner_id=(env.get("INDUHUB_COLLECTOR_OWNER") or "").strip()
            or uuid4().hex,
            config_interval=_positive_int(
                env, "INDUHUB_COLLECTOR_CONFIG_INTERVAL", 15
            ),
            health_interval=_positive_int(
                env, "INDUHUB_COLLECTOR_HEALTH_INTERVAL", 30
            ),
            trace_limit=_positive_int(
                env, "INDUHUB_COLLECTOR_TRACE_LIMIT", 200
            ),
            buffer_path=(env.get("INDUHUB_COLLECTOR_BUFFER_PATH") or "").strip(),
            buffer_max_bytes=_positive_int(
                env,
                "INDUHUB_COLLECTOR_BUFFER_MAX_BYTES",
                10 * 1024**3,
            ),
            buffer_max_rows=_positive_int(
                env, "INDUHUB_COLLECTOR_BUFFER_MAX_ROWS", 1_000_000
            ),
        )


@dataclass(frozen=True)
class SupervisorSettings:
    instances: tuple[int, ...]
    data_dir: Path


def supervisor_instances(environ: dict[str, str] | None = None) -> tuple[int, ...]:
    import os

    env = os.environ if environ is None else environ
    raw = (env.get("INDUHUB_COLLECTOR_INSTANCES") or "").strip()
    if not raw:
        return ()
    instances: list[int] = []
    for item in raw.split(","):
        item = item.strip()
        if not item.isdigit() or int(item) <= 0:
            raise CollectorConfigError(
                "INDUHUB_COLLECTOR_INSTANCES must be comma-separated positive integers"
            )
        instances.append(int(item))
    return tuple(dict.fromkeys(instances))
