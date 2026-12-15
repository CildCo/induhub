"""Per-instance Kubernetes hosts for custom Node-RED drivers.

Each running custom driver gets its own Deployment, Service and PVC. The
control plane reconciles hosts from the driver instance table; the driver host
itself only pulls the flow for its own instance id from the collector bundle.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from induhub.core.config import settings
from induhub.core.crypto import decrypt_text
from induhub.modules.driver.models import Driver, DriverInstance

logger = logging.getLogger(__name__)

SERVICE_ACCOUNT_DIR = Path("/var/run/secrets/kubernetes.io/serviceaccount")
COMPONENT_LABEL = "induhub.io/component"
INSTANCE_LABEL = "induhub.io/driver-instance"
COMPONENT = "driver-host"
EDITOR_PORT = 1880
MANAGED_SELECTOR = f"{COMPONENT_LABEL}={COMPONENT}"


def host_name(instance_id: int) -> str:
    return f"induhub-driver-{instance_id}"


def _namespace() -> str:
    return settings.driver_host_namespace


def _labels(instance_id: int) -> dict[str, str]:
    return {
        "app": host_name(instance_id),
        COMPONENT_LABEL: COMPONENT,
        INSTANCE_LABEL: str(instance_id),
    }


def _deployments_path(instance_id: int | None = None) -> str:
    base = f"/apis/apps/v1/namespaces/{_namespace()}/deployments"
    return f"{base}/{host_name(instance_id)}" if instance_id is not None else base


def _services_path(instance_id: int | None = None) -> str:
    base = f"/api/v1/namespaces/{_namespace()}/services"
    return f"{base}/{host_name(instance_id)}" if instance_id is not None else base


def _pvc_path(instance_id: int) -> str:
    return f"/api/v1/namespaces/{_namespace()}/persistentvolumeclaims/{host_name(instance_id)}-data"


def _env(name: str, value: Any) -> dict:
    return {"name": name, "value": str(value)}


def _secret_env(name: str, key: str) -> dict:
    return {
        "name": name,
        "valueFrom": {"secretKeyRef": {"name": "induhub-secrets", "key": key}},
    }


def _collector_token_env(collector_token: str | None) -> dict:
    return (
        _env("INDUHUB_COLLECTOR_TOKEN", collector_token)
        if collector_token
        else _secret_env("INDUHUB_COLLECTOR_TOKEN", "collector-token")
    )


def build_env(
    instance_id: int,
    collector_token: str | None = None,
    node_package_ids: list[int] | None = None,
) -> list[dict]:
    token_env = _collector_token_env(collector_token)
    env = [
        _env("INDUHUB_HOST_MODE", "bundle"),
        _env("INDUHUB_DRIVER_INSTANCE_ID", instance_id),
        _env("INDUHUB_API_URL", settings.driver_host_api_url),
        token_env,
        _env("INDUHUB_INTERNAL_MQTT_BROKER", settings.driver_host_mqtt_broker),
        _env("INDUHUB_INTERNAL_MQTT_PORT", settings.driver_host_mqtt_port),
        _env("INDUHUB_INTERNAL_MQTT_CLIENT_ID", f"induhub-collector-{instance_id}"),
        _env("INDUHUB_INTERNAL_MQTT_USERNAME", "induhub-platform"),
        _secret_env("INDUHUB_INTERNAL_MQTT_PASSWORD", "mqtt-password"),
        {
            "name": "INDUHUB_COLLECTOR_OWNER",
            "valueFrom": {"fieldRef": {"fieldPath": "metadata.name"}},
        },
        _env("INDUHUB_CUSTOM_BUFFER_BYTES", settings.driver_host_buffer_bytes),
        _env("INDUHUB_CUSTOM_BUFFER_FILES", settings.driver_host_buffer_files),
        _env(
            "INDUHUB_NODE_PACKAGE_SET",
            ",".join(str(item) for item in (node_package_ids or [])),
        ),
        _env("INDUHUB_EXTRA_NODES_DIR", "/opt/driver-extra-runtime/node_modules"),
    ]
    if settings.driver_host_editor_enabled:
        env.extend(
            [
                _env("INDUHUB_RED_EDITOR", "1"),
                _env("INDUHUB_RED_EDITOR_USER", settings.driver_host_editor_user),
                _env("INDUHUB_RED_EDITOR_BASE", f"/red/{instance_id}"),
            ]
        )
    return env


def build_pvc(instance_id: int) -> dict:
    return {
        "apiVersion": "v1",
        "kind": "PersistentVolumeClaim",
        "metadata": {"name": f"{host_name(instance_id)}-data", "labels": _labels(instance_id)},
        "spec": {
            "accessModes": ["ReadWriteOnce"],
            "resources": {"requests": {"storage": settings.driver_host_storage_size}},
        },
    }


def build_deployment(
    instance_id: int,
    image: str | None = None,
    collector_token: str | None = None,
    node_package_ids: list[int] | None = None,
    resources: dict | None = None,
) -> dict:
    labels = _labels(instance_id)
    editor = settings.driver_host_editor_enabled
    image_name = image or settings.driver_host_image
    token_env = _collector_token_env(collector_token)
    limits = dict(resources or {})
    container: dict[str, Any] = {
        "name": "driver-host",
        "image": image_name,
        "imagePullPolicy": "IfNotPresent",
        "env": build_env(instance_id, collector_token, node_package_ids),
        "ports": [{"name": "http", "containerPort": EDITOR_PORT}],
        "volumeMounts": [
            {"name": "data", "mountPath": "/data"},
            {"name": "extra-nodes", "mountPath": "/opt/driver-extra-runtime"},
        ],
        "securityContext": {
            "allowPrivilegeEscalation": False,
            "capabilities": {"drop": ["ALL"]},
        },
        "resources": {
            "requests": {
                "cpu": limits.get("cpu_request") or "100m",
                "memory": limits.get("memory_request") or "128Mi",
            },
            "limits": {
                "cpu": limits.get("cpu_limit") or "500m",
                "memory": limits.get("memory_limit") or "512Mi",
            },
        },
    }
    if editor:
        container["readinessProbe"] = {
            "tcpSocket": {"port": EDITOR_PORT},
            "initialDelaySeconds": 5,
            "periodSeconds": 10,
        }
        container["livenessProbe"] = {
            "tcpSocket": {"port": EDITOR_PORT},
            "initialDelaySeconds": 20,
            "periodSeconds": 20,
        }
    return {
        "apiVersion": "apps/v1",
        "kind": "Deployment",
        "metadata": {"name": host_name(instance_id), "labels": labels},
        "spec": {
            "replicas": 1,
            "strategy": {"type": "Recreate"},
            "selector": {"matchLabels": {"app": host_name(instance_id)}},
            "template": {
                "metadata": {"labels": labels},
                "spec": {
                    "automountServiceAccountToken": False,
                    "securityContext": {
                        "runAsNonRoot": True,
                        "runAsUser": 1000,
                        "fsGroup": 1000,
                        "seccompProfile": {"type": "RuntimeDefault"},
                    },
                    "initContainers": [
                        {
                            "name": "node-packages",
                            "image": image_name,
                            "imagePullPolicy": "IfNotPresent",
                            "command": [
                                "node",
                                "/opt/driver-host/fetch-node-packages.js",
                            ],
                            "env": [
                                _env("INDUHUB_API_URL", settings.driver_host_api_url),
                                token_env,
                                _env("INDUHUB_DRIVER_INSTANCE_ID", instance_id),
                                _env(
                                    "INDUHUB_NODE_PACKAGE_SET",
                                    ",".join(
                                        str(item)
                                        for item in (node_package_ids or [])
                                    ),
                                ),
                                _env(
                                    "INDUHUB_NODE_PACKAGE_DIR",
                                    "/opt/driver-extra-runtime",
                                ),
                            ],
                            "volumeMounts": [
                                {
                                    "name": "extra-nodes",
                                    "mountPath": "/opt/driver-extra-runtime",
                                }
                            ],
                            "securityContext": {
                                "allowPrivilegeEscalation": False,
                                "capabilities": {"drop": ["ALL"]},
                            },
                        }
                    ],
                    "containers": [container],
                    "volumes": [
                        {
                            "name": "data",
                            "persistentVolumeClaim": {
                                "claimName": f"{host_name(instance_id)}-data"
                            },
                        },
                        {"name": "extra-nodes", "emptyDir": {}},
                    ],
                },
            },
        },
    }


def build_service(instance_id: int) -> dict:
    return {
        "apiVersion": "v1",
        "kind": "Service",
        "metadata": {"name": host_name(instance_id), "labels": _labels(instance_id)},
        "spec": {
            "selector": {"app": host_name(instance_id)},
            "ports": [
                {"name": "http", "port": EDITOR_PORT, "targetPort": EDITOR_PORT}
            ],
        },
    }


class KubeClient:
    def __init__(
        self,
        base_url: str,
        token: str,
        ca_file: str | None = None,
        timeout: float = 10.0,
    ) -> None:
        verify: str | bool = ca_file if ca_file else True
        self._http = httpx.Client(
            base_url=base_url,
            headers={"Authorization": f"Bearer {token}"},
            verify=verify,
            timeout=timeout,
        )

    def close(self) -> None:
        self._http.close()

    def request(
        self,
        method: str,
        path: str,
        body: dict | None = None,
        *,
        patch: bool = False,
        params: dict | None = None,
    ) -> dict | None:
        headers = {"Content-Type": "application/merge-patch+json"} if patch else None
        response = self._http.request(
            method, path, json=body, headers=headers, params=params
        )
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return response.json() if response.content else {}

    def ensure_object(self, path: str, collection: str, body: dict) -> dict | None:
        existing = self.request("GET", path)
        if existing is not None:
            return self.request("PATCH", path, body, patch=True)
        try:
            return self.request("POST", collection, body)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 409:
                raise
        return self.request("PATCH", path, body, patch=True)

    def ensure_pvc(self, instance_id: int) -> dict | None:
        path = _pvc_path(instance_id)
        existing = self.request("GET", path)
        if existing is not None:
            return existing
        collection = f"/api/v1/namespaces/{_namespace()}/persistentvolumeclaims"
        try:
            return self.request("POST", collection, build_pvc(instance_id))
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 409:
                raise
            return self.request("GET", path)

    def scale_deployment(self, instance_id: int, replicas: int) -> None:
        self.request(
            "PATCH",
            _deployments_path(instance_id),
            {"spec": {"replicas": replicas}},
            patch=True,
        )

    def roll_deployment(self, instance_id: int, revision: str) -> None:
        self.request(
            "PATCH",
            _deployments_path(instance_id),
            {
                "spec": {
                    "template": {
                        "metadata": {
                            "annotations": {
                                "induhub.io/package-revision": revision
                            }
                        }
                    }
                }
            },
            patch=True,
        )

    def delete_path(self, path: str) -> None:
        self.request("DELETE", path)

    def list_managed_deployments(self) -> list[dict]:
        data = self.request(
            "GET", _deployments_path(), params={"labelSelector": MANAGED_SELECTOR}
        )
        return list((data or {}).get("items") or [])


def _client() -> KubeClient | None:
    token_file = SERVICE_ACCOUNT_DIR / "token"
    if not token_file.is_file():
        logger.warning("per-instance driver hosts enabled but no service account token")
        return None
    ca_file = SERVICE_ACCOUNT_DIR / "ca.crt"
    return KubeClient(
        "https://kubernetes.default.svc",
        token_file.read_text(encoding="utf-8").strip(),
        str(ca_file) if ca_file.is_file() else None,
    )


def ensure_host(
    instance_id: int,
    collector_token: str | None = None,
    node_package_ids: list[int] | None = None,
    resources: dict | None = None,
    client: KubeClient | None = None,
) -> bool:
    if not settings.driver_host_per_instance:
        return False
    owned = client is None
    client = client or _client()
    if client is None:
        return False
    try:
        client.ensure_pvc(instance_id)
        client.ensure_object(
            _deployments_path(instance_id),
            _deployments_path(),
            build_deployment(
                instance_id,
                collector_token=collector_token,
                node_package_ids=node_package_ids,
                resources=resources,
            ),
        )
        client.ensure_object(
            _services_path(instance_id),
            _services_path(),
            build_service(instance_id),
        )
        return True
    except Exception:
        logger.exception("provision driver host %s failed", instance_id)
        return False
    finally:
        if owned:
            client.close()


def scale_host(
    instance_id: int, replicas: int, client: KubeClient | None = None
) -> bool:
    if not settings.driver_host_per_instance:
        return False
    owned = client is None
    client = client or _client()
    if client is None:
        return False
    try:
        client.scale_deployment(instance_id, replicas)
        return True
    except Exception:
        logger.exception("scale driver host %s failed", instance_id)
        return False
    finally:
        if owned:
            client.close()


def roll_host(instance_id: int, client: KubeClient | None = None) -> bool:
    """Restart a host so it reloads its approved node package set."""
    if not settings.driver_host_per_instance:
        return False
    owned = client is None
    client = client or _client()
    if client is None:
        return False
    try:
        client.roll_deployment(
            instance_id, datetime.now(UTC).isoformat()
        )
        return True
    except Exception:
        logger.exception("roll driver host %s failed", instance_id)
        return False
    finally:
        if owned:
            client.close()


def remove_host(
    instance_id: int,
    *,
    delete_storage: bool = True,
    client: KubeClient | None = None,
) -> bool:
    if not settings.driver_host_per_instance:
        return False
    owned = client is None
    client = client or _client()
    if client is None:
        return False
    try:
        client.delete_path(_deployments_path(instance_id))
        client.delete_path(_services_path(instance_id))
        if delete_storage:
            client.delete_path(_pvc_path(instance_id))
        return True
    except Exception:
        logger.exception("remove driver host %s failed", instance_id)
        return False
    finally:
        if owned:
            client.close()


def reconcile(db: Session, client: KubeClient | None = None) -> dict:
    if not settings.driver_host_per_instance:
        return {"enabled": False, "instances": 0, "removed": 0}
    owned = client is None
    client = client or _client()
    if client is None:
        return {"enabled": True, "instances": 0, "removed": 0}
    created = scaled = removed = 0
    try:
        rows = db.scalars(
            select(DriverInstance)
            .join(Driver, Driver.id == DriverInstance.driver_id)
            .where(Driver.protocol == "custom", DriverInstance.runtime == "node-red")
        ).all()
        live_ids = {int(row.id) for row in rows}
        for instance in rows:
            token = None
            if instance.collector_token_cipher:
                try:
                    token = decrypt_text(instance.collector_token_cipher)
                except Exception:
                    logger.exception("decrypt collector token for %s failed", instance.id)
            if instance.status == "running":
                if not token:
                    logger.warning(
                        "skip driver host %s: collector token unavailable", instance.id
                    )
                    continue
                if ensure_host(
                    int(instance.id),
                    collector_token=token,
                    node_package_ids=list(instance.node_package_ids or []),
                    resources=dict(instance.resources or {}),
                    client=client,
                ):
                    created += 1
            elif scale_host(int(instance.id), 0, client=client):
                scaled += 1
        for deployment in client.list_managed_deployments():
            labels = deployment.get("metadata", {}).get("labels") or {}
            try:
                instance_id = int(labels.get(INSTANCE_LABEL) or 0)
            except (TypeError, ValueError):
                instance_id = 0
            if instance_id and instance_id not in live_ids:
                if remove_host(instance_id, delete_storage=True, client=client):
                    removed += 1
        return {
            "enabled": True,
            "instances": len(rows),
            "ensured": created,
            "scaled": scaled,
            "removed": removed,
        }
    finally:
        if owned:
            client.close()
