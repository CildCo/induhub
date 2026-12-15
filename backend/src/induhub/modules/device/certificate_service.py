"""Tenant-scoped device certificate lifecycle operations."""

from __future__ import annotations

from datetime import UTC, datetime

from cryptography import x509
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from induhub.core.config import settings
from induhub.core.errors import AppError
from induhub.modules.device.certificate_models import DeviceCertificate
from induhub.modules.device.models import Device
from induhub.modules.device.x509 import (
    MAX_VALIDITY_DAYS,
    MIN_VALIDITY_DAYS,
    CAKey,
    IssuedCertificate,
    issue_certificate,
    load_ca,
    load_ca_certificate,
)
from induhub.modules.tenant.models import Tenant

MAX_NAME_LENGTH = 64
MAX_REASON_LENGTH = 255
ISSUABLE_LIFECYCLE_STATUSES = frozenset({"pre_registered", "active"})


def load_ca_from_settings() -> tuple[x509.Certificate, CAKey]:
    """Load the operator CA configured through application settings.

    This is the only CA entry point used by the API/service layer; it raises
    :class:`~induhub.modules.device.x509.X509Unavailable` (503) when the files
    are absent or invalid.  The private key stays in memory and is never
    returned to callers other than the signer.
    """
    return load_ca(settings.ca_cert_file, settings.ca_key_file, settings.ca_key_password)


def load_ca_certificate_from_settings() -> x509.Certificate:
    """Load only the public CA certificate for the ``GET /x509/ca`` endpoint.

    The download must not depend on the private key being mounted or readable.
    """
    return load_ca_certificate(settings.ca_cert_file)


def _device_or_404(db: Session, tenant_id: int, device_id: int) -> Device:
    device = db.scalar(
        select(Device).where(
            Device.id == device_id,
            Device.tenant_id == tenant_id,
        )
    )
    if device is None:
        raise AppError("NOT_FOUND_DEVICE", "设备不存在", status_code=404)
    return device


def _tenant_or_404(db: Session, tenant_id: int) -> Tenant:
    tenant = db.scalar(select(Tenant).where(Tenant.id == tenant_id))
    if tenant is None:
        raise AppError("NOT_FOUND_TENANT", "租户不存在", status_code=404)
    return tenant


def _ensure_issuable(device: Device) -> None:
    """Only pre-registered or active devices may receive certificates.

    Mirrors device credential issuance so a disabled or retired device cannot
    acquire new key material.
    """
    if device.lifecycle_status not in ISSUABLE_LIFECYCLE_STATUSES:
        raise AppError(
            "CONFLICT_DEVICE_STATE",
            "仅预注册或已激活设备可以签发证书",
            status_code=409,
            details={"current": device.lifecycle_status},
        )


def _certificate_or_404(
    db: Session, tenant_id: int, device_id: int, certificate_id: int
) -> DeviceCertificate:
    certificate = db.scalar(
        select(DeviceCertificate).where(
            DeviceCertificate.id == certificate_id,
            DeviceCertificate.tenant_id == tenant_id,
            DeviceCertificate.device_id == device_id,
        )
    )
    if certificate is None:
        raise AppError("NOT_FOUND_CERTIFICATE", "证书不存在", status_code=404)
    return certificate


def _validity_days(value: int | None) -> int:
    days = settings.cert_default_days if value is None else value
    if days < MIN_VALIDITY_DAYS or days > MAX_VALIDITY_DAYS:
        raise AppError(
            "VALID_BAD_INPUT",
            f"有效期天数必须在 {MIN_VALIDITY_DAYS} 到 {MAX_VALIDITY_DAYS} 之间",
            status_code=400,
            details={"validity_days": days},
        )
    return days


def _valid_name(name: str) -> str:
    """Bound the certificate name at the service seam, not only in schemas."""
    candidate = name.strip()
    if not candidate or len(candidate) > MAX_NAME_LENGTH:
        raise AppError(
            "VALID_BAD_INPUT",
            f"证书名称长度必须在 1 到 {MAX_NAME_LENGTH} 之间",
            status_code=422,
        )
    return candidate


def _valid_reason(reason: str | None) -> str | None:
    """Bound the revocation reason at the service seam."""
    if reason is None:
        return None
    candidate = reason.strip()
    if len(candidate) > MAX_REASON_LENGTH:
        raise AppError(
            "VALID_BAD_INPUT",
            f"吊销原因不能超过 {MAX_REASON_LENGTH} 个字符",
            status_code=422,
        )
    # A blank reason is stored as NULL rather than an empty string.
    return candidate or None


def _is_uniqueness_conflict(exc: IntegrityError) -> bool:
    """Recognize serial/CN/fingerprint uniqueness violations.

    The model only declares unique constraints on those derived columns, so a
    database uniqueness error here can only mean a random collision.  Other
    integrity errors are re-raised rather than masked as a generic 409.
    """
    message = str(getattr(exc, "orig", exc)).lower()
    return "unique" in message or "duplicate key" in message


