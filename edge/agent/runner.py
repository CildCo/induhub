"""Container runners used to reconcile driver instances.

``CommandRunner`` only ever builds argv lists for ``podman``/``docker``; it
never goes through a shell, so values from the desired state cannot be
interpreted as commands. Env values are redacted from every recorded command
line and from error messages.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from collections.abc import Callable
from typing import Any, Protocol

CONTAINER_PREFIX = "induhub-driver-"
LABEL_MANAGED = "induhub.edge.managed"
LABEL_NODE = "induhub.edge.node"
LABEL_HASH = "induhub.edge.hash"

DEFAULT_RUNNER_TIMEOUT = 120.0
_REDACTED = "***"


class RunnerError(RuntimeError):
    """A container command failed; the message never contains secrets."""


def container_name(instance_id: int) -> str:
    return f"{CONTAINER_PREFIX}{int(instance_id)}"


def instance_hash(
    instance: dict[str, Any], env: dict[str, str]
) -> str:
    """Stable digest of the image and container environment.

    The digest is the upgrade signal: the same digest means the running
    container already matches the desired state, so it must not restart.
    """
    payload = {
        "image": str(instance.get("image") or ""),
        "env": {str(key): str(value) for key, value in env.items()},
    }
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:16]


def redact_argv(argv: list[str]) -> list[str]:
    """Return a copy of ``argv`` with env values replaced by ``***``."""
    redacted: list[str] = []
    index = 0
    while index < len(argv):
        item = str(argv[index])
        redacted.append(item)
        if item in {"-e", "--env"} and index + 1 < len(argv):
            key = str(argv[index + 1]).split("=", 1)[0]
            redacted.append(f"{key}={_REDACTED}")
            index += 2
            continue
        index += 1
    return redacted


class Runner(Protocol):
    """Container lifecycle operations the agent depends on."""

    def ensure(
        self,
        instance: dict[str, Any],
        env: dict[str, str],
        node_code: str,
    ) -> str:
        """Create or update the container; return its status."""

    def remove(self, instance_id: int) -> None:
        """Remove the container if it exists (idempotent)."""

    def list_managed(self) -> dict[int, str]:
        """Map managed instance ids to their desired-state hash."""

    def logs(self, instance_id: int, tail: int) -> list[str]:
        """Return the last ``tail`` log lines, newest last."""


class CommandRunner:
    """Run ``podman``/``docker`` commands for one edge node."""

    def __init__(
        self,
        binary: str,
        node_code: str,
        *,
        timeout: float = DEFAULT_RUNNER_TIMEOUT,
        exec: Callable[..., Any] | None = None,
        log: Callable[[list[str]], None] | None = None,
    ) -> None:
        self.binary = binary
        self.node_code = node_code
        self.timeout = timeout
        self._exec = exec or subprocess.run
        self._log = log
        self.history: list[str] = []

    def __repr__(self) -> str:
        return f"CommandRunner(binary={self.binary!r})"

    # -- command plumbing -------------------------------------------------

    def _record(self, argv: list[str]) -> None:
        safe = redact_argv(argv)
        self.history.append(" ".join(safe))
        if self._log is not None:
            self._log(safe)

    def _execute(
        self,
        argv: list[str],
        *,
        check: bool = True,
        error_verb: str | None = None,
    ) -> Any:
        self._record(argv)
        result = self._exec(
            argv,
            capture_output=True,
            text=True,
            timeout=self.timeout,
        )
        if check and result.returncode != 0:
            verb = error_verb or (argv[1] if len(argv) > 1 else "command")
            raise RunnerError(
                f"{self.binary} {verb} failed with exit code "
                f"{result.returncode}"
            )
        return result

    def _inspect_labels(self, name: str) -> dict[str, str] | None:
        result = self._execute(
            [self.binary, "inspect", "--type", "container", name],
            check=False,
        )
        if result.returncode != 0:
            return None
        try:
            data = json.loads(result.stdout)
        except (TypeError, ValueError):
            return None
        if not isinstance(data, list) or not data:
            return None
        container = data[0]
        labels = (container.get("Config") or {}).get("Labels") or {}
        if not isinstance(labels, dict):
            return None
        return {str(key): str(value) for key, value in labels.items()}

    # -- Runner protocol --------------------------------------------------

    def ensure(
        self,
        instance: dict[str, Any],
        env: dict[str, str],
        node_code: str,
    ) -> str:
        instance_id = int(instance["instance_id"])
        name = container_name(instance_id)
        digest = instance_hash(instance, env)

        labels = self._inspect_labels(name)
        if labels is not None:
            if (
                labels.get(LABEL_MANAGED) == "true"
                and labels.get(LABEL_HASH) == digest
            ):
                return "running"
            self.remove(instance_id)

        argv = [
            self.binary,
            "run",
            "-d",
            "--restart",
            "unless-stopped",
            "--name",
            name,
            "--label",
            f"{LABEL_MANAGED}=true",
            "--label",
            f"{LABEL_NODE}={node_code}",
            "--label",
            f"{LABEL_HASH}={digest}",
            "--volume",
            f"induhub-buffer-{instance_id}:/var/lib/induhub-collector",
        ]
        for key in sorted(env):
            argv.extend(["-e", f"{key}={env[key]}"])
        argv.append(str(instance.get("image") or ""))
        self._execute(argv)
        return "running"

    def remove(self, instance_id: int) -> None:
        name = container_name(instance_id)
        result = self._execute(
            [self.binary, "rm", "-f", name], check=False
        )
        if result.returncode == 0:
            return
        stderr = (result.stderr or "").lower()
        missing = (
            "no such" in stderr
            or "not found" in stderr
            or "does not exist" in stderr
            or "no container" in stderr
        )
        if not missing:
            raise RunnerError(
                f"{self.binary} rm failed with exit code "
                f"{result.returncode}"
            )

    def list_managed(self) -> dict[int, str]:
        format_string = (
            '{{.Names}}\t{{.Label "' + LABEL_HASH + '"}}'
        )
        result = self._execute(
            [
                self.binary,
                "ps",
                "-a",
                "--filter",
                f"label={LABEL_MANAGED}=true",
                "--filter",
                f"label={LABEL_NODE}={self.node_code}",
                "--format",
                format_string,
            ]
        )
        managed: dict[int, str] = {}
        for line in (result.stdout or "").splitlines():
            name, _, digest = line.partition("\t")
            name = name.strip()
            if not name.startswith(CONTAINER_PREFIX):
                continue
            suffix = name[len(CONTAINER_PREFIX) :]
            if not suffix.isdigit():
                continue
            managed[int(suffix)] = digest.strip()
        return managed

    def logs(self, instance_id: int, tail: int) -> list[str]:
        result = self._execute(
            [
                self.binary,
                "logs",
                "--tail",
                str(max(0, int(tail))),
                container_name(instance_id),
            ],
            check=False,
        )
        if result.returncode != 0:
            return []
        return (result.stdout or "").splitlines()


class NullRunner:
    """In-memory runner used by ``runner=none`` and by the tests."""

    def __init__(self) -> None:
        self.managed: dict[int, str] = {}
        self.calls: list[dict[str, Any]] = []
        self.log_lines: dict[int, list[str]] = {}

    def ensure(
        self,
        instance: dict[str, Any],
        env: dict[str, str],
        node_code: str,
    ) -> str:
        instance_id = int(instance["instance_id"])
        digest = instance_hash(instance, env)
        previous = self.managed.get(instance_id)
        if previous == digest:
            action = "ensure"
        elif previous is None:
            action = "install"
        else:
            action = "upgrade"
        self.managed[instance_id] = digest
        self.calls.append(
            {
                "action": action,
                "instance_id": instance_id,
                "hash": digest,
                "node_code": node_code,
            }
        )
        return "running"

    def remove(self, instance_id: int) -> None:
        instance_id = int(instance_id)
        existed = self.managed.pop(instance_id, None) is not None
        self.calls.append(
            {
                "action": "remove",
                "instance_id": instance_id,
                "existed": existed,
            }
        )

    def list_managed(self) -> dict[int, str]:
        return dict(self.managed)

    def logs(self, instance_id: int, tail: int) -> list[str]:
        instance_id = int(instance_id)
        self.calls.append(
            {
                "action": "logs",
                "instance_id": instance_id,
                "tail": int(tail),
            }
        )
        lines = self.log_lines.get(instance_id, [])
        return list(lines[-int(tail) :]) if tail else []


def build_runner(config: Any) -> Runner:
    """Return the runner selected by ``INDUHUB_EDGE_RUNNER``."""
    if config.runner == "none":
        return NullRunner()
    return CommandRunner(config.runner, config.edge_code)
