"""HTTP routes for OTA jobs and device delivery.

Tenant operators create and drive rollouts under ``/ota/jobs``.  Devices
authenticate with their existing secret and use the ``/ingest/http`` family to
list their targets, download the artifact with HTTP Range and report progress.
"""

from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import Response, StreamingResponse
from sqlalchemy.orm import Session

from induhub.core.db import get_db
from induhub.core.deps import require_tenant_permission
from induhub.core.errors import AppError
from induhub.core.principal import Principal
from induhub.core.scope import scoped_device_or_error
from induhub.modules.device.models import Device
from induhub.modules.device.service import authenticate_device
from induhub.modules.ota import job_service, package_service
from induhub.modules.ota.deps import get_ota_storage, require_ota_enabled
from induhub.modules.ota.job_schemas import (
    DeviceJobListOut,
    DeviceStatusIn,
    DeviceStatusOut,
    JobCreateIn,
    JobDetailOut,
    JobListOut,
    JobOut,
    TenantDeviceJobListOut,
)
from induhub.modules.ota.schemas import PublicKeyOut
from induhub.modules.ota.storage import (
    OtaStorage,
    content_range_header,
    unsatisfied_range_header,
)

router = APIRouter(
    prefix="/ota",
    tags=["ota"],
    dependencies=[Depends(require_ota_enabled)],
)
device_router = APIRouter(
    tags=["ota-device"],
    dependencies=[Depends(require_ota_enabled)],
)

_REQUIRE_READ = require_tenant_permission("device.ota.read")
_REQUIRE_WRITE = require_tenant_permission("device.ota.write")

CONTENT_TYPE = "application/octet-stream"
LIST_DEFAULT = 200
LIST_MAX = 500


class _InvalidRange(Exception):
    """Signals an unsatisfiable Range request (HTTP 416)."""


def _authenticate(db: Session, identity: str, secret: str | None) -> Device:
    device = authenticate_device(db, identity, secret or "")
    if device is None:
        raise AppError("AUTH_DEVICE_INVALID", "设备认证失败", status_code=401)
    return device


# ---------------------------------------------------------------------------
# Tenant job API
# ---------------------------------------------------------------------------


@router.post("/jobs", status_code=201, response_model=JobOut)
def create_job(
    payload: JobCreateIn,
    principal: Principal = Depends(_REQUIRE_WRITE),
    db: Session = Depends(get_db),
):
    return job_service.create_job(
        db, principal, payload, created_by=principal.user_id
    )


@router.get("/jobs", response_model=JobListOut)
def list_jobs(
    limit: int = Query(default=LIST_DEFAULT, ge=1, le=LIST_MAX),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(_REQUIRE_READ),
    db: Session = Depends(get_db),
):
    items, total = job_service.list_jobs(
        db, principal, limit=limit, offset=offset
    )
    return JobListOut(items=items, total=total)


@router.get(
    "/devices/{device_id}/jobs", response_model=TenantDeviceJobListOut
)
def list_device_job_targets(
    device_id: int,
    limit: int = Query(default=LIST_DEFAULT, ge=1, le=LIST_MAX),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(_REQUIRE_READ),
    db: Session = Depends(get_db),
):
    """Target rows for one device, joined with job and package summaries."""
    device = scoped_device_or_error(
        db, device_id, principal.tenant_id, principal.scope
    )
    items, total = job_service.list_tenant_device_targets(
        db, device, limit=limit, offset=offset
    )
    return TenantDeviceJobListOut(items=items, total=total)


@router.get("/jobs/{job_id}", response_model=JobDetailOut)
def get_job(
    job_id: int,
    principal: Principal = Depends(_REQUIRE_READ),
    db: Session = Depends(get_db),
):
    return job_service.get_job_detail(db, principal, job_id)


@router.post("/jobs/{job_id}/start", response_model=JobOut)
def start_job(
    job_id: int,
    principal: Principal = Depends(_REQUIRE_WRITE),
    db: Session = Depends(get_db),
):
    return job_service.start_job(db, principal, job_id)


@router.post("/jobs/{job_id}/advance", response_model=JobOut)
def advance_job(
    job_id: int,
    principal: Principal = Depends(_REQUIRE_WRITE),
    db: Session = Depends(get_db),
):
    return job_service.advance_job(db, principal, job_id)


