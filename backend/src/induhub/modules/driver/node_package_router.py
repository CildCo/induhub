"""API for offline Node-RED node package review and distribution."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from induhub.core.config import settings
from induhub.core.db import get_db
from induhub.core.deps import require_tenant_permission
from induhub.core.errors import AppError
from induhub.core.principal import Principal
from induhub.modules.driver import node_packages

router = APIRouter(prefix="/node-packages", tags=["node-packages"])


@router.get("")
def list_node_packages(
    principal: Principal = Depends(require_tenant_permission("driver.driver.read")),
    db: Session = Depends(get_db),
):
    return {
        "items": [
            node_packages.to_out(item)
            for item in node_packages.list_packages(db, principal.tenant_id)
        ]
    }


@router.post("", status_code=201)
async def upload_node_package(
    request: Request,
    filename: str = Query(default="bundle.tar.gz"),
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > settings.node_package_max_bytes:
        raise AppError("NODE_PACKAGE_TOO_LARGE", "节点包超过大小限制", status_code=413)
    data = await request.body()
    package = node_packages.upload_package(db, principal, filename, data)
    return node_packages.to_out(package)


@router.post("/{package_id}/approve")
def approve_node_package(
    package_id: int,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    return node_packages.to_out(
        node_packages.approve_package(db, principal, package_id)
    )


@router.post("/{package_id}/reject")
def reject_node_package(
    package_id: int,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    return node_packages.to_out(
        node_packages.reject_package(db, principal, package_id)
    )


@router.post("/{package_id}/disable")
def disable_node_package(
    package_id: int,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    return node_packages.to_out(
        node_packages.disable_package(db, principal, package_id)
    )
