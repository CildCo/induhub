"""Business logic for edge nodes, assignment, tasks, logs and agent calls."""

from __future__ import annotations

import copy
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import false, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Query, Session

from induhub.core.errors import AppError
from induhub.core.scope import ScopeContext, tenant_object_or_error
from induhub.core.security import hash_password, verify_password
from induhub.modules.driver import service as driver_service
from induhub.modules.driver.models import Driver, DriverHealth, DriverInstance
from induhub.modules.edge.models import EdgeLog, EdgeMetric, EdgeNode, EdgeTask
from induhub.modules.edge.schemas import (
    AgentHeartbeatIn,
    AgentHeartbeatOut,
    AgentLogsIn,
    AgentLogsOut,
    AgentReportIn,
    AgentReportOut,
    AgentTaskItemOut,
    AgentTaskListOut,
    DesiredInstanceOut,
    DesiredStateOut,
    EdgeLogOut,
    EdgeMetricOut,
    EdgeNodeCreate,
    EdgeNodeOut,
    EdgeNodeUpdate,
    EdgeTaskIn,
)
from induhub.modules.site.models import Site

OFFLINE_AFTER = timedelta(seconds=90)
LOG_KEEP = 500
LOG_LINE_MAX = 1024
METRIC_MAX_POINTS = 1000
TASK_LIST_DEFAULT = 50
TASK_LIST_MAX = 200
LOG_LIST_DEFAULT = 200
LOG_LIST_MAX = LOG_KEEP


