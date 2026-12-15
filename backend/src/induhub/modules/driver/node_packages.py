"""Upload, review, sign and assign offline Node-RED node packages."""

from __future__ import annotations

import hashlib
import io
import json
import re
import tarfile
from datetime import UTC, datetime
from pathlib import PurePosixPath

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from induhub.core.config import settings
from induhub.core.errors import AppError
from induhub.core.principal import Principal
from induhub.modules.driver import provisioner
from induhub.modules.driver import service as driver_service
from induhub.modules.driver.models import Driver, DriverInstance
from induhub.modules.driver.node_package_models import (
    NodePackage,
    NodePackageBundle,
)
from induhub.modules.ota.signing import load_signing_key, sign_digest

PACKAGE_JSON_RE = re.compile(r"^node_modules/(?:@[^/]+/)?[^/]+/package\.json$")
MAX_MEMBERS = 20000


def _bad(message: str, **details) -> AppError:
    return AppError("VALID_NODE_PACKAGE", message, status_code=422, details=details)


def _now() -> datetime:
    return datetime.now(UTC)


def _signing_key_path() -> str | None:
    return settings.node_package_signing_key_file or settings.ota_signing_key_file


def _inspect_bundle(data: bytes) -> tuple[dict, list[dict]]:
    if not data:
        raise _bad("节点包文件为空")
    if len(data) > settings.node_package_max_bytes:
        raise _bad("节点包超过大小限制")
    try:
        archive = tarfile.open(fileobj=io.BytesIO(data), mode="r:gz")
    except (tarfile.TarError, OSError, EOFError) as exc:
        raise _bad("节点包必须是有效的 tar.gz") from exc
    packages: list[dict] = []
    total = 0
    with archive:
        members = archive.getmembers()
        if len(members) > MAX_MEMBERS:
            raise _bad("节点包文件数量超过限制")
        for member in members:
            path = PurePosixPath(member.name)
            if path.is_absolute() or ".." in path.parts:
                raise _bad("节点包包含非法路径", path=member.name)
            if member.issym() or member.islnk() or member.isdev() or member.isfifo():
                raise _bad("节点包不能包含链接或设备文件", path=member.name)
            total += max(0, member.size)
            if total > settings.node_package_max_bytes * 4:
                raise _bad("节点包解压后超过大小限制")
            if not (member.isfile() and PACKAGE_JSON_RE.match(member.name)):
                continue
            extracted = archive.extractfile(member)
            if extracted is None:
                continue
            raw = extracted.read(1024 * 1024)
            try:
                manifest = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise _bad("package.json 不是有效 JSON", path=member.name) from exc
            name = manifest.get("name")
            version = manifest.get("version")
            if not isinstance(name, str) or not name.strip():
                raise _bad("package.json 缺少包名", path=member.name)
            if not isinstance(version, str) or not version.strip():
                raise _bad("package.json 缺少版本", path=member.name)
            packages.append(
                {
                    "name": name.strip()[:128],
                    "version": version.strip()[:64],
                    "has_nodes": isinstance(manifest.get("node-red"), dict),
                    "main": str(manifest.get("main") or "")[:255],
                }
            )
    if not packages:
        raise _bad("节点包必须包含 node_modules/<package>/package.json")
    node_packages = [item for item in packages if item["has_nodes"]]
    if not node_packages:
        raise _bad("至少需要一个声明 node-red 节点的包")
    primary = node_packages[0]
    manifest = {"packages": packages, "node_packages": len(node_packages)}
    return primary, manifest


def upload_package(
    db: Session, principal: Principal, filename: str, data: bytes
) -> NodePackage:
    primary, manifest = _inspect_bundle(data)
    clean_name = (filename or "bundle.tar.gz").replace("\\", "/").split("/")[-1]
    package = NodePackage(
        tenant_id=principal.tenant_id,
        name=primary["name"],
        version=primary["version"],
        filename=clean_name[:255],
        size=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        status="pending",
        manifest=manifest,
        uploaded_by=principal.user_id,
        uploaded_at=_now(),
    )
    db.add(package)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise AppError(
            "CONFLICT_NODE_PACKAGE", "同名同版本节点包已存在", status_code=409
        ) from None
    db.add(NodePackageBundle(package_id=package.id, data=data))
    db.commit()
    db.refresh(package)
    return package


def list_packages(db: Session, tenant_id: int) -> list[NodePackage]:
    return list(
        db.scalars(
            select(NodePackage)
            .where(NodePackage.tenant_id == tenant_id)
            .order_by(NodePackage.id.desc())
        ).all()
    )


def get_package(db: Session, tenant_id: int, package_id: int) -> NodePackage:
    package = db.get(NodePackage, package_id)
    if package is None or package.tenant_id != tenant_id:
        raise AppError("NOT_FOUND_NODE_PACKAGE", "节点包不存在", status_code=404)
    return package


def _roll_assigned(db: Session, package_id: int) -> None:
    instances = db.scalars(
        select(DriverInstance).where(DriverInstance.runtime == "node-red")
    ).all()
    for instance in instances:
        ids = {int(item) for item in (instance.node_package_ids or [])}
        if package_id not in ids or instance.status != "running":
            continue
        driver = db.get(Driver, instance.driver_id)
        if driver is not None and driver.protocol.lower() == "custom":
            provisioner.roll_host(instance.id)


def approve_package(
    db: Session, principal: Principal, package_id: int
) -> NodePackage:
    package = get_package(db, principal.tenant_id, package_id)
    key = load_signing_key(_signing_key_path())
    package.signature = sign_digest(key, bytes.fromhex(package.sha256))
    package.status = "approved"
    package.approved_by = principal.user_id
    package.approved_at = _now()
    db.commit()
    db.refresh(package)
    _roll_assigned(db, package.id)
    return package


