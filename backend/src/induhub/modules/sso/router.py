"""Admin CRUD and public OIDC login routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from induhub.core.db import get_db
from induhub.core.deps import require_tenant_permission
from induhub.core.errors import AppError
from induhub.core.principal import Principal
from induhub.modules.sso import service
from induhub.modules.sso.schemas import (
    SsoLoginOut,
    SsoProviderCreate,
    SsoProviderListOut,
    SsoProviderOut,
    SsoProviderTestOut,
    SsoProviderUpdate,
    SsoPublicProviderListOut,
)

router = APIRouter(prefix="/sso/providers", tags=["sso"])
public_router = APIRouter(prefix="/auth/sso", tags=["sso-auth"])

_REQUIRE_WRITE = require_tenant_permission("iam.user.write")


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
            "PERM_DENIED", "SSO 配置需要租户级权限", status_code=403
        )
    return principal


@router.get("", response_model=SsoProviderListOut)
def list_sso_providers(
    principal: Principal = Depends(_require_tenant_level),
    db: Session = Depends(get_db),
):
    return {"items": service.list_providers(db, principal.tenant_id)}


@router.post("", status_code=201, response_model=SsoProviderOut)
def create_sso_provider(
    payload: SsoProviderCreate,
    principal: Principal = Depends(_require_tenant_level),
    db: Session = Depends(get_db),
):
    provider = service.create_provider(db, principal.tenant_id, payload)
    return service.serialize_provider(provider)


@router.put("/{provider_id}", response_model=SsoProviderOut)
def update_sso_provider(
    provider_id: int,
    payload: SsoProviderUpdate,
    principal: Principal = Depends(_require_tenant_level),
    db: Session = Depends(get_db),
):
    provider = service.update_provider(
        db, principal.tenant_id, provider_id, payload
    )
    return service.serialize_provider(provider)


@router.delete("/{provider_id}", status_code=204)
def delete_sso_provider(
    provider_id: int,
    principal: Principal = Depends(_require_tenant_level),
    db: Session = Depends(get_db),
):
    service.delete_provider(db, principal.tenant_id, provider_id)
    return Response(status_code=204)


@router.post("/{provider_id}/test", response_model=SsoProviderTestOut)
def test_sso_provider(
    provider_id: int,
    principal: Principal = Depends(_require_tenant_level),
    db: Session = Depends(get_db),
):
    provider = service.get_provider(db, principal.tenant_id, provider_id)
    return service.test_provider(provider)


@public_router.get("/providers", response_model=SsoPublicProviderListOut)
def list_public_sso_providers(db: Session = Depends(get_db)):
    return {"items": service.list_public_providers(db)}


@public_router.get("/{provider_id}/login", response_model=SsoLoginOut)
def sso_login(
    provider_id: int,
    next_path: str = Query(default="/overview", alias="next"),
    db: Session = Depends(get_db),
):
    return {
        "authorization_url": service.build_login_url(
            db, provider_id, next_path
        )
    }


@public_router.get("/callback")
def sso_callback(
    code: str = Query(...),
    state: str = Query(...),
    db: Session = Depends(get_db),
):
    return RedirectResponse(
        service.callback(db, code, state), status_code=302
    )
