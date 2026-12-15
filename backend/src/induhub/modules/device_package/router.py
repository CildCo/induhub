"""HTTP routes for tenant-scoped device packages."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from induhub.core.db import get_db
from induhub.core.deps import require_tenant_permission
from induhub.core.errors import AppError
from induhub.core.principal import Principal
from induhub.modules.device_package import service
from induhub.modules.device_package.schemas import (
    DevicePackageCreateIn,
    DevicePackageInstallIn,
    DevicePackageInstallOut,
    DevicePackageListOut,
    DevicePackageOut,
)

router = APIRouter(prefix="/device-packages", tags=["device-packages"])

_REQUIRE_READ = require_tenant_permission("device.device.read")
_REQUIRE_WRITE = require_tenant_permission("device.device.write")


def _require_tenant_level(
    principal: Principal = Depends(_REQUIRE_WRITE),
) -> Principal:
    scope = principal.scope
    if scope is not None and any(
        value is not None
        for value in (
            scope.site_ids,
            scope.asset_ids,
            scope.device_ids,
            scope.group_ids,
        )
    ):
        raise AppError(
            "PERM_DENIED", "设备包写操作需要租户级权限", status_code=403
        )
    return principal


@router.get("", response_model=DevicePackageListOut)
def list_device_packages(
    page: int = Query(default=1, ge=1),
    limit: int = Query(
        default=service.LIST_DEFAULT, ge=1, le=service.LIST_MAX
    ),
    principal: Principal = Depends(_REQUIRE_READ),
    db: Session = Depends(get_db),
):
    items, total = service.list_packages(
        db, principal.tenant_id, page=page, limit=limit
    )
    return DevicePackageListOut(
        items=items, total=total, page=page, limit=limit
    )


@router.post("", status_code=201, response_model=DevicePackageOut)
def create_device_package(
    payload: DevicePackageCreateIn,
    principal: Principal = Depends(_require_tenant_level),
    db: Session = Depends(get_db),
):
    package = service.create_package(
        db,
        principal.tenant_id,
        payload.model_dump(),
        principal.user_id,
    )
    return service.serialize_package(package)


@router.get("/{package_id}", response_model=DevicePackageOut)
def get_device_package(
    package_id: int,
    principal: Principal = Depends(_REQUIRE_READ),
    db: Session = Depends(get_db),
):
    package = service.get_package(
        db, principal.tenant_id, package_id
    )
    return service.serialize_package(package)


@router.delete("/{package_id}", status_code=204)
def delete_device_package(
    package_id: int,
    principal: Principal = Depends(_require_tenant_level),
    db: Session = Depends(get_db),
):
    service.delete_package(db, principal.tenant_id, package_id)
    return Response(status_code=204)


@router.post(
    "/{package_id}/install", response_model=DevicePackageInstallOut
)
def install_device_package(
    package_id: int,
    payload: DevicePackageInstallIn | None = None,
    principal: Principal = Depends(_require_tenant_level),
    db: Session = Depends(get_db),
):
    package = service.get_package(
        db, principal.tenant_id, package_id
    )
    body = payload or DevicePackageInstallIn()
    return service.install_package(
        db,
        package,
        site_id=body.site_id,
        actor_id=principal.user_id,
    )
