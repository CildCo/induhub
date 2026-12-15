"""Offline Node-RED node package upload, review and assignment."""

from __future__ import annotations

import io
import json
import tarfile

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from induhub.core.config import settings


def _bundle(
    name: str = "node-red-contrib-demo",
    version: str = "1.0.0",
    node_red: bool = True,
) -> bytes:
    package = {"name": name, "version": version, "main": "demo.js"}
    if node_red:
        package["node-red"] = {"nodes": {"demo": "demo.js"}}
    files = {
        f"node_modules/{name}/package.json": json.dumps(package).encode(),
        f"node_modules/{name}/demo.js": b"module.exports = function (RED) {};\n",
    }
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for path, data in files.items():
            info = tarfile.TarInfo(path)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def _custom_instance(client, auth_headers):
    client.post("/api/v1/collector-catalog/ensure", headers=auth_headers)
    drivers = client.get("/api/v1/drivers", headers=auth_headers).json()["items"]
    driver = next(item for item in drivers if item["code"] == "custom-node-red")
    response = client.post(
        "/api/v1/driver-instances",
        headers=auth_headers,
        json={
            "driver_id": driver["id"],
            "name": "Node package host",
            "device_code": "NODE-PKG",
            "runtime": "node-red",
            "config": {"device_code": "NODE-PKG"},
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def _signing_key(tmp_path, monkeypatch):
    key = Ed25519PrivateKey.generate()
    path = tmp_path / "node-package.key"
    path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    monkeypatch.setattr(settings, "node_package_signing_key_file", str(path))
    monkeypatch.setattr(settings, "ota_signing_key_file", None)


def _upload(client, auth_headers, data: bytes, filename="demo.tar.gz"):
    return client.post(
        "/api/v1/node-packages",
        params={"filename": filename},
        headers={**auth_headers, "Content-Type": "application/octet-stream"},
        content=data,
    )


def test_node_package_upload_approve_and_assign(
    client, auth_headers, tmp_path, monkeypatch
):
    _signing_key(tmp_path, monkeypatch)
    data = _bundle()
    uploaded = _upload(client, auth_headers, data)
    assert uploaded.status_code == 201, uploaded.text
    package = uploaded.json()
    assert package["status"] == "pending"
    assert package["manifest"]["node_packages"] == 1
    duplicate = _upload(client, auth_headers, data)
    assert duplicate.status_code == 409
    approved = client.post(
        f"/api/v1/node-packages/{package['id']}/approve", headers=auth_headers
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"
    instance = _custom_instance(client, auth_headers)
    assigned = client.put(
        f"/api/v1/driver-instances/{instance['id']}/node-packages",
        headers=auth_headers,
        json={"package_ids": [package["id"]]},
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["node_package_ids"] == [package["id"]]
    listing = client.get(
        f"/api/v1/driver-instances/{instance['id']}/node-packages",
        headers=auth_headers,
    )
    assert listing.status_code == 200
    assert listing.json()["assigned"] == [package["id"]]
    assert listing.json()["available"][0]["name"] == "node-red-contrib-demo"
    token = {"X-Collector-Token": instance["collector_token"]}
    manifest = client.get(
        "/api/v1/internal/node-packages",
        params={"instance_id": instance["id"]},
        headers=token,
    )
    assert manifest.status_code == 200, manifest.text
    body = manifest.json()
    assert body["public_key_pem"].startswith("-----BEGIN PUBLIC KEY-----")
    assert body["packages"][0]["name"] == "node-red-contrib-demo"
    download = client.get(
        f"/api/v1/internal/node-packages/{package['id']}/bundle",
        params={"instance_id": instance["id"]},
        headers=token,
    )
    assert download.status_code == 200
    assert download.content == data
    rejected_shared = client.get(
        "/api/v1/internal/node-packages",
        params={"instance_id": instance["id"]},
        headers={"X-Collector-Token": settings.collector_token},
    )
    assert rejected_shared.status_code == 403


def test_node_package_rejects_invalid_archives(client, auth_headers, tmp_path, monkeypatch):
    _signing_key(tmp_path, monkeypatch)
    missing_nodes = _upload(
        client, auth_headers, _bundle(name="plain", node_red=False)
    )
    assert missing_nodes.status_code == 422
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        info = tarfile.TarInfo("../outside")
        info.size = 1
        archive.addfile(info, io.BytesIO(b"x"))
    traversal = _upload(client, auth_headers, buffer.getvalue())
    assert traversal.status_code == 422
    assert "非法路径" in traversal.text


def test_node_package_cannot_assign_unapproved(
    client, auth_headers, tmp_path, monkeypatch
):
    _signing_key(tmp_path, monkeypatch)
    uploaded = _upload(client, auth_headers, _bundle()).json()
    instance = _custom_instance(client, auth_headers)
    assigned = client.put(
        f"/api/v1/driver-instances/{instance['id']}/node-packages",
        headers=auth_headers,
        json={"package_ids": [uploaded["id"]]},
    )
    assert assigned.status_code == 422