@router.post("/jobs/{job_id}/cancel", response_model=JobOut)
def cancel_job(
    job_id: int,
    principal: Principal = Depends(_REQUIRE_WRITE),
    db: Session = Depends(get_db),
):
    return job_service.cancel_job(db, principal, job_id)


@router.post("/jobs/{job_id}/rollback", response_model=JobOut)
def rollback_job(
    job_id: int,
    principal: Principal = Depends(_REQUIRE_WRITE),
    db: Session = Depends(get_db),
):
    return job_service.rollback_job(db, principal, job_id)


# ---------------------------------------------------------------------------
# Artifact response helpers
# ---------------------------------------------------------------------------


def _parse_range(value: str, total: int) -> tuple[int, int]:
    """Parse one ``bytes=`` Range value into an inclusive (start, end).

    Only a single range is accepted.  Suffix ranges (``bytes=-N``), open-ended
    ranges (``bytes=N-``) and closed ranges are supported; anything else is
    unsatisfiable for this response.
    """
    text = value.strip()
    if not text.lower().startswith("bytes="):
        raise _InvalidRange
    spec = text[len("bytes=") :].strip()
    if not spec or "," in spec or "-" not in spec:
        raise _InvalidRange
    start_text, end_text = (part.strip() for part in spec.split("-", 1))
    if not start_text and not end_text:
        raise _InvalidRange
    if total <= 0:
        raise _InvalidRange

    if not start_text:
        try:
            suffix = int(end_text)
        except ValueError:
            raise _InvalidRange from None
        if suffix <= 0:
            raise _InvalidRange
        start = max(0, total - suffix)
        return start, total - 1

    try:
        start = int(start_text)
    except ValueError:
        raise _InvalidRange from None
    if start < 0 or start >= total:
        raise _InvalidRange
    if not end_text:
        return start, total - 1
    try:
        end = int(end_text)
    except ValueError:
        raise _InvalidRange from None
    if end < start:
        raise _InvalidRange
    return start, min(end, total - 1)


def _content_disposition(name: str) -> str:
    """Build an ASCII-only ``Content-Disposition`` value.

    Starlette encodes header values as Latin-1, so raw Unicode would fail for
    non-Latin names.  A plain ASCII ``filename`` fallback is emitted for old
    clients and the exact UTF-8 name is carried percent-encoded in
    ``filename*`` (RFC 5987).
    """
    text = "".join(
        char for char in str(name) if ord(char) >= 32 and ord(char) != 127
    )
    fallback_chars: list[str] = []
    for char in text:
        if ord(char) >= 128:
            fallback_chars.append("_")
        elif char in '";\\':
            # Strip separators and quoting characters from the plain value.
            continue
        else:
            fallback_chars.append(char)
    fallback = "".join(fallback_chars).strip()
    if not fallback.strip("_."):
        fallback = "firmware.bin"
    encoded = quote(text, safe="")
    return f'attachment; filename="{fallback}"; filename*=UTF-8\'\'{encoded}'


def _artifact_headers(package_file_name: str) -> dict[str, str]:
    return {
        "Accept-Ranges": "bytes",
        "Cache-Control": "private, no-store",
        "Vary": "X-Device-Secret",
        "Content-Disposition": _content_disposition(package_file_name),
    }


def _unsatisfiable(total: int) -> Response:
    return Response(
        status_code=416,
        headers={
            "Accept-Ranges": "bytes",
            "Cache-Control": "private, no-store",
            "Vary": "X-Device-Secret",
            "Content-Range": unsatisfied_range_header(total),
        },
    )


def _artifact_response(
    storage: OtaStorage,
    package_file_name: str,
    relative: str,
    range_header: str | None,
) -> Response:
    total = storage.size(relative)
    headers = _artifact_headers(package_file_name)
    if range_header is None or not range_header.strip():
        headers["Content-Length"] = str(total)
        return StreamingResponse(
            storage.iter_range(relative, 0, total - 1),
            status_code=200,
            media_type=CONTENT_TYPE,
            headers=headers,
        )
    try:
        start, end = _parse_range(range_header, total)
    except _InvalidRange:
        return _unsatisfiable(total)
    headers["Content-Range"] = content_range_header(start, end, total)
    headers["Content-Length"] = str(end - start + 1)
    return StreamingResponse(
        storage.iter_range(relative, start, end),
        status_code=206,
        media_type=CONTENT_TYPE,
        headers=headers,
    )


