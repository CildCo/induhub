"""Manifests and reconciliation for per-instance custom driver hosts."""

from __future__ import annotations

from induhub.core.config import settings
from induhub.modules.driver import provisioner


class FakeClient:
    def __init__(self) -> None:
        self.pvc: list[int] = []
        self.objects: list[tuple[str, str, str]] = []
        self.scaled: list[tuple[int, int]] = []
        self.deleted: list[str] = []
        self.closed = False

    def ensure_pvc(self, instance_id: int):
        self.pvc.append(instance_id)
        return {}

    def ensure_object(self, path: str, collection: str, body: dict):
        self.objects.append((path, collection, body["kind"]))
        return {}

    def scale_deployment(self, instance_id: int, replicas: int):
        self.scaled.append((instance_id, replicas))

    def delete_path(self, path: str):
        self.deleted.append(path)

    def close(self):
        self.closed = True


def _enable(monkeypatch, enabled: bool = True) -> None:
    monkeypatch.setattr(settings, "driver_host_per_instance", enabled)
    monkeypatch.setattr(settings, "driver_host_image", "registry/driver-host:9")
    monkeypatch.setattr(settings, "driver_host_api_url", "http://induhub-api:8000")
    monkeypatch.setattr(settings, "driver_host_namespace", "induhub")
    monkeypatch.setattr(settings, "driver_host_editor_enabled", True)
    monkeypatch.setattr(settings, "driver_host_storage_size", "2Gi")


def test_build_deployment_uses_instance_scoped_identity(monkeypatch):
    _enable(monkeypatch)
    deployment = provisioner.build_deployment(
        52,
        collector_token="oc_instance",
        node_package_ids=[3, 5],
        resources={
            "cpu_request": "250m",
            "cpu_limit": "1",
            "memory_request": "256Mi",
            "memory_limit": "1Gi",
        },
    )
    name = "induhub-driver-52"
    assert deployment["metadata"]["name"] == name
    assert deployment["metadata"]["labels"][provisioner.INSTANCE_LABEL] == "52"
    pod = deployment["spec"]["template"]["spec"]
    container = pod["containers"][0]
    assert container["image"] == "registry/driver-host:9"
    assert container["resources"]["requests"]["cpu"] == "250m"
    assert container["resources"]["limits"]["memory"] == "1Gi"
    env = {item["name"]: item for item in container["env"]}
    assert env["INDUHUB_DRIVER_INSTANCE_ID"]["value"] == "52"
    assert env["INDUHUB_RED_EDITOR_BASE"]["value"] == "/red/52"
    assert "INDUHUB_RED_EDITOR_PASSWORD" not in env
    assert env["INDUHUB_COLLECTOR_TOKEN"]["value"] == "oc_instance"
    assert env["INDUHUB_NODE_PACKAGE_SET"]["value"] == "3,5"
    assert env["INDUHUB_EXTRA_NODES_DIR"]["value"] == (
        "/opt/driver-extra-runtime/node_modules"
    )
    init = pod["initContainers"][0]
    assert init["name"] == "node-packages"
    init_env = {item["name"]: item for item in init["env"]}
    assert init_env["INDUHUB_DRIVER_INSTANCE_ID"]["value"] == "52"
    assert init_env["INDUHUB_NODE_PACKAGE_SET"]["value"] == "3,5"
    assert init["image"] == "registry/driver-host:9"
    volumes = {item["name"]: item for item in pod["volumes"]}
    assert volumes["extra-nodes"] == {"name": "extra-nodes", "emptyDir": {}}
    claim = volumes["data"]
    assert claim["persistentVolumeClaim"]["claimName"] == f"{name}-data"


def test_build_deployment_falls_back_to_shared_collector_secret(monkeypatch):
    _enable(monkeypatch)
    deployment = provisioner.build_deployment(52)
    container = deployment["spec"]["template"]["spec"]["containers"][0]
    env = {item["name"]: item for item in container["env"]}
    secret = env["INDUHUB_COLLECTOR_TOKEN"]["valueFrom"]["secretKeyRef"]
    assert secret == {"name": "induhub-secrets", "key": "collector-token"}


def test_build_service_routes_editor_port(monkeypatch):
    _enable(monkeypatch)
    service = provisioner.build_service(52)
    assert service["metadata"]["name"] == "induhub-driver-52"
    assert service["spec"]["selector"]["app"] == "induhub-driver-52"
    assert service["spec"]["ports"][0]["port"] == 1880


def test_ensure_host_creates_pvc_deployment_and_service(monkeypatch):
    _enable(monkeypatch)
    client = FakeClient()
    assert provisioner.ensure_host(52, client=client)
    assert client.pvc == [52]
    assert [item[2] for item in client.objects] == ["Deployment", "Service"]
    assert not client.closed


def test_disabled_provisioner_is_a_noop(monkeypatch):
    _enable(monkeypatch, enabled=False)
    client = FakeClient()
    assert provisioner.ensure_host(52, client=client) is False
    assert client.pvc == []


def test_scale_and_remove_use_instance_paths(monkeypatch):
    _enable(monkeypatch)
    client = FakeClient()
    assert provisioner.scale_host(52, 0, client=client)
    assert client.scaled == [(52, 0)]
    assert provisioner.remove_host(52, client=client)
    assert any("deployments/induhub-driver-52" in item for item in client.deleted)
    assert any("persistentvolumeclaims/induhub-driver-52-data" in item for item in client.deleted)