def reject_package(
    db: Session, principal: Principal, package_id: int
) -> NodePackage:
    package = get_package(db, principal.tenant_id, package_id)
    package.status = "rejected"
    package.signature = None
    db.commit()
    db.refresh(package)
    _roll_assigned(db, package.id)
    return package


def disable_package(
    db: Session, principal: Principal, package_id: int
) -> NodePackage:
    package = get_package(db, principal.tenant_id, package_id)
    package.status = "disabled"
    db.commit()
    db.refresh(package)
    _roll_assigned(db, package.id)
    return package


def assign_packages(
    db: Session, principal: Principal, instance_id: int, package_ids: list[int]
) -> DriverInstance:
    instance = db.get(DriverInstance, instance_id)
    if instance is None or instance.tenant_id != principal.tenant_id:
        raise AppError("NOT_FOUND_INSTANCE", "驱动实例不存在", status_code=404)
    driver = db.get(Driver, instance.driver_id)
    if (
        driver is None
        or driver.protocol.lower() != "custom"
        or instance.runtime != "node-red"
    ):
        raise _bad("只有自定义 Node-RED 驱动可以绑定节点包")
    wanted = sorted({int(item) for item in package_ids})
    found = (
        list(
            db.scalars(
                select(NodePackage).where(
                    NodePackage.tenant_id == principal.tenant_id,
                    NodePackage.id.in_(wanted),
                    NodePackage.status == "approved",
                )
            ).all()
        )
        if wanted
        else []
    )
    if len(found) != len(wanted):
        raise _bad("只能绑定已审核通过的节点包")
    instance.node_package_ids = wanted
    db.commit()
    db.refresh(instance)
    if instance.status == "running":
        provisioner.ensure_host(
            instance.id,
            collector_token=driver_service.collector_token_for(instance),
            node_package_ids=wanted,
        )
    return instance


def instance_packages(
    db: Session, principal: Principal, instance_id: int
) -> dict:
    instance = db.get(DriverInstance, instance_id)
    if instance is None or instance.tenant_id != principal.tenant_id:
        raise AppError("NOT_FOUND_INSTANCE", "驱动实例不存在", status_code=404)
    available = list(
        db.scalars(
            select(NodePackage)
            .where(
                NodePackage.tenant_id == principal.tenant_id,
                NodePackage.status == "approved",
            )
            .order_by(NodePackage.name, NodePackage.version)
        ).all()
    )
    return {
        "assigned": list(instance.node_package_ids or []),
        "available": [to_out(item) for item in available],
    }


def internal_manifest(db: Session, instance_id: int) -> dict:
    instance = db.get(DriverInstance, instance_id)
    if instance is None:
        raise AppError("NOT_FOUND_INSTANCE", "驱动实例不存在", status_code=404)
    driver = db.get(Driver, instance.driver_id)
    if (
        driver is None
        or driver.protocol.lower() != "custom"
        or instance.runtime != "node-red"
    ):
        raise AppError(
            "DRIVER_RUNTIME_MISMATCH", "该实例不是自定义驱动", status_code=409
        )
    ids = [int(item) for item in (instance.node_package_ids or [])]
    packages = (
        list(
            db.scalars(
                select(NodePackage)
                .where(
                    NodePackage.id.in_(ids),
                    NodePackage.tenant_id == instance.tenant_id,
                    NodePackage.status == "approved",
                )
                .order_by(NodePackage.name, NodePackage.version)
            ).all()
        )
        if ids
        else []
    )
    if not packages:
        return {"public_key_pem": None, "packages": []}
    key = load_signing_key(_signing_key_path())
    return {
        "public_key_pem": key.public_pem,
        "packages": [
            {
                "id": item.id,
                "name": item.name,
                "version": item.version,
                "sha256": item.sha256,
                "signature": item.signature,
                "size": item.size,
                "url": (
                    f"/api/v1/internal/node-packages/{item.id}/bundle"
                    f"?instance_id={instance.id}"
                ),
            }
            for item in packages
        ],
    }


def bundle_for_instance(db: Session, instance_id: int, package_id: int) -> bytes:
    instance = db.get(DriverInstance, instance_id)
    if instance is None:
        raise AppError("NOT_FOUND_INSTANCE", "驱动实例不存在", status_code=404)
    ids = {int(item) for item in (instance.node_package_ids or [])}
    if package_id not in ids:
        raise AppError("NOT_FOUND_NODE_PACKAGE", "节点包不存在", status_code=404)
    package = db.get(NodePackage, package_id)
    if (
        package is None
        or package.tenant_id != instance.tenant_id
        or package.status != "approved"
    ):
        raise AppError("NOT_FOUND_NODE_PACKAGE", "节点包不存在", status_code=404)
    bundle = db.scalar(
        select(NodePackageBundle).where(NodePackageBundle.package_id == package_id)
    )
    if bundle is None:
        raise AppError("NOT_FOUND_NODE_PACKAGE", "节点包内容不存在", status_code=404)
    return bundle.data


def to_out(package: NodePackage) -> dict:
    return {
        "id": package.id,
        "name": package.name,
        "version": package.version,
        "filename": package.filename,
        "size": package.size,
        "sha256": package.sha256,
        "status": package.status,
        "manifest": package.manifest,
        "uploaded_at": package.uploaded_at.isoformat()
        if package.uploaded_at
        else None,
        "approved_at": package.approved_at.isoformat()
        if package.approved_at
        else None,
    }
