"""HTTP routes for tenant dashboard documents and sharing."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from induhub.core.db import get_db
from induhub.core.deps import require_tenant_permission
from induhub.core.errors import AppError
from induhub.core.principal import Principal
from induhub.modules.dashboard import service
from induhub.modules.dashboard.schemas import (
    DashboardListOut,
    DashboardOut,
    DashboardShareOut,
    DashboardSummaryOut,
)

router = APIRouter(prefix="/dashboards", tags=["dashboards"])

_REQUIRE_READ = require_tenant_permission("dashboard.dashboard.read")


def _tenant_level(permission: str):
    dependency = require_tenant_permission(permission)

    def require(
        principal: Principal = Depends(dependency),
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
                "PERM_DENIED", "看板操作需要租户级权限", status_code=403
            )
        return principal

    return require


_REQUIRE_WRITE = _tenant_level("dashboard.dashboard.write")
_REQUIRE_SHARE = _tenant_level("dashboard.dashboard.share")


def _summary(dashboard) -> DashboardSummaryOut:
    return DashboardSummaryOut(
        id=dashboard.id,
        code=dashboard.code,
        name=dashboard.name,
        description=dashboard.description,
        widget_count=len(dashboard.widgets or []),
        version=dashboard.version,
        is_public=dashboard.is_public,
        is_template=dashboard.is_template,
        created_at=dashboard.created_at,
        updated_at=dashboard.updated_at,
    )


@router.get("", response_model=DashboardListOut)
def list_dashboards(
    q: str | None = None,
    template: bool | None = None,
    page: int = Query(default=1, ge=1),
    limit: int = Query(
        default=service.LIST_DEFAULT, ge=1, le=service.LIST_MAX
    ),
    principal: Principal = Depends(_REQUIRE_READ),
    db: Session = Depends(get_db),
):
    items, total = service.list_dashboards(
        db,
        principal.tenant_id,
        q=q,
        template=template,
        page=page,
        limit=limit,
    )
    return DashboardListOut(
        items=[_summary(item) for item in items],
        total=total,
        page=page,
        limit=limit,
    )


@router.post("", status_code=201, response_model=DashboardOut)
def create_dashboard(
    payload: dict,
    principal: Principal = Depends(_REQUIRE_WRITE),
    db: Session = Depends(get_db),
):
    return service.create_dashboard(
        db, principal.tenant_id, payload, principal.user_id
    )


@router.post(
    "/import", status_code=201, response_model=DashboardOut
)
def import_dashboard(
    payload: dict,
    principal: Principal = Depends(_REQUIRE_WRITE),
    db: Session = Depends(get_db),
):
    return service.import_dashboard(
        db, principal.tenant_id, payload, principal.user_id
    )


@router.get("/{dashboard_id}", response_model=DashboardOut)
def get_dashboard(
    dashboard_id: int,
    principal: Principal = Depends(_REQUIRE_READ),
    db: Session = Depends(get_db),
):
    return service.get_dashboard(db, principal.tenant_id, dashboard_id)


@router.get("/{dashboard_id}/entities")
def get_dashboard_entities(
    dashboard_id: int,
    principal: Principal = Depends(_REQUIRE_READ),
    db: Session = Depends(get_db),
):
    dashboard = service.get_dashboard(
        db, principal.tenant_id, dashboard_id
    )
    return {"items": service.resolve_entities(db, dashboard)}


@router.put("/{dashboard_id}", response_model=DashboardOut)
def update_dashboard(
    dashboard_id: int,
    payload: dict,
    principal: Principal = Depends(_REQUIRE_WRITE),
    db: Session = Depends(get_db),
):
    return service.update_dashboard(
        db, principal.tenant_id, dashboard_id, payload
    )


@router.delete("/{dashboard_id}", status_code=204)
def delete_dashboard(
    dashboard_id: int,
    principal: Principal = Depends(_REQUIRE_WRITE),
    db: Session = Depends(get_db),
):
    service.delete_dashboard(db, principal.tenant_id, dashboard_id)
    return Response(status_code=204)


@router.post(
    "/{dashboard_id}/duplicate",
    status_code=201,
    response_model=DashboardOut,
)
def duplicate_dashboard(
    dashboard_id: int,
    principal: Principal = Depends(_REQUIRE_WRITE),
    db: Session = Depends(get_db),
):
    return service.duplicate_dashboard(
        db, principal.tenant_id, dashboard_id, principal.user_id
    )


@router.post(
    "/{dashboard_id}/share", response_model=DashboardShareOut
)
def share_dashboard(
    dashboard_id: int,
    principal: Principal = Depends(_REQUIRE_SHARE),
    db: Session = Depends(get_db),
):
    token, url_path = service.share_dashboard(
        db, principal.tenant_id, dashboard_id
    )
    return DashboardShareOut(token=token, url_path=url_path)


@router.post(
    "/{dashboard_id}/share/revoke", response_model=DashboardOut
)
def revoke_share(
    dashboard_id: int,
    principal: Principal = Depends(_REQUIRE_SHARE),
    db: Session = Depends(get_db),
):
    return service.revoke_share(db, principal.tenant_id, dashboard_id)


@router.get("/{dashboard_id}/export")
def export_dashboard(
    dashboard_id: int,
    principal: Principal = Depends(_REQUIRE_READ),
    db: Session = Depends(get_db),
):
    dashboard = service.get_dashboard(
        db, principal.tenant_id, dashboard_id
    )
    body = json.dumps(
        service.export_document(dashboard),
        ensure_ascii=False,
        indent=2,
    )
    filename = f"dashboard-{dashboard.code}.json"
    return Response(
        content=body,
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "private, no-store",
        },
    )
