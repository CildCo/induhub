"""Environment configuration for the reference edge agent."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

RUNNER_CHOICES = ("podman", "docker", "none")
DEFAULT_STATE_DIR = "/var/lib/induhub-edge"
DEFAULT_INTERVAL = 15
DEFAULT_LOG_LINES = 100
DEFAULT_MQTT_PORT = "1883"


class ConfigError(ValueError):
    """Raised when required agent configuration is missing or invalid."""


def _required(env: Mapping[str, str], name: str) -> str:
    value = (env.get(name) or "").strip()
    if not value:
        raise ConfigError(f"{name} is required")
    return value


def _positive_int(
    env: Mapping[str, str], name: str, default: int
) -> int:
    raw = (env.get(name) or "").strip()
    if not raw:
        return default
    if not raw.isdigit() or int(raw) <= 0:
        raise ConfigError(f"{name} must be a positive integer")
    return int(raw)


@dataclass(frozen=True)
class Config:
    """Immutable agent settings loaded from the process environment.

    Token and MQTT password fields are excluded from ``repr`` so an
    accidental log of the config object cannot leak credentials.
    """

    api_url: str
    edge_code: str
    edge_token: str = field(repr=False)
    collector_token: str = field(default="", repr=False)
    runner: str = "podman"
    state_dir: Path = Path(DEFAULT_STATE_DIR)
    interval: int = DEFAULT_INTERVAL
    log_lines: int = DEFAULT_LOG_LINES
    mqtt_broker: str = ""
    mqtt_port: str = DEFAULT_MQTT_PORT
    mqtt_username: str = ""
    mqtt_password: str = field(default="", repr=False)

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> Config:
        """Build a config from ``environ`` (defaults to ``os.environ``)."""
        import os

        env = os.environ if environ is None else environ

        api_url = _required(env, "INDUHUB_API_URL").rstrip("/")
        if not api_url.startswith(("http://", "https://")):
            raise ConfigError(
                "INDUHUB_API_URL must start with http:// or https://"
            )
        edge_code = _required(env, "INDUHUB_EDGE_CODE")
        edge_token = _required(env, "INDUHUB_EDGE_TOKEN")

        runner = (env.get("INDUHUB_EDGE_RUNNER") or "podman").strip().lower()
        if runner not in RUNNER_CHOICES:
            choices = ", ".join(RUNNER_CHOICES)
            raise ConfigError(
                f"INDUHUB_EDGE_RUNNER must be one of: {choices}"
            )

        state_dir_raw = (
            env.get("INDUHUB_EDGE_STATE_DIR") or DEFAULT_STATE_DIR
        ).strip() or DEFAULT_STATE_DIR

        mqtt_port = (
            env.get("INDUHUB_INTERNAL_MQTT_PORT") or DEFAULT_MQTT_PORT
        ).strip()
        if (
            not mqtt_port.isdigit()
            or not 0 < int(mqtt_port) <= 65535
        ):
            raise ConfigError(
                "INDUHUB_INTERNAL_MQTT_PORT must be an integer between "
                "1 and 65535"
            )

        return cls(
            api_url=api_url,
            edge_code=edge_code,
            edge_token=edge_token,
            collector_token=(
                env.get("INDUHUB_COLLECTOR_TOKEN") or ""
            ).strip(),
            runner=runner,
            state_dir=Path(state_dir_raw),
            interval=_positive_int(
                env, "INDUHUB_EDGE_INTERVAL", DEFAULT_INTERVAL
            ),
            log_lines=_positive_int(
                env, "INDUHUB_EDGE_LOG_LINES", DEFAULT_LOG_LINES
            ),
            mqtt_broker=(env.get("INDUHUB_INTERNAL_MQTT_BROKER") or "").strip(),
            mqtt_port=mqtt_port,
            mqtt_username=(
                env.get("INDUHUB_INTERNAL_MQTT_USERNAME") or ""
            ).strip(),
            mqtt_password=env.get("INDUHUB_INTERNAL_MQTT_PASSWORD") or "",
        )