def _build_certificate(
    db: Session,
    *,
    tenant_id: int,
    device_id: int,
    tenant_code: str,
    device_code: str,
    name: str,
    days: int,
    created_by: int | None,
    ca_cert: x509.Certificate,
    ca_key: CAKey,
) -> tuple[IssuedCertificate, DeviceCertificate]:
    issued = issue_certificate(
        ca_cert, ca_key, tenant_code, device_code, name, days
    )
    row = DeviceCertificate(
        tenant_id=tenant_id,
        device_id=device_id,
        name=name,
        serial=issued.serial,
        subject_cn=issued.subject_cn,
        fingerprint_sha256=issued.fingerprint_sha256,
        not_before=issued.not_before,
        not_after=issued.not_after,
        status="active",
        created_at=datetime.now(UTC),
        created_by=created_by,
    )
    db.add(row)
    return issued, row


def create_certificate(
    db: Session,
    tenant_id: int,
    device_id: int,
    name: str = "default",
    validity_days: int | None = None,
    created_by: int | None = None,
) -> tuple[IssuedCertificate, DeviceCertificate]:
    """Issue a device certificate, retrying once on a uniqueness collision.

    The retry exists because serial, CN and fingerprint are all derived from
    a random serial; a collision is practically impossible but a retry keeps
    concurrent issuance from failing spuriously.
    """
    device = _device_or_404(db, tenant_id, device_id)
    _ensure_issuable(device)
    tenant = _tenant_or_404(db, tenant_id)
    days = _validity_days(validity_days)
    effective_name = _valid_name(name)
    ca_cert, ca_key = load_ca_from_settings()
    tenant_code = tenant.code
    device_code = device.code

    issued: IssuedCertificate | None = None
    row: DeviceCertificate | None = None
    for attempt in range(2):
        issued, row = _build_certificate(
            db,
            tenant_id=tenant_id,
            device_id=device_id,
            tenant_code=tenant_code,
            device_code=device_code,
            name=effective_name,
            days=days,
            created_by=created_by,
            ca_cert=ca_cert,
            ca_key=ca_key,
        )
        try:
            db.commit()
            return issued, row
        except IntegrityError as exc:
            db.rollback()
            if not _is_uniqueness_conflict(exc):
                raise
            if attempt == 1:
                raise AppError(
                    "CONFLICT_CERTIFICATE", "证书序列号或指纹冲突", status_code=409
                ) from None
    raise AssertionError("unreachable")  # pragma: no cover


def list_certificates(
    db: Session, tenant_id: int, device_id: int
) -> list[DeviceCertificate]:
    _device_or_404(db, tenant_id, device_id)
    rows = db.scalars(
        select(DeviceCertificate)
        .where(
            DeviceCertificate.tenant_id == tenant_id,
            DeviceCertificate.device_id == device_id,
        )
        .order_by(
            DeviceCertificate.created_at.desc(),
            DeviceCertificate.id.desc(),
        )
    ).all()
    return list(rows)


def revoke_certificate(
    db: Session,
    tenant_id: int,
    device_id: int,
    certificate_id: int,
    reason: str | None = None,
    now: datetime | None = None,
) -> DeviceCertificate:
    """Revoke a certificate.  Repeating the call is idempotent."""
    _device_or_404(db, tenant_id, device_id)
    certificate = _certificate_or_404(db, tenant_id, device_id, certificate_id)
    effective_reason = _valid_reason(reason)
    if certificate.status == "revoked" or certificate.revoked_at is not None:
        return certificate
    certificate.status = "revoked"
    certificate.revoked_at = now or datetime.now(UTC)
    certificate.revoke_reason = effective_reason
    db.commit()
    return certificate


def rotate_certificate(
    db: Session,
    tenant_id: int,
    device_id: int,
    certificate_id: int,
    name: str | None = None,
    validity_days: int | None = None,
    revoke_old: bool = False,
    created_by: int | None = None,
    now: datetime | None = None,
) -> tuple[IssuedCertificate, DeviceCertificate]:
    """Issue a replacement certificate in one transaction.

    By default the old certificate stays valid, which allows an overlap
    window; when ``revoke_old`` is true it is marked revoked as part of the
    same transaction.
    """
    device = _device_or_404(db, tenant_id, device_id)
    _ensure_issuable(device)
    tenant = _tenant_or_404(db, tenant_id)
    days = _validity_days(validity_days)
    requested_name = _valid_name(name) if name is not None else None
    ca_cert, ca_key = load_ca_from_settings()
    tenant_code = tenant.code
    device_code = device.code

    issued: IssuedCertificate | None = None
    row: DeviceCertificate | None = None
    for attempt in range(2):
        old = _certificate_or_404(db, tenant_id, device_id, certificate_id)
        effective_name = requested_name or old.name
        issued, row = _build_certificate(
            db,
            tenant_id=tenant_id,
            device_id=device_id,
            tenant_code=tenant_code,
            device_code=device_code,
            name=effective_name,
            days=days,
            created_by=created_by,
            ca_cert=ca_cert,
            ca_key=ca_key,
        )
        if revoke_old and old.status != "revoked" and old.revoked_at is None:
            old.status = "revoked"
            old.revoked_at = now or datetime.now(UTC)
            old.revoke_reason = "rotated"
        try:
            db.commit()
            return issued, row
        except IntegrityError as exc:
            db.rollback()
            if not _is_uniqueness_conflict(exc):
                raise
            if attempt == 1:
                raise AppError(
                    "CONFLICT_CERTIFICATE", "证书序列号或指纹冲突", status_code=409
                ) from None
    raise AssertionError("unreachable")  # pragma: no cover
