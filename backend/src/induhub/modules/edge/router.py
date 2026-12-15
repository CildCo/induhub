"""Tenant admin API for edge nodes, assignment, tasks, logs and metrics."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from induhub.core.db import get_db
from induhub.core.deps import require_tenant_permission
from induhub.core.principal import Principal
from induhub.modules.edge import service
from induhub.modules.edge.schemas import (
    EdgeLogListOut,
    EdgeMetricListOut,
    EdgeNodeCreate,
    EdgeNodeCreatedOut,
    EdgeNodeListOut,
    EdgeNodeOut,
    EdgeNodeUpdate,
    EdgeTaskIn,
    EdgeTaskListOut,
    EdgeTaskOut,
    EdgeTokenOut,
)

router = APIRouter(prefix="/edge/nodes", tags=["edge"])

_REQUIRE_READ = require_tenant_permission("edge.node.read")
_REQUIRE_WRITE = require_tenant_permission("edge.node.write")
_REQUIRE_TASK_READ = require_tenant_permission("edge.task.read")
_REQUIRE_TASK_WRITE = require_tenant_permission("edge.task.write")

NODE_LIST_DEFAULT = 20
NODE_LIST_MAX = 200


def _visible_node(db: Session, node_id: int, principal: Principal) -> None:
    node = service.get_node(db, node_id, principal.tenant_id)
    service.ensure_node_scope(node, principal.scope)


@router.get("", response_model=EdgeNodeListOut)
def list_nodes(
    status: Literal["online", "offline", "maintenance"] | None = None,
    q: str | None = None,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=NODE_LIST_DEFAULT, ge=1, le=NODE_LIST_MAX),
    principal: Principal = Depends(_REQUIRE_READ),
    db: Session = Depends(get_db),
):
    items, total = service.list_nodes(
        db,
        principal.tenant_id,
        status=status,
        q=q,
        page=page,
        limit=limit,
        scope=principal.scope,
    )
    return EdgeNodeListOut(items=items, total=total, page=page, limit=limit)


@router.post("", status_code=201, response_model=EdgeNodeCreatedOut)
def create_node(
    payload: EdgeNodeCreate,
    principal: Principal = Depends(_REQUIRE_WRITE),
    db: Session = Depends(get_db),
):
    node, token = service.create_node(db, principal.tenant_id, payload)
    return EdgeNodeCreatedOut(node=service.node_out(db, node), token=token)


@router.get("/{node_id}", response_model=EdgeNodeOut)
def get_node(
    node_id: int,
    principal: Principal = Depends(_REQUIRE_READ),
    db: Session = Depends(get_db),
):
    _visible_node(db, node_id, principal)
    return service.node_out(db, service.get_node(db, node_id, principal.tenant_id))


@router.put("/{node_id}", response_model=EdgeNodeOut)
def update_node(
    node_id: int,
    payload: EdgeNodeUpdate,
    principal: Principal = Depends(_REQUIRE_WRITE),
    db: Session = Depends(get_db),
):
    _visible_node(db, node_id, principal)
    node = service.update_node(db, node_id, principal.tenant_id, payload)
    return service.node_out(db, node)


@router.delete("/{node_id}", status_code=204)
def delete_node(
    node_id: int,
    principal: Principal = Depends(_REQUIRE_WRITE),
    db: Session = Depends(get_db),
):
    _visible_node(db, node_id, principal)
    service.delete_node(db, node_id, principal.tenant_id)
    return Response(status_code=204)


@router.post("/{node_id}/token/rotate", response_model=EdgeTokenOut)
def rotate_token(
    node_id: int,
    principal: Principal = Depends(_REQUIRE_WRITE),
    db: Session = Depends(get_db),
):
    _visible_node(db, node_id, principal)
    return EdgeTokenOut(
        token=service.rotate_token(db, node_id, principal.tenant_id)
    )


@router.put("/{node_id}/instances/{instance_id}", response_model=EdgeNodeOut)
def assign_instance(
    node_id: int,
    instance_id: int,
    principal: Principal = Depends(_REQUIRE_WRITE),
    db: Session = Depends(get_db),
):
    _visible_node(db, node_id, principal)
    node, _ = service.assign_instance(
        db, node_id, principal.tenant_id, instance_id
    )
    return service.node_out(db, node)


@router.delete("/{node_id}/instances/{instance_id}", response_model=EdgeNodeOut)
def unassign_instance(
    node_id: int,
    instance_id: int,
    principal: Principal = Depends(_REQUIRE_WRITE),
    db: Session = Depends(get_db),
):
    _visible_node(db, node_id, principal)
    node, _ = service.unassign_instance(
        db, node_id, principal.tenant_id, instance_id
    )
    return service.node_out(db, node)


@router.post("/{node_id}/tasks", status_code=201, response_model=EdgeTaskOut)
def create_task(
    node_id: int,
    payload: EdgeTaskIn,
    principal: Principal = Depends(_REQUIRE_TASK_WRITE),
    db: Session = Depends(get_db),
):
    _visible_node(db, node_id, principal)
    return EdgeTaskOut.model_validate(
        service.create_task(db, node_id, principal.tenant_id, payload)
    )


@router.get("/{node_id}/tasks", response_model=EdgeTaskListOut)
def list_tasks(
    node_id: int,
    page: int = Query(default=1, ge=1),
    limit: int = Query(
        default=service.TASK_LIST_DEFAULT, ge=1, le=service.TASK_LIST_MAX
    ),
    principal: Principal = Depends(_REQUIRE_TASK_READ),
    db: Session = Depends(get_db),
):
    _visible_node(db, node_id, principal)
    items, total = service.list_tasks(
        db, node_id, principal.tenant_id, page=page, limit=limit
    )
    return EdgeTaskListOut(
        items=[EdgeTaskOut.model_validate(item) for item in items],
        total=total,
        page=page,
        limit=limit,
    )


@router.get("/{node_id}/logs", response_model=EdgeLogListOut)
def list_logs(
    node_id: int,
    instance_id: int | None = None,
    limit: int = Query(
        default=service.LOG_LIST_DEFAULT, ge=1, le=service.LOG_LIST_MAX
    ),
    principal: Principal = Depends(_REQUIRE_READ),
    db: Session = Depends(get_db),
):
    _visible_node(db, node_id, principal)
    rows = service.list_logs(
        db,
        node_id,
        principal.tenant_id,
        instance_id=instance_id,
        limit=limit,
    )
    return EdgeLogListOut(items=service.serialize_logs(rows))


@router.get("/{node_id}/metrics", response_model=EdgeMetricListOut)
def list_metrics(
    node_id: int,
    hours: int = Query(default=24, ge=1, le=720),
    principal: Principal = Depends(_REQUIRE_READ),
    db: Session = Depends(get_db),
):
    _visible_node(db, node_id, principal)
    rows = service.list_metrics(
        db, node_id, principal.tenant_id, hours=hours
    )
    return EdgeMetricListOut(items=service.serialize_metrics(rows))
