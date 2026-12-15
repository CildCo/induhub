from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field, field_validator
from pydantic_core import PydanticCustomError
from sqlalchemy.orm import Session

from induhub.core.api_keys import generate_api_key
from induhub.core.db import get_db
from induhub.core.deps import require_tenant_permission
from induhub.core.errors import AppError
from induhub.core.permissions import permissions_cover
from induhub.core.principal import Principal
from induhub.modules.iam.api_key_models import ApiKey

router = APIRouter(prefix="/api-keys", tags=["api-key"])


class ApiKeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    scopes: list[str] = Field(default_factory=list, max_length=256)
    expires_at: datetime | None = None

    @field_validator("expires_at")
    @classmethod
    def normalize_expires_at(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise PydanticCustomError("timezone_required", "expires_at 必须包含时区")
        return value.astimezone(UTC)


class ApiKeyOut(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    name: str
    prefix: str
    scopes: list[str]
    expires_at: datetime | None
    revoked: bool


@router.get("")
def list_api_keys(
    principal: Principal = Depends(require_tenant_permission("iam.api_key.read")),
    db: Session = Depends(get_db),
):
    items = (
        db.query(ApiKey)
        .filter(ApiKey.tenant_id == principal.tenant_id)
        .order_by(ApiKey.id.desc())
        .all()
    )
    return {"items": [ApiKeyOut.model_validate(key).model_dump() for key in items]}


@router.post("", status_code=201)
def create_api_key(
    payload: ApiKeyCreate,
    response: Response,
    principal: Principal = Depends(require_tenant_permission("iam.api_key.write")),
    db: Session = Depends(get_db),
):
    uncovered = [
        scope
        for scope in payload.scopes
        if not permissions_cover(principal.permissions, scope)
    ]
    if uncovered:
        raise AppError(
            "PERM_DENIED",
            f"不能授予超出当前用户权限的范围: {', '.join(uncovered)}",
            status_code=403,
        )
    raw, prefix, key_hash = generate_api_key()
    key = ApiKey(
        tenant_id=principal.tenant_id,
        name=payload.name,
        prefix=prefix,
        key_hash=key_hash,
        scopes=payload.scopes,
        expires_at=payload.expires_at,
    )
    db.add(key)
    db.commit()
    db.refresh(key)
    response.headers["Cache-Control"] = "no-store"
    return {"id": key.id, "key": raw, "prefix": prefix}


@router.delete("/{key_id}")
def revoke_api_key(
    key_id: int,
    principal: Principal = Depends(require_tenant_permission("iam.api_key.write")),
    db: Session = Depends(get_db),
):
    key = db.get(ApiKey, key_id)
    if key is None or key.tenant_id != principal.tenant_id:
        raise AppError("NOT_FOUND_API_KEY", "API Key 不存在", status_code=404)
    key.revoked = True
    db.commit()
    return {"revoked": True}
