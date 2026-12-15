"""Tests for the reference edge agent package."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from edge.agent.agent import Agent
from edge.agent.client import EdgeClient
from edge.agent.config import Config, ConfigError
from edge.agent.runner import (
    CommandRunner,
    NullRunner,
    RunnerError,
    instance_hash,
)
from edge.agent.state import StateCache

API_URL = "http://edge.test/api/v1"
EDGE_CODE = "edge-1"
EDGE_TOKEN = "secret-node-token"


def _instance(
    instance_id: int = 1,
    *,
    status: str = "running",
    env: dict[str, str] | None = None,
    image: str = "induhub/driver-host:http-pull-1.0.0",
) -> dict[str, Any]:
    return {
        "instance_id": instance_id,
        "name": f"instance-{instance_id}",
        "driver_code": "http-pull",
        "driver_version": "1.0.0",
        "image": image,
        "status": status,
        "config": {},
        "env": dict(env or {}),
    }


class FakeAPI:
    """httpx.MockTransport handler with request capture and failure knobs."""

    def __init__(
        self,
        desired: dict[str, Any] | None = None,
        tasks: dict[str, Any] | None = None,
    ) -> None:
        self.desired = desired or {"revision": 1, "instances": []}
        self.tasks = tasks or {"items": []}
        self.fail_heartbeat = False
        self.fail_desired = False
        self.requests: list[dict[str, Any]] = []
        self.transport = httpx.MockTransport(self._handle)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        body = None
        if request.content:
            try:
                body = json.loads(request.content)
            except ValueError:
                body = None
        path = request.url.path
        self.requests.append(
            {
                "method": request.method,
                "path": path,
                "params": dict(request.url.params),
                "json": body,
                "headers": dict(request.headers),
            }
        )

        if path.endswith("/heartbeat"):
            if self.fail_heartbeat:
                return httpx.Response(500, json={"code": "BOOM"})
            return httpx.Response(
                200,
                json={
                    "revision": self.desired.get("revision", 1),
                    "status": "online",
                },
            )
        if path.endswith("/desired-state"):
            if self.fail_desired:
                return httpx.Response(500, json={"code": "BOOM"})
            return httpx.Response(200, json=self.desired)
        if path.endswith("/tasks"):
            return httpx.Response(200, json=self.tasks)
        if path.endswith("/report"):
            return httpx.Response(
                200,
                json={
                    "task_id": (body or {}).get("task_id"),
                    "instance_status": "running",
                },
            )
        if path.endswith("/logs"):
            return httpx.Response(
                200, json={"stored": len((body or {}).get("lines", []))}
            )
        return httpx.Response(404, json={"code": "NOT_FOUND"})

    def of(self, suffix: str) -> list[dict[str, Any]]:
        return [
            request
            for request in self.requests
            if request["path"].endswith(suffix)
        ]


def _make_config(tmp_path: Any, **overrides: Any) -> Config:
    values: dict[str, Any] = {
        "api_url": API_URL,
        "edge_code": EDGE_CODE,
        "edge_token": EDGE_TOKEN,
        "runner": "none",
        "state_dir": tmp_path,
        "interval": 1,
        "log_lines": 100,
    }
    values.update(overrides)
    return Config(**values)


def _make_agent(
    tmp_path: Any,
    api: FakeAPI,
    runner: Any | None = None,
    *,
    log: Any | None = None,
    **config_overrides: Any,
) -> Agent:
    config = _make_config(tmp_path, **config_overrides)
    client = EdgeClient(
        config.api_url,
        config.edge_code,
        config.edge_token,
        transport=api.transport,
    )
    return Agent(
        config,
        client,
        runner if runner is not None else NullRunner(),
        StateCache(tmp_path / "state.json"),
        log=log or (lambda *args, **kwargs: None),
    )


# --- reconciliation ------------------------------------------------------


def test_install_happens_once_across_two_ticks(tmp_path):
    api = FakeAPI(
        desired={"revision": 1, "instances": [_instance(env={"A": "1"})]}
    )
    runner = NullRunner()
    agent = _make_agent(tmp_path, api, runner)

    agent.tick()
    agent.tick()

    installs = [call for call in runner.calls if call["action"] == "install"]
    assert len(installs) == 1
    assert runner.managed == {1: installs[0]["hash"]}
    # The second tick sees the same hash and must not recreate it.
    assert not any(
        call["action"] == "upgrade" for call in runner.calls
    )


def test_revision_change_recreates_container(tmp_path):
    api = FakeAPI(
        desired={"revision": 1, "instances": [_instance(env={"A": "1"})]}
    )
    runner = NullRunner()
    agent = _make_agent(tmp_path, api, runner)

    agent.tick()
    first_hash = runner.managed[1]

    api.desired = {
        "revision": 2,
        "instances": [_instance(env={"A": "2"})],
    }
    agent.tick()

    assert runner.managed[1] != first_hash
    upgrades = [call for call in runner.calls if call["action"] == "upgrade"]
    assert len(upgrades) == 1
    assert upgrades[0]["hash"] == runner.managed[1]


def test_instance_absent_from_desired_state_is_removed(tmp_path):
    api = FakeAPI(
        desired={"revision": 1, "instances": [_instance()]}
    )
    runner = NullRunner()
    agent = _make_agent(tmp_path, api, runner)

    agent.tick()
    assert runner.managed

    api.desired = {"revision": 2, "instances": []}
    agent.tick()

    assert runner.managed == {}
    removals = [call for call in runner.calls if call["action"] == "remove"]
    assert removals == [
        {"action": "remove", "instance_id": 1, "existed": True}
    ]


def test_desired_stopped_instance_is_removed(tmp_path):
    api = FakeAPI(
        desired={"revision": 1, "instances": [_instance()]}
    )
    runner = NullRunner()
    agent = _make_agent(tmp_path, api, runner)

    agent.tick()
    api.desired = {
        "revision": 2,
        "instances": [_instance(status="stopped")],
    }
    agent.tick()

    assert runner.managed == {}
    assert any(
        call["action"] == "remove" for call in runner.calls
    )


def test_offline_agent_keeps_reconciling_from_cache(tmp_path):
    api = FakeAPI(
        desired={"revision": 7, "instances": [_instance()]}
    )
    agent = _make_agent(tmp_path, api, NullRunner())
    agent.tick()

    api.fail_heartbeat = True
    api.fail_desired = True

    # A fresh runner/agent simulates a restart while the API is still down.
    runner = NullRunner()
    restarted = _make_agent(tmp_path, api, runner)
    restarted.tick()

    assert runner.managed, "desired state should come from state.json"
    cached = StateCache(tmp_path / "state.json").load()
    assert cached is not None
    assert cached["revision"] == 7
    assert cached["instances"][0]["instance_id"] == 1


# --- tasks ---------------------------------------------------------------


def _task(
    task_id: int = 5, action: str = "install", instance_id: int = 1
) -> dict[str, Any]:
    return {
        "id": task_id,
        "instance_id": instance_id,
        "action": action,
        "status": "pending",
        "created_at": "2026-11-25T00:00:00Z",
    }


def test_task_reports_running_then_succeeded(tmp_path):
    api = FakeAPI(
        desired={"revision": 1, "instances": [_instance()]},
        tasks={"items": [_task(action="install")]},
    )
    runner = NullRunner()
    agent = _make_agent(tmp_path, api, runner)

    agent.tick()

    reports = api.of("/report")
    assert [report["json"]["status"] for report in reports] == [
        "running",
        "succeeded",
    ]
    assert all(report["json"]["task_id"] == 5 for report in reports)
    assert runner.managed


def test_task_failure_reports_failed_with_error(tmp_path):
    class FailingRunner(NullRunner):
        def ensure(self, instance, env, node_code):
            raise RunnerError("podman run failed with exit code 125")

    api = FakeAPI(
        desired={"revision": 1, "instances": [_instance()]},
        tasks={"items": [_task(action="install")]},
    )
    agent = _make_agent(tmp_path, api, FailingRunner())

    agent.tick()

    reports = api.of("/report")
    assert [report["json"]["status"] for report in reports] == [
        "running",
        "failed",
    ]
    assert "125" in reports[-1]["json"]["error"]


def test_stop_task_removes_container(tmp_path):
    api = FakeAPI(
        desired={"revision": 1, "instances": [_instance()]},
        tasks={"items": [_task(action="stop")]},
    )
    runner = NullRunner()
    agent = _make_agent(tmp_path, api, runner)

    agent.tick()

    assert runner.managed == {}
    reports = api.of("/report")
    assert [report["json"]["status"] for report in reports] == [
        "running",
        "succeeded",
    ]


# --- logs ----------------------------------------------------------------


def test_logs_post_at_most_one_batch_per_tick(tmp_path):
    api = FakeAPI(
        desired={
            "revision": 1,
            "instances": [_instance(1), _instance(2)],
        }
    )
    runner = NullRunner()
    runner.log_lines = {1: ["a-1", "a-2"], 2: ["b-1"]}
    agent = _make_agent(tmp_path, api, runner)

    agent.tick()
    first_tick = api.of("/logs")
    assert len(first_tick) == 1
    assert first_tick[0]["json"] == {
        "instance_id": 1,
        "lines": ["a-1", "a-2"],
    }

    agent.tick()
    second_tick = api.of("/logs")[len(first_tick) :]
    assert len(second_tick) == 1
    assert second_tick[0]["json"] == {
        "instance_id": 2,
        "lines": ["b-1"],
    }
    log_calls = [
        call for call in runner.calls if call["action"] == "logs"
    ]
    assert [call["tail"] for call in log_calls] == [100, 100]


# --- command runner safety ----------------------------------------------


class _Result:
    def __init__(
        self,
        returncode: int = 0,
        stdout: str = "",
        stderr: str = "",
    ) -> None:
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def test_command_runner_never_leaks_secrets(tmp_path):
    commands: list[list[str]] = []
    logged: list[list[str]] = []

    def fake_exec(argv, **kwargs):
        commands.append(list(argv))
        if len(argv) > 1 and argv[1] == "inspect":
            return _Result(1, "", "Error: no such object")
        return _Result(0, "", "")

    runner = CommandRunner(
        "podman", EDGE_CODE, exec=fake_exec, log=logged.append
    )
    env = {
        "INDUHUB_INTERNAL_MQTT_PASSWORD": "hunter2-secret",
        "INDUHUB_INTERNAL_MQTT_USERNAME": "iot",
    }
    instance = {
        "instance_id": 7,
        "image": "induhub/driver-host:test",
    }

    runner.ensure(instance, env, EDGE_CODE)

    run_command = next(
        command
        for command in commands
        if len(command) > 1 and command[1] == "run"
    )
    assert "INDUHUB_INTERNAL_MQTT_PASSWORD=hunter2-secret" in run_command
    assert "induhub-driver-7" in run_command

    assert "hunter2-secret" not in repr(runner)
    assert "hunter2-secret" not in "\n".join(runner.history)
    assert "hunter2-secret" not in json.dumps(logged, default=str)
    assert any(
        "INDUHUB_INTERNAL_MQTT_PASSWORD=***" in line
        for line in runner.history
    )


def test_command_runner_skips_unchanged_container():
    instance = {"instance_id": 3, "image": "img:1"}
    env = {"A": "1"}
    digest = instance_hash(instance, env)
    commands: list[list[str]] = []

    def fake_exec(argv, **kwargs):
        commands.append(list(argv))
        if len(argv) > 1 and argv[1] == "inspect":
            return _Result(
                0,
                json.dumps(
                    [
                        {
                            "Config": {
                                "Labels": {
                                    "induhub.edge.managed": "true",
                                    "induhub.edge.node": EDGE_CODE,
                                    "induhub.edge.hash": digest,
                                }
                            }
                        }
                    ]
                ),
            )
        return _Result(0, "", "")

    runner = CommandRunner("podman", EDGE_CODE, exec=fake_exec)
    assert runner.ensure(instance, env, EDGE_CODE) == "running"
    assert not any(
        command[1] == "run"
        for command in commands
        if len(command) > 1
    )


# --- config --------------------------------------------------------------


def test_config_defaults_and_validation():
    config = Config.from_env(
        {
            "INDUHUB_API_URL": "http://host:8000/api/v1/",
            "INDUHUB_EDGE_CODE": "edge-a",
            "INDUHUB_EDGE_TOKEN": "token",
        }
    )
    assert config.api_url == "http://host:8000/api/v1"
    assert config.runner == "podman"
    assert config.state_dir.as_posix() == "/var/lib/induhub-edge"
    assert config.interval == 15
    assert config.log_lines == 100
    assert "token" not in repr(config)

    with pytest.raises(ConfigError):
        Config.from_env(
            {
                "INDUHUB_EDGE_CODE": "edge-a",
                "INDUHUB_EDGE_TOKEN": "token",
            }
        )
    with pytest.raises(ConfigError):
        Config.from_env(
            {
                "INDUHUB_API_URL": "http://host/api/v1",
                "INDUHUB_EDGE_CODE": "edge-a",
                "INDUHUB_EDGE_TOKEN": "token",
                "INDUHUB_EDGE_RUNNER": "rkt",
            }
        )
    with pytest.raises(ConfigError):
        Config.from_env(
            {
                "INDUHUB_API_URL": "host:8000/api/v1",
                "INDUHUB_EDGE_CODE": "edge-a",
                "INDUHUB_EDGE_TOKEN": "token",
            }
        )


def test_container_env_injects_bundle_runtime_credentials(tmp_path):
    agent = _make_agent(
        tmp_path,
        FakeAPI(),
        collector_token="collector-token",
        mqtt_broker="mqtt.internal",
        mqtt_username="platform",
        mqtt_password="secret",
    )
    env = agent._container_env(
        {"instance_id": 7, "env": {"INDUHUB_CUSTOM": "1"}}
    )
    assert env["INDUHUB_CUSTOM"] == "1"
    assert env["INDUHUB_HOST_MODE"] == "bundle"
    assert env["INDUHUB_API_URL"] == API_URL
    assert env["INDUHUB_COLLECTOR_TOKEN"] == "collector-token"
    assert env["INDUHUB_INTERNAL_MQTT_BROKER"] == "mqtt.internal"
    assert env["INDUHUB_INTERNAL_MQTT_USERNAME"] == "platform"
    assert env["INDUHUB_INTERNAL_MQTT_PASSWORD"] == "secret"
    assert env["INDUHUB_COLLECTOR_BUFFER_PATH"] == (
        "/var/lib/induhub-collector/buffer.sqlite3"
    )