def _as_aware(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


def derived_status(node: EdgeNode, now: datetime | None = None) -> str:
    """Resolve the visible status: maintenance wins, then last-seen age."""
    if node.maintenance_mode:
        return "maintenance"
    if node.last_seen_at is None:
        return "offline"
    last_seen = _as_aware(node.last_seen_at)
    reference = now or datetime.now(UTC)
    if reference - last_seen > OFFLINE_AFTER:
        return "offline"
    return "online"


# --- nodes ---------------------------------------------------------------


def _node_or_error(db: Session, node_id: int, tenant_id: int) -> EdgeNode:
    return tenant_object_or_error(
        db, EdgeNode, node_id, tenant_id, "NOT_FOUND_EDGE_NODE", "边缘节点不存在"
    )


def _instance_count(db: Session, node: EdgeNode) -> int:
    return (
        db.query(func.count(DriverInstance.id))
        .filter(
            DriverInstance.tenant_id == node.tenant_id,
            DriverInstance.edge_node_id == node.id,
        )
        .scalar()
        or 0
    )


def node_out(db: Session, node: EdgeNode, now: datetime | None = None) -> EdgeNodeOut:
    return EdgeNodeOut(
        id=node.id,
        site_id=node.site_id,
        code=node.code,
        name=node.name,
        status=derived_status(node, now),
        version=node.version or "",
        capabilities=node.capabilities or {},
        desired_revision=node.desired_revision,
        last_seen_at=node.last_seen_at,
        maintenance_mode=bool(node.maintenance_mode),
        created_at=node.created_at,
        updated_at=node.updated_at,
        instance_count=_instance_count(db, node),
    )


def _validate_site(db: Session, site_id: int, tenant_id: int) -> None:
    tenant_object_or_error(
        db, Site, site_id, tenant_id, "NOT_FOUND_SITE", "站点不存在"
    )


def create_node(
    db: Session, tenant_id: int, payload: EdgeNodeCreate
) -> tuple[EdgeNode, str]:
    existing = (
        db.query(EdgeNode.id)
        .filter(
            EdgeNode.tenant_id == tenant_id,
            EdgeNode.code == payload.code,
        )
        .first()
    )
    if existing is not None:
        raise AppError("CONFLICT_EDGE_NODE", "边缘节点编码已存在", status_code=409)
    if payload.site_id is not None:
        _validate_site(db, payload.site_id, tenant_id)

    token = secrets.token_urlsafe(32)
    node = EdgeNode(
        tenant_id=tenant_id,
        site_id=payload.site_id,
        code=payload.code,
        name=payload.name,
        status="offline",
        version="",
        capabilities=copy.deepcopy(payload.capabilities),
        token_hash=hash_password(token),
        desired_revision=1,
        maintenance_mode=False,
    )
    db.add(node)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(
            "CONFLICT_EDGE_NODE", "边缘节点编码已存在", status_code=409
        ) from None
    db.refresh(node)
    return node, token


def _scope_narrowed(scope: ScopeContext | None) -> bool:
    return scope is not None and any(
        value is not None
        for value in (
            scope.site_ids,
            scope.asset_ids,
            scope.device_ids,
            scope.group_ids,
        )
    )


def ensure_node_scope(node: EdgeNode, scope: ScopeContext | None) -> None:
    """Reject a node outside the caller's data scope."""
    if not _scope_narrowed(scope):
        return
    site_ids = scope.site_ids or frozenset()
    if node.site_id is None or node.site_id not in site_ids:
        raise AppError("PERM_DENIED", "没有权限", status_code=403)


def list_nodes(
    db: Session,
    tenant_id: int,
    *,
    status: str | None = None,
    q: str | None = None,
    page: int = 1,
    limit: int = 20,
    scope: ScopeContext | None = None,
) -> tuple[list[EdgeNodeOut], int]:
    query: Query = db.query(EdgeNode).filter(EdgeNode.tenant_id == tenant_id)
    if _scope_narrowed(scope):
        site_ids = scope.site_ids or frozenset()
        query = (
            query.filter(EdgeNode.site_id.in_(site_ids))
            if site_ids
            else query.filter(false())
        )
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        query = query.filter(
            EdgeNode.code.ilike(pattern) | EdgeNode.name.ilike(pattern)
        )
    nodes = query.order_by(EdgeNode.id).all()
    now = datetime.now(UTC)

    if status is not None:
        nodes = [node for node in nodes if derived_status(node, now) == status]

    total = len(nodes)
    offset = (page - 1) * limit
    items = [node_out(db, node, now) for node in nodes[offset : offset + limit]]
    return items, total


def get_node(db: Session, node_id: int, tenant_id: int) -> EdgeNode:
    return _node_or_error(db, node_id, tenant_id)


def update_node(
    db: Session, node_id: int, tenant_id: int, payload: EdgeNodeUpdate
) -> EdgeNode:
    node = _node_or_error(db, node_id, tenant_id)
    fields = payload.model_fields_set

    if payload.name is not None:
        node.name = payload.name
    if "site_id" in fields:
        if payload.site_id is None:
            node.site_id = None
        else:
            _validate_site(db, payload.site_id, tenant_id)
            node.site_id = payload.site_id
    if payload.maintenance_mode is not None:
        node.maintenance_mode = payload.maintenance_mode
        if payload.maintenance_mode:
            node.status = "maintenance"
        else:
            # Recompute the stored flag from the last heartbeat age.
            node.status = derived_status(node)

    db.commit()
    db.refresh(node)
    return node


def delete_node(db: Session, node_id: int, tenant_id: int) -> None:
    node = _node_or_error(db, node_id, tenant_id)
    assigned = (
        db.query(DriverInstance.id)
        .filter(DriverInstance.edge_node_id == node.id)
        .first()
    )
    if assigned is not None:
        raise AppError(
            "CONFLICT_EDGE_NODE_IN_USE",
            "节点仍有已分配的驱动实例",
            status_code=409,
        )

    # Historical side rows have foreign keys to the node; remove them so the
    # delete works on both SQLite and PostgreSQL.
    for model in (EdgeMetric, EdgeTask, EdgeLog):
        db.query(model).filter(model.node_id == node.id).delete(
            synchronize_session=False
        )
    db.delete(node)
    db.commit()


def rotate_token(db: Session, node_id: int, tenant_id: int) -> str:
    node = _node_or_error(db, node_id, tenant_id)
    token = secrets.token_urlsafe(32)
    node.token_hash = hash_password(token)
    db.commit()
    return token


# --- assignment and tasks ------------------------------------------------


def _instance_or_error(
    db: Session, instance_id: int, tenant_id: int
) -> DriverInstance:
    return tenant_object_or_error(
        db,
        DriverInstance,
        instance_id,
        tenant_id,
        "NOT_FOUND_DRIVER_INSTANCE",
        "驱动实例不存在",
    )


def assign_instance(
    db: Session, node_id: int, tenant_id: int, instance_id: int
) -> tuple[EdgeNode, bool]:
    node = _node_or_error(db, node_id, tenant_id)
    instance = _instance_or_error(db, instance_id, tenant_id)

    if instance.edge_node_id == node.id:
        return node, False
    if instance.edge_node_id is not None:
        raise AppError(
            "CONFLICT_EDGE_INSTANCE_ASSIGNED",
            "驱动实例已分配到其他节点",
            status_code=409,
        )

    instance.edge_node_id = node.id
    node.desired_revision += 1
    db.add(
        EdgeTask(
            tenant_id=tenant_id,
            node_id=node.id,
            instance_id=instance.id,
            action="install",
        )
    )
    db.commit()
    db.refresh(node)
    return node, True


def unassign_instance(
    db: Session, node_id: int, tenant_id: int, instance_id: int
) -> tuple[EdgeNode, bool]:
    node = _node_or_error(db, node_id, tenant_id)
    instance = _instance_or_error(db, instance_id, tenant_id)

    if instance.edge_node_id != node.id:
        raise AppError(
            "CONFLICT_EDGE_INSTANCE_NOT_ASSIGNED",
            "驱动实例未分配到该节点",
            status_code=409,
        )

    instance.edge_node_id = None
    node.desired_revision += 1
    db.add(
        EdgeTask(
            tenant_id=tenant_id,
            node_id=node.id,
            instance_id=instance.id,
            action="remove",
        )
    )
    db.commit()
    db.refresh(node)
    return node, True


def create_task(
    db: Session, node_id: int, tenant_id: int, payload: EdgeTaskIn
) -> EdgeTask:
    node = _node_or_error(db, node_id, tenant_id)
    instance = _instance_or_error(db, payload.instance_id, tenant_id)
    if instance.edge_node_id != node.id:
        raise AppError(
            "CONFLICT_EDGE_INSTANCE_NOT_ASSIGNED",
            "驱动实例未分配到该节点",
            status_code=409,
        )

    if payload.action == "start":
        instance.status = "running"
    elif payload.action == "stop":
        instance.status = "stopped"

    node.desired_revision += 1
    task = EdgeTask(
        tenant_id=tenant_id,
        node_id=node.id,
        instance_id=instance.id,
        action=payload.action,
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    return task


def list_tasks(
    db: Session,
    node_id: int,
    tenant_id: int,
    *,
    page: int = 1,
    limit: int = TASK_LIST_DEFAULT,
) -> tuple[list[EdgeTask], int]:
    _node_or_error(db, node_id, tenant_id)
    query = db.query(EdgeTask).filter(
        EdgeTask.tenant_id == tenant_id, EdgeTask.node_id == node_id
    )
    total = query.count()
    items = (
        query.order_by(EdgeTask.id.desc())
        .offset((page - 1) * limit)
        .limit(limit)
        .all()
    )
    return items, total


def list_logs(
    db: Session,
    node_id: int,
    tenant_id: int,
    *,
    instance_id: int | None = None,
    limit: int = LOG_LIST_DEFAULT,
) -> list[EdgeLog]:
    _node_or_error(db, node_id, tenant_id)
    query = db.query(EdgeLog).filter(
        EdgeLog.tenant_id == tenant_id, EdgeLog.node_id == node_id
    )
    if instance_id is not None:
        query = query.filter(EdgeLog.instance_id == instance_id)
    return (
        query.order_by(EdgeLog.time.desc(), EdgeLog.id.desc())
        .limit(min(limit, LOG_LIST_MAX))
        .all()
    )


def list_metrics(
    db: Session, node_id: int, tenant_id: int, *, hours: int = 24
) -> list[EdgeMetric]:
    _node_or_error(db, node_id, tenant_id)
    cutoff = datetime.now(UTC) - timedelta(hours=hours)
    rows = (
        db.query(EdgeMetric)
        .filter(
            EdgeMetric.tenant_id == tenant_id,
            EdgeMetric.node_id == node_id,
            EdgeMetric.time >= cutoff,
        )
        .order_by(EdgeMetric.time.desc(), EdgeMetric.id.desc())
        .limit(METRIC_MAX_POINTS)
        .all()
    )
    return list(reversed(rows))


# --- agent ---------------------------------------------------------------


def authenticate_agent(
    db: Session, code: str, token: str
) -> EdgeNode | None:
    """Find the node with this code whose stored hash matches the token.

    Node codes are unique per tenant, not globally, so the lookup verifies the
    token against every same-code row. Cross-tenant access is therefore
    impossible: only the tenant that owns the matching node is returned.
    """
    if not code or not token:
        return None
    candidates = db.query(EdgeNode).filter(EdgeNode.code == code).all()
    for node in candidates:
        if verify_password(token, node.token_hash):
            return node
    return None


def heartbeat(
    db: Session, node: EdgeNode, payload: AgentHeartbeatIn
) -> AgentHeartbeatOut:
    now = datetime.now(UTC)
    node.version = payload.version
    node.capabilities = copy.deepcopy(payload.capabilities)
    node.last_seen_at = now
    node.status = "maintenance" if node.maintenance_mode else "online"
    db.add(
        EdgeMetric(
            tenant_id=node.tenant_id,
            node_id=node.id,
            time=now,
            cpu=payload.cpu,
            memory=payload.memory,
            storage=payload.storage,
            temperature=payload.temperature,
            disk_free=payload.disk_free,
        )
    )
    db.commit()
    return AgentHeartbeatOut(
        revision=node.desired_revision, status=derived_status(node, now)
    )


def agent_tasks(
    db: Session, node: EdgeNode, *, status: str | None = None
) -> AgentTaskListOut:
    """Open tasks for one node, newest first.

    ``status`` narrows the list to a single state; without it both open
    states (pending and running) are returned. Finished tasks are never
    included.
    """
    statuses = [status] if status is not None else ["pending", "running"]
    rows = (
        db.query(EdgeTask)
        .filter(
            EdgeTask.tenant_id == node.tenant_id,
            EdgeTask.node_id == node.id,
            EdgeTask.status.in_(statuses),
        )
        .order_by(EdgeTask.id.desc())
        .all()
    )
    return AgentTaskListOut(
        items=[AgentTaskItemOut.model_validate(row) for row in rows]
    )


def _image(instance: DriverInstance, driver: Driver | None) -> str:
    config = instance.config or {}
    configured = config.get("image")
    if isinstance(configured, str) and configured:
        return configured
    manifest = (driver.manifest if driver is not None else {}) or {}
    declared = manifest.get("image")
    if isinstance(declared, str) and declared:
        return declared
    code = driver.code if driver is not None else "unknown"
    version = driver.version if driver is not None else "0"
    return f"induhub/driver-host:{code}-{version}"


def desired_state(db: Session, node: EdgeNode) -> DesiredStateOut:
    instances = (
        db.query(DriverInstance)
        .filter(
            DriverInstance.tenant_id == node.tenant_id,
            DriverInstance.edge_node_id == node.id,
        )
        .order_by(DriverInstance.id)
        .all()
    )
    items: list[DesiredInstanceOut] = []
    for instance in instances:
        driver = db.get(Driver, instance.driver_id)
        config = copy.deepcopy(instance.config or {})
        raw_env = config.get("env")
        env = {
            str(key): "" if value is None else str(value)
            for key, value in (raw_env.items() if isinstance(raw_env, dict) else ())
        }
        env.update(
            {
                "INDUHUB_TENANT_ID": str(node.tenant_id),
                "INDUHUB_DRIVER_INSTANCE_ID": str(instance.id),
                "INDUHUB_INTERNAL_MQTT_CLIENT_ID": (
                    f"induhub-collector-{instance.id}"
                ),
                "DRIVER_PACKAGE": driver.code if driver is not None else "",
            }
        )
        token = driver_service.collector_token_for(instance)
        if token:
            env["INDUHUB_COLLECTOR_TOKEN"] = token
        items.append(
            DesiredInstanceOut(
                instance_id=instance.id,
                name=instance.name,
                driver_code=driver.code if driver is not None else "",
                driver_version=driver.version if driver is not None else "",
                image=_image(instance, driver),
                status=instance.status,
                config=config,
                env=env,
            )
        )
    return DesiredStateOut(revision=node.desired_revision, instances=items)


_TASK_STATUS = {
    "running": "running",
    "succeeded": "succeeded",
    "failed": "failed",
    "stopped": "succeeded",
}


def _reported_instance_status(
    report_status: str, task: EdgeTask | None
) -> str:
    if report_status in {"running", "failed", "stopped"}:
        return report_status
    action = task.action if task is not None else None
    return "stopped" if action in {"stop", "remove"} else "running"


def _upsert_health(
    db: Session, instance: DriverInstance, status: str, error: str | None,
    containers: list[str] | None,
) -> DriverHealth:
    health = (
        db.query(DriverHealth)
        .filter(DriverHealth.driver_instance_id == instance.id)
        .first()
    )
    metrics = dict(health.metrics or {}) if health is not None else {}
    if containers is not None:
        metrics["containers"] = list(containers)
    if health is None:
        health = DriverHealth(
            tenant_id=instance.tenant_id,
            driver_instance_id=instance.id,
            status=status,
            last_error=error,
            metrics=metrics,
        )
        db.add(health)
        return health
    health.status = status
    health.last_error = error
    health.metrics = metrics
    return health


def report(
    db: Session, node: EdgeNode, payload: AgentReportIn
) -> AgentReportOut:
    task: EdgeTask | None = None
    if payload.task_id is not None:
        task = (
            db.query(EdgeTask)
            .filter(
                EdgeTask.id == payload.task_id,
                EdgeTask.tenant_id == node.tenant_id,
                EdgeTask.node_id == node.id,
            )
            .first()
        )
        if task is None:
            raise AppError(
                "EDGE_TASK_NOT_ASSIGNED",
                "任务不属于该节点",
                status_code=403,
            )

    instance = (
        db.query(DriverInstance)
        .filter(
            DriverInstance.id == payload.instance_id,
            DriverInstance.tenant_id == node.tenant_id,
        )
        .first()
    )
    if instance is None:
        raise AppError(
            "NOT_FOUND_INSTANCE",
            "驱动实例不存在",
            status_code=404,
        )

    now = datetime.now(UTC)
    if instance.edge_node_id != node.id:
        # An unassign task removes the instance before the agent can report
        # it; that report is the only completion signal for the task row.
        if (
            task is None
            or task.instance_id != instance.id
            or task.action != "remove"
        ):
            raise AppError(
                "EDGE_INSTANCE_NOT_ASSIGNED",
                "驱动实例未分配到该节点",
                status_code=403,
            )
        task.status = _TASK_STATUS[payload.status]
        task.progress = payload.progress
        task.error = payload.error
        if task.started_at is None:
            task.started_at = now
        if task.status in {"succeeded", "failed"}:
            task.finished_at = now
        db.commit()
        return AgentReportOut(
            task_id=task.id,
            instance_status="removed",
        )

    instance_status = _reported_instance_status(payload.status, task)
    instance.status = instance_status

    if task is not None:
        task.status = _TASK_STATUS[payload.status]
        task.progress = payload.progress
        task.error = payload.error
        if task.started_at is None:
            task.started_at = now
        if task.status in {"succeeded", "failed"}:
            task.finished_at = now
        else:
            task.finished_at = None

    _upsert_health(
        db, instance, instance_status, payload.error, payload.containers
    )
    db.commit()
    return AgentReportOut(
        task_id=task.id if task is not None else None,
        instance_status=instance_status,
    )


def append_logs(
    db: Session, node: EdgeNode, payload: AgentLogsIn
) -> AgentLogsOut:
    instance = (
        db.query(DriverInstance)
        .filter(
            DriverInstance.id == payload.instance_id,
            DriverInstance.tenant_id == node.tenant_id,
            DriverInstance.edge_node_id == node.id,
        )
        .first()
    )
    if instance is None:
        raise AppError(
            "EDGE_INSTANCE_NOT_ASSIGNED",
            "驱动实例未分配到该节点",
            status_code=403,
        )

    now = datetime.now(UTC)
    for line in payload.lines:
        db.add(
            EdgeLog(
                tenant_id=node.tenant_id,
                node_id=node.id,
                instance_id=instance.id,
                time=now,
                line=str(line)[:LOG_LINE_MAX],
            )
        )
    db.flush()

    stale = (
        db.query(EdgeLog.id)
        .filter(
            EdgeLog.tenant_id == node.tenant_id,
            EdgeLog.node_id == node.id,
            EdgeLog.instance_id == instance.id,
        )
        .order_by(EdgeLog.time.desc(), EdgeLog.id.desc())
        .offset(LOG_KEEP)
        .all()
    )
    if stale:
        db.query(EdgeLog).filter(
            EdgeLog.id.in_([row[0] for row in stale])
        ).delete(synchronize_session=False)
    db.commit()
    return AgentLogsOut(stored=len(payload.lines))


def serialize_logs(rows: list[EdgeLog]) -> list[EdgeLogOut]:
    return [EdgeLogOut.model_validate(row) for row in rows]


def serialize_metrics(rows: list[EdgeMetric]) -> list[EdgeMetricOut]:
    return [EdgeMetricOut.model_validate(row) for row in rows]