# ---------------------------------------------------------------------------
# Device delivery
# ---------------------------------------------------------------------------


def _device_jobs(
    db: Session, identity: str, secret: str | None
) -> DeviceJobListOut:
    device = _authenticate(db, identity, secret)
    return DeviceJobListOut(items=job_service.list_device_targets(db, device))


def _device_artifact(
    db: Session,
    identity: str,
    secret: str | None,
    job_id: int,
    range_header: str | None,
) -> Response:
    # Authenticate and authorize the target before touching storage.
    device = _authenticate(db, identity, secret)
    package = job_service.device_package_for_job(db, device, job_id)
    storage = get_ota_storage()
    return _artifact_response(
        storage, package.file_name, package.storage_path, range_header
    )


def _device_status(
    db: Session, identity: str, secret: str | None, job_id: int, payload: DeviceStatusIn
) -> DeviceStatusOut:
    device = _authenticate(db, identity, secret)
    return job_service.report_device_status(db, device, job_id, payload)


def _device_public_key(
    db: Session, identity: str, secret: str | None
) -> PublicKeyOut:
    _authenticate(db, identity, secret)
    return PublicKeyOut(public_key_pem=package_service.public_key_pem())


@device_router.get(
    "/ingest/http/{device_code}/ota/public-key",
    response_model=PublicKeyOut,
)
def device_public_key(
    device_code: str,
    x_device_secret: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    return _device_public_key(db, device_code, x_device_secret)


@device_router.get(
    "/ingest/http/{tenant_code}/{device_code}/ota/public-key",
    response_model=PublicKeyOut,
)
def device_public_key_qualified(
    tenant_code: str,
    device_code: str,
    x_device_secret: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    return _device_public_key(
        db, f"{tenant_code}/{device_code}", x_device_secret
    )


@device_router.get(
    "/ingest/http/{device_code}/ota/jobs", response_model=DeviceJobListOut
)
def device_jobs(
    device_code: str,
    x_device_secret: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    return _device_jobs(db, device_code, x_device_secret)


@device_router.get(
    "/ingest/http/{tenant_code}/{device_code}/ota/jobs",
    response_model=DeviceJobListOut,
)
def device_jobs_qualified(
    tenant_code: str,
    device_code: str,
    x_device_secret: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    return _device_jobs(db, f"{tenant_code}/{device_code}", x_device_secret)


@device_router.get("/ingest/http/{device_code}/ota/jobs/{job_id}/artifact")
def device_artifact(
    device_code: str,
    job_id: int,
    range_header: str | None = Header(default=None, alias="Range"),
    x_device_secret: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    return _device_artifact(
        db, device_code, x_device_secret, job_id, range_header
    )


@device_router.get(
    "/ingest/http/{tenant_code}/{device_code}/ota/jobs/{job_id}/artifact"
)
def device_artifact_qualified(
    tenant_code: str,
    device_code: str,
    job_id: int,
    range_header: str | None = Header(default=None, alias="Range"),
    x_device_secret: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    return _device_artifact(
        db,
        f"{tenant_code}/{device_code}",
        x_device_secret,
        job_id,
        range_header,
    )


@device_router.post(
    "/ingest/http/{device_code}/ota/jobs/{job_id}/status",
    response_model=DeviceStatusOut,
)
def device_status(
    device_code: str,
    job_id: int,
    payload: DeviceStatusIn,
    x_device_secret: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    return _device_status(db, device_code, x_device_secret, job_id, payload)


@device_router.post(
    "/ingest/http/{tenant_code}/{device_code}/ota/jobs/{job_id}/status",
    response_model=DeviceStatusOut,
)
def device_status_qualified(
    tenant_code: str,
    device_code: str,
    job_id: int,
    payload: DeviceStatusIn,
    x_device_secret: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    return _device_status(
        db, f"{tenant_code}/{device_code}", x_device_secret, job_id, payload
    )
