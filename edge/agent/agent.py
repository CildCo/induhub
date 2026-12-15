"""Reconciliation loop for one edge node."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from . import __version__
from .client import EdgeClient
from .config import Config
from .runner import Runner
from .state import StateCache

MAX_LOG_LINES_PER_BATCH = 100

LogFn = Callable[..., None]


def _noop_log(event: str, level: str = "info", **fields: Any) -> None:
    return None


class Agent:
    """One reconciliation tick at a time.

    ``tick`` is deliberately total: transient API or runner failures are
    logged and the next tick retries, because the process is managed by a
    service manager and should stay up while the network is down.
    """

    def __init__(
        self,
        config: Config,
        client: EdgeClient,
        runner: Runner,
        cache: StateCache,
        *,
        log: LogFn | None = None,
    ) -> None:
        self.config = config
        self.client = client
        self.runner = runner
        self.cache = cache
        self._log = log or _noop_log
        self._desired: dict[str, Any] | None = None
        self._log_cursor = 0

    # -- public -----------------------------------------------------------

    def tick(self) -> None:
        self._heartbeat()
        desired = self._fetch_desired()
        if desired is not None:
            self._reconcile(desired)
        self._process_tasks()
        self._post_logs(desired)

    # -- steps ------------------------------------------------------------

    def _heartbeat(self) -> None:
        try:
            self.client.heartbeat(
                {
                    "version": __version__,
                    "capabilities": {"runner": self.config.runner},
                }
            )
            self._log("heartbeat.ok")
        except Exception as exc:  # noqa: BLE001 - never kill the loop
            self._log(
                "heartbeat.failed", "warning", error=str(exc)
            )

    def _fetch_desired(self) -> dict[str, Any] | None:
        try:
            payload = self.client.desired_state()
        except Exception as exc:  # noqa: BLE001 - fall back to cache
            self._log(
                "desired_state.failed", "warning", error=str(exc)
            )
            self._desired = self._desired or self.cache.load()
            if self._desired is None:
                self._log("desired_state.no_cache", "warning")
            else:
                self._log(
                    "desired_state.cache_used",
                    revision=self._desired.get("revision"),
                )
            return self._desired

        revision = payload.get("revision")
        instances = payload.get("instances")
        if not isinstance(revision, int) or not isinstance(instances, list):
            self._log("desired_state.invalid", "error")
            return self._desired

        # The server owns the revision; the agent only persists it.
        self._desired = {
            "revision": revision,
            "instances": [
                item for item in instances if isinstance(item, dict)
            ],
        }
        try:
            self.cache.save(revision, instances)
        except OSError as exc:
            self._log(
                "state.save_failed", "warning", error=str(exc)
            )
        return self._desired

    def _reconcile(self, desired: dict[str, Any]) -> None:
        wanted: dict[int, dict[str, Any]] = {}
        for instance in desired.get("instances", []):
            instance_id = instance.get("instance_id")
            if isinstance(instance_id, int):
                wanted[instance_id] = instance

        for instance_id, instance in wanted.items():
            try:
                if instance.get("status") == "running":
                    self.runner.ensure(
                        instance,
                        self._container_env(instance),
                        self.config.edge_code,
                    )
                else:
                    self.runner.remove(instance_id)
            except Exception as exc:  # noqa: BLE001 - per-instance isolation
                self._log(
                    "reconcile.failed",
                    "warning",
                    instance_id=instance_id,
                    error=str(exc),
                )

        try:
            managed = self.runner.list_managed()
        except Exception as exc:  # noqa: BLE001 - retry next tick
            self._log(
                "reconcile.list_failed", "warning", error=str(exc)
            )
            return

        for instance_id in managed:
            if instance_id in wanted:
                continue
            try:
                self.runner.remove(instance_id)
                self._log("reconcile.removed", instance_id=instance_id)
            except Exception as exc:  # noqa: BLE001 - retry next tick
                self._log(
                    "reconcile.remove_failed",
                    "warning",
                    instance_id=instance_id,
                    error=str(exc),
                )

    def _process_tasks(self) -> None:
        try:
            payload = self.client.tasks(status="pending")
        except Exception as exc:  # noqa: BLE001 - offline, retry later
            self._log("tasks.failed", "warning", error=str(exc))
            return

        for task in payload.get("items", []):
            if not isinstance(task, dict):
                continue
            task_id = task.get("id")
            instance_id = task.get("instance_id")
            action = task.get("action")
            if (
                not isinstance(task_id, int)
                or not isinstance(instance_id, int)
                or not isinstance(action, str)
            ):
                continue

            self._report(task_id, instance_id, "running", progress=10)
            try:
                self._run_action(instance_id, action)
            except Exception as exc:  # noqa: BLE001 - report the failure
                error = str(exc)[:512]
                self._log(
                    "task.failed",
                    "warning",
                    task_id=task_id,
                    instance_id=instance_id,
                    action=action,
                    error=error,
                )
                self._report(
                    task_id,
                    instance_id,
                    "failed",
                    progress=100,
                    error=error,
                )
            else:
                self._log(
                    "task.succeeded",
                    task_id=task_id,
                    instance_id=instance_id,
                    action=action,
                )
                self._report(
                    task_id, instance_id, "succeeded", progress=100
                )

    def _run_action(self, instance_id: int, action: str) -> None:
        if action in {"install", "start", "restart", "upgrade"}:
            instance = self._desired_instance(instance_id)
            if instance is None:
                raise RuntimeError(
                    f"instance {instance_id} is not in the desired state"
                )
            self.runner.ensure(
                instance,
                self._container_env(instance),
                self.config.edge_code,
            )
        elif action in {"stop", "remove"}:
            self.runner.remove(instance_id)
        else:
            raise RuntimeError(f"unsupported action {action!r}")

    def _desired_instance(
        self, instance_id: int
    ) -> dict[str, Any] | None:
        if self._desired is None:
            self._desired = self.cache.load()
        if self._desired is None:
            return None
        for instance in self._desired.get("instances", []):
            if instance.get("instance_id") == instance_id:
                return instance
        return None

    def _report(
        self,
        task_id: int,
        instance_id: int,
        status: str,
        *,
        progress: int,
        error: str | None = None,
    ) -> None:
        payload: dict[str, Any] = {
            "task_id": task_id,
            "instance_id": instance_id,
            "status": status,
            "progress": progress,
        }
        if error is not None:
            payload["error"] = error
        try:
            self.client.report(payload)
        except Exception as exc:  # noqa: BLE001 - retried by the server
            self._log(
                "report.failed",
                "warning",
                task_id=task_id,
                status=status,
                error=str(exc),
            )

    def _post_logs(self, desired: dict[str, Any] | None) -> None:
        if desired is None:
            return
        running = [
            instance
            for instance in desired.get("instances", [])
            if instance.get("status") == "running"
            and isinstance(instance.get("instance_id"), int)
        ]
        if not running:
            return

        instance = running[self._log_cursor % len(running)]
        self._log_cursor += 1
        instance_id = instance["instance_id"]
        try:
            lines = self.runner.logs(
                instance_id, self.config.log_lines
            )
        except Exception as exc:  # noqa: BLE001 - retry next tick
            self._log(
                "logs.fetch_failed",
                "warning",
                instance_id=instance_id,
                error=str(exc),
            )
            return

        lines = [str(line) for line in lines][-self.config.log_lines :]
        lines = lines[-MAX_LOG_LINES_PER_BATCH:]
        if not lines:
            return
        try:
            self.client.logs(
                {"instance_id": instance_id, "lines": lines}
            )
        except Exception as exc:  # noqa: BLE001 - retry next tick
            self._log(
                "logs.post_failed",
                "warning",
                instance_id=instance_id,
                error=str(exc),
            )

    def _container_env(
        self, instance: dict[str, Any]
    ) -> dict[str, str]:
        raw = instance.get("env") or {}
        env = {
            str(key): "" if value is None else str(value)
            for key, value in raw.items()
        }
        env.setdefault("INDUHUB_HOST_MODE", "bundle")
        env.setdefault("INDUHUB_API_URL", self.config.api_url)
        env.setdefault(
            "INDUHUB_COLLECTOR_BUFFER_PATH",
            "/var/lib/induhub-collector/buffer.sqlite3",
        )
        env.setdefault("INDUHUB_COLLECTOR_BUFFER_MAX_BYTES", "10737418240")
        env.setdefault("INDUHUB_COLLECTOR_BUFFER_MAX_ROWS", "1000000")
        if self.config.collector_token:
            env.setdefault(
                "INDUHUB_COLLECTOR_TOKEN", self.config.collector_token
            )
        if self.config.mqtt_broker:
            env["INDUHUB_INTERNAL_MQTT_BROKER"] = self.config.mqtt_broker
            env["INDUHUB_INTERNAL_MQTT_PORT"] = self.config.mqtt_port
            if self.config.mqtt_username:
                env["INDUHUB_INTERNAL_MQTT_USERNAME"] = (
                    self.config.mqtt_username
                )
            if self.config.mqtt_password:
                env["INDUHUB_INTERNAL_MQTT_PASSWORD"] = (
                    self.config.mqtt_password
                )
        return env
