"""HTTP routes for device certificate lifecycle management."""

from __future__ import annotations

from cryptography.hazmat.primitives import serialization
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from induhub.core.db import get_db
from induhub.core.deps import require_tenant_permission
from induhub.core.principal import Principal
from induhub.core.scope import scoped_device_or_error
from induhub.modules.device import certificate_service
from induhub.modules.device.certificate_models import DeviceCertificate
from induhub.modules.device.certificate_schemas import (
    CaOut,
    CertificateIssueIn,
    CertificateListOut,
    CertificateOut,
    CertificateRevokeIn,
    CertificateRevokeOut,
    CertificateRotateIn,
    IssuedCertificateOut,
)
from induhub.modules.device.models import Device
from induhub.modules.device.x509 import IssuedCertificate, certificate_status

router = APIRouter(tags=["device"])

READ_PERMISSION = "device.certificate.read"
WRITE_PERMISSION = "device.certificate.write"


def _device_or_error(db: Session, device_id: int, principal: Principal) -> Device:
    return scoped_device_or_error(
        db, device_id, principal.tenant_id, principal.scope
    )


def _certificate_out(row: DeviceCertificate) -> CertificateOut:
    """Serialize a row, deriving ``expired`` at read time."""
    return CertificateOut(
        id=row.id,
        name=row.name,
        serial=row.serial,
        subject_cn=row.subject_cn,
        fingerprint_sha256=row.fingerprint_sha256,
        not_before=row.not_before,
        not_after=row.not_after,
        status=certificate_status(row),
        revoked_at=row.revoked_at,
        revoke_reason=row.revoke_reason,
        created_at=row.created_at,
    )


def _issued_out(
    issued: IssuedCertificate, row: DeviceCertificate
) -> IssuedCertificateOut:
    return IssuedCertificateOut(
        certificate_id=row.id,
        name=row.name,
        serial=issued.serial,
        subject_cn=issued.subject_cn,
        fingerprint_sha256=issued.fingerprint_sha256,
        certificate_pem=issued.certificate_pem,
        private_key_pem=issued.private_key_pem,
        not_before=issued.not_before,
        not_after=issued.not_after,
    )


@router.get(
    "/devices/{device_id}/certificates", response_model=CertificateListOut
)
def list_device_certificates(
    device_id: int,
    principal: Principal = Depends(require_tenant_permission(READ_PERMISSION)),
    db: Session = Depends(get_db),
):
    _device_or_error(db, device_id, principal)
    rows = certificate_service.list_certificates(
        db, principal.tenant_id, device_id
    )
    return {"items": [_certificate_out(row) for row in rows]}


@router.post(
    "/devices/{device_id}/certificates",
    status_code=201,
    response_model=IssuedCertificateOut,
)
def issue_device_certificate(
    device_id: int,
    payload: CertificateIssueIn | None = None,
    principal: Principal = Depends(require_tenant_permission(WRITE_PERMISSION)),
    db: Session = Depends(get_db),
):
    _device_or_error(db, device_id, principal)
    body = payload or CertificateIssueIn()
    issued, row = certificate_service.create_certificate(
        db,
        principal.tenant_id,
        device_id,
        name=body.name,
        validity_days=body.validity_days,
        created_by=principal.user_id,
    )
    return _issued_out(issued, row)


@router.post(
    "/devices/{device_id}/certificates/{certificate_id}/revoke",
    response_model=CertificateRevokeOut,
)
def revoke_device_certificate(
    device_id: int,
    certificate_id: int,
    payload: CertificateRevokeIn | None = None,
    principal: Principal = Depends(require_tenant_permission(WRITE_PERMISSION)),
    db: Session = Depends(get_db),
):
    _device_or_error(db, device_id, principal)
    body = payload or CertificateRevokeIn()
    certificate_service.revoke_certificate(
        db,
        principal.tenant_id,
        device_id,
        certificate_id,
        reason=body.reason,
    )
    return {"revoked": True}


@router.post(
    "/devices/{device_id}/certificates/{certificate_id}/rotate",
    status_code=201,
    response_model=IssuedCertificateOut,
)
def rotate_device_certificate(
    device_id: int,
    certificate_id: int,
    payload: CertificateRotateIn | None = None,
    principal: Principal = Depends(require_tenant_permission(WRITE_PERMISSION)),
    db: Session = Depends(get_db),
):
    _device_or_error(db, device_id, principal)
    body = payload or CertificateRotateIn()
    issued, row = certificate_service.rotate_certificate(
        db,
        principal.tenant_id,
        device_id,
        certificate_id,
        name=body.name,
        validity_days=body.validity_days,
        revoke_old=body.revoke_old,
        created_by=principal.user_id,
    )
    return _issued_out(issued, row)


@router.get("/x509/ca", response_model=CaOut)
def get_ca_certificate(
    principal: Principal = Depends(require_tenant_permission(READ_PERMISSION)),
):
    """Return the public CA certificate only; the CA key never leaves disk."""
    ca_cert = certificate_service.load_ca_certificate_from_settings()
    return {
        "certificate_pem": ca_cert.public_bytes(serialization.Encoding.PEM).decode(
            "ascii"
        )
    }
