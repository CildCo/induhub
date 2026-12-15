"""HTTP routes for OTA packages, resumable uploads and the public key."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from induhub.core.config import settings
from induhub.core.db import get_db
from induhub.core.deps import require_tenant_permission
from induhub.core.errors import AppError
from induhub.core.principal import Principal
from induhub.modules.ota import package_service
from induhub.modules.ota.deps import get_ota_storage, require_ota_enabled
from induhub.modules.ota.models import OtaUpload
from induhub.modules.ota.schemas import (
    OtaStatusOut,
    PackageListOut,
    PackageOut,
    PublicKeyOut,
    UploadChunkOut,
    UploadCreateIn,
    UploadOut,
)
from induhub.modules.ota.storage import MAX_CHUNK_BYTES, OtaStorage

router = APIRouter(
    prefix="/ota",
    tags=["ota"],
    dependencies=[Depends(require_ota_enabled)],
)
meta_router = APIRouter(prefix="/ota", tags=["ota"])

LIST_DEFAULT = 200
LIST_MAX = 500

READ_PERMISSION = "device.ota.read"
WRITE_PERMISSION = "device.ota.write"

_REQUIRE_READ = require_tenant_permission(READ_PERMISSION)
_REQUIRE_WRITE = require_tenant_permission(WRITE_PERMISSION)


def _upload_out(row: OtaUpload) -> UploadOut:
    return UploadOut(
        upload_id=row.id,
        name=row.name,
        version=row.version,
        size_bytes=row.size_bytes,
        received_bytes=row.received_bytes,
        status=row.status,
        max_chunk_bytes=MAX_CHUNK_BYTES,
    )


async def _raw_chunk(
    request: Request,
    principal: Principal = Depends(_REQUIRE_WRITE),
) -> bytes:
    """Read one raw chunk, enforcing the 8 MiB bound before allocating it all.

    Reading the stream directly keeps the endpoint independent of the request
    content type, so a client that omits ``Content-Type`` still works.  The
    permission dependency is resolved before the body is read, so an
    unauthenticated request is rejected without buffering its payload.
    """
    blocks: list[bytes] = []
    received = 0
    async for block in request.stream():
        received += len(block)
        if received > MAX_CHUNK_BYTES:
            raise AppError(
                "OTA_CHUNK_TOO_LARGE",
                f"单个上传分片不能超过 {MAX_CHUNK_BYTES} 字节",
                status_code=413,
                details={"max_chunk_bytes": MAX_CHUNK_BYTES},
            )
        blocks.append(block)
    return b"".join(blocks)


@router.post("/uploads", status_code=201, response_model=UploadOut)
def create_upload(
    payload: UploadCreateIn,
    principal: Principal = Depends(_REQUIRE_WRITE),
    db: Session = Depends(get_db),
    storage: OtaStorage = Depends(get_ota_storage),
):
    row = package_service.create_upload(
        db, principal.tenant_id, payload, storage, created_by=principal.user_id
    )
    return _upload_out(row)


@router.put(
    "/uploads/{upload_id}",
    response_model=UploadChunkOut,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/octet-stream": {
                    "schema": {"type": "string", "format": "binary"}
                }
            },
        }
    },
)
def append_upload_chunk(
    upload_id: str,
    data: bytes = Depends(_raw_chunk),
    offset: int = Query(..., ge=0),
    principal: Principal = Depends(_REQUIRE_WRITE),
    db: Session = Depends(get_db),
    storage: OtaStorage = Depends(get_ota_storage),
):
    row = package_service.append_chunk(
        db, principal.tenant_id, upload_id, offset, data, storage
    )
    return UploadChunkOut(upload_id=row.id, received_bytes=row.received_bytes)


@router.get("/uploads/{upload_id}", response_model=UploadOut)
def get_upload(
    upload_id: str,
    principal: Principal = Depends(_REQUIRE_READ),
    db: Session = Depends(get_db),
    storage: OtaStorage = Depends(get_ota_storage),
):
    row = package_service.get_upload_state(
        db, principal.tenant_id, upload_id, storage
    )
    return _upload_out(row)


@router.delete("/uploads/{upload_id}")
def abort_upload(
    upload_id: str,
    principal: Principal = Depends(_REQUIRE_WRITE),
    db: Session = Depends(get_db),
    storage: OtaStorage = Depends(get_ota_storage),
):
    package_service.abort_upload(db, principal.tenant_id, upload_id, storage)
    return {"aborted": True}


@router.post(
    "/uploads/{upload_id}/complete", status_code=201, response_model=PackageOut
)
def complete_upload(
    upload_id: str,
    principal: Principal = Depends(_REQUIRE_WRITE),
    db: Session = Depends(get_db),
    storage: OtaStorage = Depends(get_ota_storage),
):
    package = package_service.complete_upload(
        db, principal.tenant_id, upload_id, storage
    )
    return PackageOut.model_validate(package)


@router.get("/packages", response_model=PackageListOut)
def list_packages(
    limit: int = Query(default=LIST_DEFAULT, ge=1, le=LIST_MAX),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(_REQUIRE_READ),
    db: Session = Depends(get_db),
):
    rows, total = package_service.list_packages(
        db, principal.tenant_id, limit=limit, offset=offset
    )
    return {
        "items": [PackageOut.model_validate(row) for row in rows],
        "total": total,
    }


@router.get("/packages/{package_id}", response_model=PackageOut)
def get_package(
    package_id: int,
    principal: Principal = Depends(_REQUIRE_READ),
    db: Session = Depends(get_db),
):
    return PackageOut.model_validate(
        package_service.get_package(db, principal.tenant_id, package_id)
    )


@router.delete("/packages/{package_id}")
def delete_package(
    package_id: int,
    principal: Principal = Depends(_REQUIRE_WRITE),
    db: Session = Depends(get_db),
    storage: OtaStorage = Depends(get_ota_storage),
):
    package_service.delete_package(db, principal.tenant_id, package_id, storage)
    return {"deleted": True}


@router.get("/public-key", response_model=PublicKeyOut)
def get_public_key(
    principal: Principal = Depends(_REQUIRE_READ),
):
    return PublicKeyOut(public_key_pem=package_service.public_key_pem())


@meta_router.get("/status", response_model=OtaStatusOut)
def get_ota_status(
    principal: Principal = Depends(_REQUIRE_READ),
):
    """Report feature availability; reachable even when OTA is disabled."""
    return OtaStatusOut(
        enabled=settings.ota_enabled, max_bytes=settings.ota_max_bytes
    )
