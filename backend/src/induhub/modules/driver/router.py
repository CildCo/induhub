import re
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from induhub.core.db import get_db
from induhub.core.deps import require_tenant_permission
from induhub.core.principal import Principal
from induhub.modules.driver import flow_builder, node_packages, service
from induhub.modules.driver.models import DriverInstance, DriverTag
from induhub.modules.driver.schemas import (
    DriverIn,
    DriverOut,
    HealthOut,
    InstanceIn,
    InstanceOut,
    InstanceResourcesIn,
    NodePackageAssignIn,
    RuntimeIn,
)

router = APIRouter(prefix="/drivers", tags=["driver"])
instance_router = APIRouter(prefix="/driver-instances", tags=["driver"])


def _instance_out(instance: DriverInstance) -> InstanceOut:
    return InstanceOut.model_validate(instance).model_copy(
        update={"config": service.redact_config(instance.config or {})}
    )


@router.get("")
def list_drivers(
    principal: Principal = Depends(require_tenant_permission("driver.driver.read")),
    db: Session = Depends(get_db),
):
    items = service.list_drivers(db, principal.tenant_id)
    return {"items": [DriverOut.model_validate(item).model_dump() for item in items]}


@router.post("", status_code=201)
def create_driver(
    payload: DriverIn,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    driver = service.create_driver(db, principal.tenant_id, payload)
    return DriverOut.model_validate(driver)


@router.get("/{driver_id}")
def get_driver(
    driver_id: int,
    principal: Principal = Depends(require_tenant_permission("driver.driver.read")),
    db: Session = Depends(get_db),
):
    driver = service.get_driver(db, driver_id, principal.tenant_id)
    return DriverOut.model_validate(driver)


@instance_router.get("")
def list_instances(
    principal: Principal = Depends(require_tenant_permission("driver.driver.read")),
    db: Session = Depends(get_db),
):
    items = service.list_instances(db, principal)
    counts = service.instance_tag_counts(db, [item.id for item in items])
    return {
        "items": [
            _instance_out(item)
            .model_copy(update={"tag_count": counts.get(item.id, 0)})
            .model_dump()
            for item in items
        ]
    }


@instance_router.post("", status_code=201)
def create_instance(
    payload: InstanceIn,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    instance, token = service.create_instance(db, principal, payload)
    return _instance_out(instance).model_copy(update={"collector_token": token})


@instance_router.post("/{instance_id}/collector-token/rotate")
def rotate_collector_token(
    instance_id: int,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    instance, token = service.rotate_collector_token(db, principal, instance_id)
    return {
        "collector_token": token,
        "collector_token_prefix": instance.collector_token_prefix,
        "collector_token_rotated_at": instance.collector_token_rotated_at,
    }


@instance_router.put("/{instance_id}/runtime")
def switch_instance_runtime(
    instance_id: int,
    payload: RuntimeIn,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    instance = service.switch_runtime(
        db, principal, instance_id, payload.runtime
    )
    return _instance_out(instance)


@instance_router.get("/{instance_id}")
def get_instance(
    instance_id: int,
    principal: Principal = Depends(require_tenant_permission("driver.driver.read")),
    db: Session = Depends(get_db),
):
    return _instance_out(service.get_instance(db, instance_id, principal))


_SECRET_KEY = re.compile(r"(password|secret|token|api_?key)$", re.IGNORECASE)


def _sanitize_flow(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: ("••••" if _SECRET_KEY.search(str(key)) and item else _sanitize_flow(item))
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_sanitize_flow(item) for item in value]
    return value


@instance_router.get("/{instance_id}/node-packages")
def list_instance_node_packages(
    instance_id: int,
    principal: Principal = Depends(require_tenant_permission("driver.driver.read")),
    db: Session = Depends(get_db),
):
    return node_packages.instance_packages(db, principal, instance_id)


@instance_router.put("/{instance_id}/node-packages")
def assign_instance_node_packages(
    instance_id: int,
    payload: NodePackageAssignIn,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    instance = node_packages.assign_packages(
        db, principal, instance_id, payload.package_ids
    )
    return _instance_out(instance)


@instance_router.put("/{instance_id}/resources")
def set_instance_resources(
    instance_id: int,
    payload: InstanceResourcesIn,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    instance = service.set_instance_resources(
        db, principal, instance_id, payload.model_dump()
    )
    return _instance_out(instance)


@instance_router.delete("/{instance_id}", status_code=204)
def delete_instance(
    instance_id: int,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    service.delete_instance(db, principal, instance_id)


@instance_router.get("/{instance_id}/flow")
def get_instance_flow(
    instance_id: int,
    principal: Principal = Depends(require_tenant_permission("driver.driver.read")),
    db: Session = Depends(get_db),
):
    instance = service.get_instance(db, instance_id, principal)
    tags = db.scalars(
        select(DriverTag).where(DriverTag.driver_instance_id == instance.id)
    ).all()
    bundle = flow_builder.build_runtime([(instance, list(tags))])
    protocol = (
        instance.driver.protocol.lower() if instance.driver is not None else ""
    )
    return {
        "revision": bundle["revision"],
        "protocol": protocol,
        "nodes": _sanitize_flow(bundle["flows"]),
    }


@instance_router.post("/{instance_id}/start")
def start_instance(
    instance_id: int,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    return _instance_out(service.start_instance(db, principal, instance_id))


@instance_router.post("/{instance_id}/stop")
def stop_instance(
    instance_id: int,
    principal: Principal = Depends(require_tenant_permission("driver.driver.write")),
    db: Session = Depends(get_db),
):
    return _instance_out(service.stop_instance(db, principal, instance_id))


@instance_router.get("/{instance_id}/health")
def get_health(
    instance_id: int,
    principal: Principal = Depends(require_tenant_permission("driver.driver.read")),
    db: Session = Depends(get_db),
):
    return HealthOut.model_validate(service.get_health(db, principal, instance_id))
