"""Per-site supervisor for multiple collector workers."""

from __future__ import annotations

import json
import logging
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import Request, urlopen

from induhub.collector.config import supervisor_instances

logger = logging.getLogger("induhub.collector.supervisor")


def fetch_instance_token(
    instance_id: int, environ: dict[str, str] | None = None
) -> str | None:
    """Fetch the per-instance credential using the bootstrap token."""
    env = os.environ if environ is None else environ
    api_url = (env.get("INDUHUB_API_URL") or "").rstrip("/")
    bootstrap = (
        env.get("INDUHUB_COLLECTOR_BOOTSTRAP_TOKEN")
        or env.get("INDUHUB_COLLECTOR_TOKEN")
        or ""
    ).strip()
    if not api_url or not bootstrap:
        return None
    request = Request(
        f"{api_url}/internal/collector-credential?instance_id={instance_id}",
        headers={"X-Collector-Token": bootstrap},
    )
    try:
        with urlopen(request, timeout=5) as response:
            payload = json.load(response)
    except Exception as exc:
        logger.warning(
            "collector credential fetch failed for instance %s: %s",
            instance_id,
            exc,
        )
        return None
    token = str(payload.get("token") or "").strip()
    return token or None


def instance_buffer_path(base_path: str, instance_id: int) -> str:
    if not base_path.strip():
        return ""
    path = Path(base_path.strip())
    return str(path.with_name(f"{path.stem}-{instance_id}{path.suffix}"))


def fetch_active_instances(
    environ: dict[str, str] | None = None,
) -> set[int] | None:
    """Active instance ids reported by the API, or None when discovery fails."""
    env = os.environ if environ is None else environ
    api_url = (env.get("INDUHUB_API_URL") or "").rstrip("/")
    bootstrap = (
        env.get("INDUHUB_COLLECTOR_BOOTSTRAP_TOKEN")
        or env.get("INDUHUB_COLLECTOR_TOKEN")
        or ""
    ).strip()
    if not api_url or not bootstrap:
        return None
    request = Request(
        f"{api_url}/internal/collector-instances",
        headers={"X-Collector-Token": bootstrap},
    )
    try:
        with urlopen(request, timeout=5) as response:
            payload = json.load(response)
    except Exception as exc:
        logger.warning("collector instance discovery failed: %s", exc)
        return None
    items = payload.get("items")
    if not isinstance(items, list):
        return None
    instances: set[int] = set()
    for item in items:
        try:
            value = int(item)
        except (TypeError, ValueError):
            continue
        if value > 0:
            instances.add(value)
    return instances


def run_supervisor() -> None:
    static_instances = set(supervisor_instances())
    active: set[int] | None = static_instances
    stop = False

    def _stop(signum, _frame) -> None:
        nonlocal stop
        stop = True

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)

    base_env = dict(os.environ)
    base_env.pop("INDUHUB_COLLECTOR_INSTANCES", None)
    children: dict[int, subprocess.Popen] = {}
    stopping: dict[int, float] = {}
    last_discovery = 0.0
    discovery_interval = 10.0
    while not stop:
        now = time.monotonic()
        if now - last_discovery >= discovery_interval:
            discovered = fetch_active_instances(base_env)
            if discovered is not None:
                if discovered != active:
                    logger.info(
                        "collector instances active: %s",
                        sorted(discovered) or "none",
                    )
                active = discovered
            last_discovery = now
        instances = sorted(active or set())

        for instance_id in instances:
            child = children.get(instance_id)
            if child is not None and child.poll() is None:
                continue
            env = dict(base_env)
            env["INDUHUB_DRIVER_INSTANCE_ID"] = str(instance_id)
            buffer_path = instance_buffer_path(
                base_env.get("INDUHUB_COLLECTOR_BUFFER_PATH") or "", instance_id
            )
            if buffer_path:
                env["INDUHUB_COLLECTOR_BUFFER_PATH"] = buffer_path
            token = fetch_instance_token(instance_id, base_env)
            if token:
                env["INDUHUB_COLLECTOR_TOKEN"] = token
            children[instance_id] = subprocess.Popen(
                [sys.executable, "-m", "induhub.collector"],
                env=env,
            )
            stopping.pop(instance_id, None)
            logger.info("collector worker %s started", instance_id)

        for instance_id, child in list(children.items()):
            if instance_id in instances:
                continue
            if child.poll() is None:
                if instance_id not in stopping:
                    stopping[instance_id] = now
                    child.terminate()
                    logger.info(
                        "collector worker %s stopping (instance inactive)",
                        instance_id,
                    )
                elif now - stopping[instance_id] > 10:
                    child.kill()
            else:
                children.pop(instance_id, None)
                stopping.pop(instance_id, None)

        time.sleep(2)
    for child in children.values():
        if child.poll() is None:
            child.terminate()
    for child in children.values():
        try:
            child.wait(timeout=10)
        except subprocess.TimeoutExpired:
            child.kill()
