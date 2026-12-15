"""HTTP routes for tenant rules, rule testing and execution history."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from induhub.core.db import get_db
from induhub.core.deps import require_tenant_permission
from induhub.core.errors import AppError
from induhub.core.principal import Principal
from induhub.modules.rules import service
from induhub.modules.rules.schemas import (
    RuleExecutionDetailOut,
    RuleExecutionListOut,
    RuleExecutionOut,
    RuleListOut,
    RuleOut,
    RuleSimulateIn,
    RuleTestActionOut,
    RuleTestConditionOut,
    RuleTestIn,
    RuleTestOut,
)

router = APIRouter(prefix="/rules", tags=["rules"])

_REQUIRE_READ = require_tenant_permission("rule.rule.read")
_REQUIRE_WRITE = require_tenant_permission("rule.rule.write")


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
            "PERM_DENIED", "规则写操作需要租户级权限", status_code=403
        )
    return principal


@router.get("", response_model=RuleListOut)
def list_rules(
    enabled: bool | None = None,
    trigger_type: str | None = None,
    severity: str | None = None,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=service.LIST_DEFAULT, ge=1, le=service.LIST_MAX),
    principal: Principal = Depends(_REQUIRE_READ),
    db: Session = Depends(get_db),
):
    items, total = service.list_rules(
        db,
        principal.tenant_id,
        enabled=enabled,
        trigger_type=trigger_type,
        severity=severity,
        page=page,
        limit=limit,
    )
    return RuleListOut(items=items, total=total, page=page, limit=limit)


@router.post("", status_code=201, response_model=RuleOut)
def create_rule(
    payload: dict,
    principal: Principal = Depends(_require_tenant_level),
    db: Session = Depends(get_db),
):
    return service.create_rule(
        db, principal.tenant_id, payload, principal.user_id
    )


@router.get("/{rule_id}", response_model=RuleOut)
def get_rule(
    rule_id: int,
    principal: Principal = Depends(_REQUIRE_READ),
    db: Session = Depends(get_db),
):
    return service.get_rule(db, principal.tenant_id, rule_id)


@router.put("/{rule_id}", response_model=RuleOut)
def update_rule(
    rule_id: int,
    payload: dict,
    principal: Principal = Depends(_require_tenant_level),
    db: Session = Depends(get_db),
):
    return service.update_rule(db, principal.tenant_id, rule_id, payload)


@router.delete("/{rule_id}", status_code=204)
def delete_rule(
    rule_id: int,
    principal: Principal = Depends(_require_tenant_level),
    db: Session = Depends(get_db),
):
    service.delete_rule(db, principal.tenant_id, rule_id)
    return Response(status_code=204)


def _test_out(result) -> RuleTestOut:
    return RuleTestOut(
        matched=result.matched,
        conditions=[
            RuleTestConditionOut(
                field=item.get("field", ""),
                op=item.get("op", ""),
                matched=bool(item.get("matched")),
                expected=item.get("expected"),
                actual=item.get("actual"),
            )
            for item in result.condition_details
        ],
        message=result.message,
        trigger_matched=result.trigger_matched,
        note=result.note,
        actions=[
            RuleTestActionOut(type=item.type, summary=item.summary)
            for item in result.actions
        ],
        would_create_alarm=result.would_create_alarm,
        side_effects=result.side_effects,
        summary=result.summary,
        affected_devices=list(result.affected_devices),
    )


@router.post("/simulate", response_model=RuleTestOut)
def simulate_rule(
    payload: RuleSimulateIn,
    principal: Principal = Depends(_REQUIRE_WRITE),
    db: Session = Depends(get_db),
):
    result = service.simulate_rule(
        db,
        principal.tenant_id,
        payload.rule,
        payload.context,
        payload.device_id,
    )
    return _test_out(result)


@router.post("/{rule_id}/test", response_model=RuleTestOut)
def test_rule(
    rule_id: int,
    payload: RuleTestIn,
    principal: Principal = Depends(_REQUIRE_WRITE),
    db: Session = Depends(get_db),
):
    result = service.test_rule(
        db, principal.tenant_id, rule_id, payload.context
    )
    return _test_out(result)


@router.get("/{rule_id}/executions", response_model=RuleExecutionListOut)
def list_executions(
    rule_id: int,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=service.LIST_DEFAULT, ge=1, le=service.LIST_MAX),
    principal: Principal = Depends(_REQUIRE_READ),
    db: Session = Depends(get_db),
):
    items, total = service.list_executions(
        db, principal.tenant_id, rule_id, page=page, limit=limit
    )
    return RuleExecutionListOut(
        items=[RuleExecutionOut.model_validate(item) for item in items],
        total=total,
        page=page,
        limit=limit,
    )


@router.get(
    "/{rule_id}/executions/{execution_id}",
    response_model=RuleExecutionDetailOut,
)
def get_execution(
    rule_id: int,
    execution_id: int,
    principal: Principal = Depends(_REQUIRE_READ),
    db: Session = Depends(get_db),
):
    return service.get_execution(
        db, principal.tenant_id, rule_id, execution_id
    )
