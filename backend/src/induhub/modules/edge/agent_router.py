"""Edge agent API: node-token authentication, heartbeat and reconciliation."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Header
from sqlalchemy.orm import Session

from induhub.core.db import get_db
from induhub.core.errors import AppError
from induhub.core.principal import ensure_active_tenant
from induhub.modules.edge import service
from induhub.modules.edge.models import EdgeNode
from induhub.modules.edge.schemas import (
    AgentHeartbeatIn,
    AgentHeartbeatOut,
    AgentLogsIn,
    AgentLogsOut,
    AgentReportIn,
    AgentReportOut,
    AgentTaskListOut,
    DesiredStateOut,
)

router = APIRouter(prefix="/edge/agent", tags=["edge-agent"])


def get_edge_node(
    x_edge_code: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> EdgeNode:
    """Authenticate an agent with its code plus hashed node token.

    The node token is distinct from a user JWT and is checked with the same
    argon2 hashing used for passwords. Unknown code, wrong token and missing
    credentials all return 401.
    """
    if (
        not x_edge_code
        or not x_edge_code.strip()
        or not authorization
        or not authorization.startswith("Bearer ")
    ):
        raise AppError("AUTH_EDGE_INVALID", "边缘节点认证失败", status_code=401)

    token = authorization.removeprefix("Bearer ").strip()
    node = service.authenticate_agent(db, x_edge_code.strip(), token)
    if node is None:
        raise AppError("AUTH_EDGE_INVALID", "边缘节点认证失败", status_code=401)
    ensure_active_tenant(db, node.tenant_id)
    return node


@router.post("/heartbeat", response_model=AgentHeartbeatOut)
def heartbeat(
    payload: AgentHeartbeatIn,
    node: EdgeNode = Depends(get_edge_node),
    db: Session = Depends(get_db),
):
    return service.heartbeat(db, node, payload)


@router.get("/desired-state", response_model=DesiredStateOut)
def desired_state(
    node: EdgeNode = Depends(get_edge_node),
    db: Session = Depends(get_db),
):
    return service.desired_state(db, node)


@router.get("/tasks", response_model=AgentTaskListOut)
def agent_tasks(
    status: Literal["pending", "running"] | None = None,
    node: EdgeNode = Depends(get_edge_node),
    db: Session = Depends(get_db),
):
    """Pending (and by default running) tasks for this node, newest first."""
    return service.agent_tasks(db, node, status=status)


@router.post("/report", response_model=AgentReportOut)
def report(
    payload: AgentReportIn,
    node: EdgeNode = Depends(get_edge_node),
    db: Session = Depends(get_db),
):
    return service.report(db, node, payload)


@router.post("/logs", response_model=AgentLogsOut)
def append_logs(
    payload: AgentLogsIn,
    node: EdgeNode = Depends(get_edge_node),
    db: Session = Depends(get_db),
):
    return service.append_logs(db, node, payload)
