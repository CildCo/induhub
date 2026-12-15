"""Edge node, metric, task and log model constraints."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from induhub.modules.driver.models import Driver, DriverInstance
from induhub.modules.edge.models import EdgeLog, EdgeMetric, EdgeNode, EdgeTask
from induhub.modules.tenant.models import Tenant


def _tenant(db, code: str = "acme") -> Tenant:
    tenant = Tenant(code=code, name=code)
    db.add(tenant)
    db.flush()
    return tenant


def _node(db, tenant: Tenant, code: str = "edge-1") -> EdgeNode:
    node = EdgeNode(tenant_id=tenant.id, code=code, name=code, token_hash="hash")
    db.add(node)
    db.flush()
    return node


def _instance(db, tenant: Tenant, *, edge_node_id: int | None = None) -> DriverInstance:
    driver = Driver(
        tenant_id=tenant.id,
        code="modbus",
        name="Modbus",
        version="1.0.0",
        protocol="modbus",
        manifest={},
        checksum="sum",
    )
    db.add(driver)
    db.flush()
    instance = DriverInstance(
        tenant_id=tenant.id,
        driver_id=driver.id,
        name="inst-1",
        config={},
        edge_node_id=edge_node_id,
    )
    db.add(instance)
    db.flush()
    return instance


def test_creates_node_metric_task_and_log_rows(db):
    tenant = _tenant(db)
    node = _node(db, tenant)
    instance = _instance(db, tenant, edge_node_id=node.id)

    assert node.status == "offline"
    assert node.version == ""
    assert node.capabilities == {}
    assert node.desired_revision == 1
    assert node.maintenance_mode is False
    assert node.last_seen_at is None
    assert node.created_at is not None
    assert node.updated_at is not None

    now = datetime.now(UTC)
    metric = EdgeMetric(
        tenant_id=tenant.id,
        node_id=node.id,
        time=now,
        cpu=12.5,
        memory=34.0,
        storage=56.0,
        temperature=42.0,
        disk_free=1024,
    )
    db.add(metric)

    task = EdgeTask(
        tenant_id=tenant.id,
        node_id=node.id,
        instance_id=instance.id,
        action="install",
    )
    db.add(task)

    log = EdgeLog(
        tenant_id=tenant.id,
        node_id=node.id,
        instance_id=instance.id,
        time=now,
        line="container started",
    )
    db.add(log)
    db.flush()

    assert metric.cpu == 12.5
    assert metric.disk_free == 1024
    assert task.status == "pending"
    assert task.progress == 0
    assert task.error is None
    assert task.started_at is None
    assert task.finished_at is None
    assert task.created_at is not None
    assert log.line == "container started"


def test_node_code_unique_per_tenant(db):
    tenant = _tenant(db)
    _node(db, tenant, code="edge-1")

    duplicate = EdgeNode(
        tenant_id=tenant.id, code="edge-1", name="duplicate", token_hash="other"
    )
    db.add(duplicate)
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


def test_node_code_may_repeat_across_tenants(db):
    first = _tenant(db, code="first")
    second = _tenant(db, code="second")

    first_node = _node(db, first, code="edge-1")
    second_node = _node(db, second, code="edge-1")
    db.flush()

    assert first_node.id != second_node.id
    assert first_node.tenant_id != second_node.tenant_id


def test_driver_instance_accepts_edge_node_id(db):
    tenant = _tenant(db)
    node = _node(db, tenant)

    assigned = _instance(db, tenant, edge_node_id=node.id)
    assert assigned.edge_node_id == node.id

    unassigned = DriverInstance(
        tenant_id=tenant.id,
        driver_id=assigned.driver_id,
        name="inst-2",
        config={},
    )
    db.add(unassigned)
    db.flush()
    assert unassigned.edge_node_id is None


def test_cross_tenant_edge_rows_are_distinct(db):
    first = _tenant(db, code="first")
    second = _tenant(db, code="second")
    first_node = _node(db, first)
    second_node = _node(db, second)

    first_instance = _instance(db, first, edge_node_id=first_node.id)
    second_instance = _instance(db, second, edge_node_id=second_node.id)

    now = datetime.now(UTC)
    db.add_all(
        [
            EdgeMetric(tenant_id=first.id, node_id=first_node.id, time=now, cpu=1.0),
            EdgeMetric(tenant_id=second.id, node_id=second_node.id, time=now, cpu=2.0),
            EdgeTask(
                tenant_id=first.id,
                node_id=first_node.id,
                instance_id=first_instance.id,
                action="start",
            ),
            EdgeTask(
                tenant_id=second.id,
                node_id=second_node.id,
                instance_id=second_instance.id,
                action="stop",
            ),
        ]
    )
    db.flush()

    assert db.scalar(select(EdgeMetric).where(EdgeMetric.tenant_id == first.id)).cpu == 1.0
    assert db.scalar(select(EdgeMetric).where(EdgeMetric.tenant_id == second.id)).cpu == 2.0
    assert len(db.scalars(select(EdgeTask)).all()) == 2
