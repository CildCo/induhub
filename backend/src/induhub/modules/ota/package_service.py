"""Tenant-scoped OTA upload sessions and stored packages.

An upload is written to a ``.part`` file under ``uploads/``.  Completion checks
the durable byte count, signs the raw SHA-256 digest with the operator's
Ed25519 key, atomically promotes the artifact under ``packages/`` and inserts
the ``ota_package`` row.  Every lookup is filtered by tenant so a foreign or
missing identifier is indistinguishable and returns 404.

The filesystem is the source of truth for the durable offset: a crash between
an append and its offset commit leaves the file ahead of the row, so reads and
appends adopt the on-disk size before comparing a client offset.
"""

from __future__ import annotations

import logging
import os
import uuid
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from induhub.core.config import settings
from induhub.core.errors import AppError
from induhub.modules.ota.models import OtaJob, OtaPackage, OtaUpload
from induhub.modules.ota.schemas import UploadCreateIn
from induhub.modules.ota.signing import load_signing_key, sign_digest
from induhub.modules.ota.storage import MAX_CHUNK_BYTES, OtaStorage

logger = logging.getLogger(__name__)


def _upload_not_found() -> AppError:
    return AppError("NOT_FOUND_OTA_UPLOAD", "上传会话不存在", status_code=404)


def _package_not_found() -> AppError:
    return AppError("NOT_FOUND_OTA_PACKAGE", "OTA 包不存在", status_code=404)


def _state_conflict(message: str, status: str) -> AppError:
    return AppError(
        "OTA_UPLOAD_STATE",
        message,
        status_code=409,
        details={"status": status},
    )


def _default_file_name(name: str, version: str) -> str:
    return f"{name}-{version}.bin"


def _durable_size(
    storage: OtaStorage, upload_id: str, *, missing_ok: bool = False
) -> int | None:
    """Return the on-disk size of an upload, optionally tolerating absence."""
    try:
        return storage.size(storage.relative_upload_path(upload_id))
    except AppError as exc:
        if missing_ok and exc.code == "OTA_ARTIFACT_MISSING":
            return None
        raise


def _recover_part(db: Session, storage: OtaStorage, row: OtaUpload) -> bool:
    """Restore a ``.part`` file left behind as a package artifact by a crash.

    Completion renames the artifact before committing the package row.  If the
    process dies in that window the row still says ``uploading`` while the
    bytes sit under ``packages/<tenant>/``.  A single unreferenced artifact of
    the expected size is moved back so completion can be retried.
    """
    relative = storage.relative_upload_path(row.id)
    part = storage.resolve_stored(relative)
    if part.is_file():
        return True

    packages_dir = storage.package_path(row.tenant_id, 0).parent
    if not packages_dir.is_dir():
        return False

    referenced: set[Path] = set()
    stored_paths = db.scalars(
        select(OtaPackage.storage_path).where(OtaPackage.tenant_id == row.tenant_id)
    ).all()
    for stored in stored_paths:
        try:
            referenced.add(storage.resolve_stored(stored))
        except ValueError:
            continue

    candidates: list[Path] = []
    for candidate in packages_dir.iterdir():
        try:
            if not candidate.is_file() or candidate.suffix != ".bin":
                continue
            if candidate.stat().st_size != row.size_bytes:
                continue
        except OSError:
            continue
        if candidate in referenced:
            continue
        candidates.append(candidate)

    if len(candidates) != 1:
        if len(candidates) > 1:
            logger.warning(
                "OTA upload %s recovery ambiguous: %d unreferenced artifacts "
                "of size %s (%s); leaving them for operator review",
                row.id,
                len(candidates),
                row.size_bytes,
                ", ".join(sorted(candidate.name for candidate in candidates)),
            )
        return False
    os.replace(candidates[0], part)
    logger.warning(
        "recovered OTA upload %s from moved artifact %s", row.id, candidates[0]
    )
    return True


# ---------------------------------------------------------------------------
# Upload sessions
# ---------------------------------------------------------------------------


def get_upload(db: Session, tenant_id: int, upload_id: str) -> OtaUpload:
    row = db.scalar(
        select(OtaUpload).where(
            OtaUpload.id == upload_id,
            OtaUpload.tenant_id == tenant_id,
        )
    )
    if row is None:
        raise _upload_not_found()
    return row


def get_upload_state(
    db: Session, tenant_id: int, upload_id: str, storage: OtaStorage
) -> OtaUpload:
    """Return an upload with ``received_bytes`` reconciled to the file size."""
    row = get_upload(db, tenant_id, upload_id)
    if row.status != "uploading":
        return row
    durable = _durable_size(storage, row.id, missing_ok=True)
    # Never move the reported offset backwards: a stale or truncated file is
    # an operator problem, not proof that already-reported bytes are gone.
    if durable is not None and durable > row.received_bytes:
        row.received_bytes = durable
        db.commit()
    return row


def create_upload(
    db: Session,
    tenant_id: int,
    payload: UploadCreateIn,
    storage: OtaStorage,
    created_by: int | None = None,
) -> OtaUpload:
    """Open an upload session and create its empty ``.part`` file."""
    if payload.size_bytes > settings.ota_max_bytes:
        raise AppError(
            "VALID_BAD_INPUT",
            f"OTA 包大小超过上限 {settings.ota_max_bytes} 字节",
            status_code=422,
        )
    upload_id = str(uuid.uuid4())
    relative = storage.relative_upload_path(upload_id)
    path = storage.resolve_stored(relative)
    try:
        with open(path, "xb"):
            pass
    except FileExistsError:
        raise AppError(
            "CONFLICT_OTA_UPLOAD", "上传会话冲突", status_code=409
        ) from None
    except Exception:
        storage.delete(relative)
        raise

    row = OtaUpload(
        id=upload_id,
        tenant_id=tenant_id,
        name=payload.name,
        version=payload.version,
        file_name=payload.file_name
        or _default_file_name(payload.name, payload.version),
        size_bytes=payload.size_bytes,
        received_bytes=0,
        storage_path=relative,
        status="uploading",
        created_by=created_by,
    )
    db.add(row)
    try:
        db.commit()
    except Exception:
        db.rollback()
        storage.delete(relative)
        raise
    return row


def append_chunk(
    db: Session,
    tenant_id: int,
    upload_id: str,
    offset: int,
    data: bytes,
    storage: OtaStorage,
) -> OtaUpload:
    """Append one chunk at the durable offset and persist the new size."""
    row = get_upload(db, tenant_id, upload_id)
    if row.status != "uploading":
        raise _state_conflict("上传会话已结束", row.status)

    # Adopt the file size before checking the client offset.  A failed commit
    # after a successful append leaves the file ahead of the row; without this
    # reconciliation the session could never resume.
    durable = _durable_size(storage, row.id)
    if durable > row.received_bytes:
        row.received_bytes = durable
        db.commit()
    if offset != row.received_bytes:
        raise AppError(
            "OTA_UPLOAD_OFFSET",
            "上传偏移不匹配",
            status_code=409,
            details={"expected": row.received_bytes, "received": offset},
        )

    chunk = bytes(data)
    if len(chunk) > MAX_CHUNK_BYTES:
        raise AppError(
            "OTA_CHUNK_TOO_LARGE",
            f"单个上传分片不能超过 {MAX_CHUNK_BYTES} 字节",
            status_code=413,
            details={"max_chunk_bytes": MAX_CHUNK_BYTES},
        )
    # Bound the artifact by both its declared size and the configured maximum,
    # so a session cannot materialize more bytes than it said it would.
    max_bytes = min(row.size_bytes, settings.ota_max_bytes)
    received = storage.append(row.id, offset, chunk, max_bytes=max_bytes)
    row.received_bytes = received
    db.commit()
    return row


def abort_upload(
    db: Session, tenant_id: int, upload_id: str, storage: OtaStorage
) -> OtaUpload:
    """Discard an in-progress upload; an already aborted session is a no-op."""
    row = get_upload(db, tenant_id, upload_id)
    if row.status == "completed":
        raise _state_conflict("上传已完成", row.status)
    if row.status == "aborted":
        return row
    try:
        storage.delete(storage.relative_upload_path(row.id))
    except (OSError, ValueError) as exc:
        # Do not leave the session stuck in ``uploading`` because cleanup
        # failed; record the abort, log the orphan and report it clearly.
        row.status = "aborted"
        db.commit()
        logger.warning(
            "OTA upload %s aborted but artifact cleanup failed: %s", row.id, exc
        )
        raise AppError(
            "OTA_UPLOAD_CLEANUP_FAILED",
            "上传已中止, 但文件清理失败",
            status_code=500,
            details={"upload_id": row.id},
        ) from exc
    row.status = "aborted"
    db.commit()
    return row


def complete_upload(
    db: Session, tenant_id: int, upload_id: str, storage: OtaStorage
) -> OtaPackage:
    """Verify, sign and promote a complete upload into an OTA package."""
    row = get_upload(db, tenant_id, upload_id)
    if row.status == "completed":
        raise AppError("OTA_UPLOAD_COMPLETED", "上传已完成", status_code=409)
    if row.status != "uploading":
        raise _state_conflict("上传会话已中止", row.status)

    # Load the key before touching the artifact so a missing key leaves the
    # session intact and retryable after the operator fixes configuration.
    signing_key = load_signing_key(settings.ota_signing_key_file)

    relative = storage.relative_upload_path(row.id)
    durable = _durable_size(storage, row.id, missing_ok=True)
    if durable is None:
        if not _recover_part(db, storage, row):
            raise AppError("OTA_ARTIFACT_MISSING", "OTA 文件不存在", status_code=404)
        durable = _durable_size(storage, row.id)

    if durable != row.received_bytes:
        row.received_bytes = durable
        db.commit()
    if row.received_bytes != row.size_bytes:
        raise AppError(
            "OTA_UPLOAD_INCOMPLETE",
            "上传尚未完成",
            status_code=422,
            details={
                "received_bytes": row.received_bytes,
                "size_bytes": row.size_bytes,
            },
        )

    digest = storage.sha256_digest(relative)
    signature = sign_digest(signing_key, digest)
    file_name = row.file_name or _default_file_name(row.name, row.version)

    package = OtaPackage(
        tenant_id=row.tenant_id,
        name=row.name,
        version=row.version,
        file_name=file_name,
        size_bytes=row.size_bytes,
        sha256=digest.hex(),
        signature=signature,
        storage_path="",
        status="ready",
        created_by=row.created_by,
    )
    db.add(package)
    db.flush()
    package_id = package.id
    package_tenant = row.tenant_id
    # Set the flag before the move: os.replace can succeed and the directory
    # fsync still fail, and compensation must also cover that window.
    moved = True
    try:
        package.storage_path = storage.move_upload_to_package(
            row.id, package_tenant, package_id
        )
        row.status = "completed"
        db.commit()
    except Exception:
        db.rollback()
        if moved:
            try:
                destination = storage.package_path(package_tenant, package_id)
                if destination.exists():
                    os.replace(destination, storage.upload_path(upload_id))
            except (OSError, ValueError):
                pass
        raise
    return package


# ---------------------------------------------------------------------------
# Packages
# ---------------------------------------------------------------------------


def list_packages(
    db: Session, tenant_id: int, limit: int = 200, offset: int = 0
) -> tuple[list[OtaPackage], int]:
    total = (
        db.scalar(
            select(func.count())
            .select_from(OtaPackage)
            .where(OtaPackage.tenant_id == tenant_id)
        )
        or 0
    )
    rows = db.scalars(
        select(OtaPackage)
        .where(OtaPackage.tenant_id == tenant_id)
        .order_by(OtaPackage.created_at.desc(), OtaPackage.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return list(rows), total


def get_package(db: Session, tenant_id: int, package_id: int) -> OtaPackage:
    row = db.scalar(
        select(OtaPackage).where(
            OtaPackage.id == package_id,
            OtaPackage.tenant_id == tenant_id,
        )
    )
    if row is None:
        raise _package_not_found()
    return row


def delete_package(
    db: Session, tenant_id: int, package_id: int, storage: OtaStorage
) -> OtaPackage:
    """Delete an unreferenced package row and its artifact."""
    package = get_package(db, tenant_id, package_id)
    # SQLite does not enforce foreign keys by default, so this pre-check is
    # the guard there; PostgreSQL's foreign key covers a concurrent insert.
    jobs = db.scalar(
        select(func.count())
        .select_from(OtaJob)
        .where(OtaJob.package_id == package.id)
    )
    if jobs:
        raise AppError(
            "OTA_PACKAGE_IN_USE",
            "OTA 包仍被任务引用",
            status_code=409,
            details={"jobs": jobs},
        )
    storage_path = package.storage_path
    db.delete(package)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(
            "OTA_PACKAGE_IN_USE", "OTA 包仍被任务引用", status_code=409
        ) from None
    try:
        storage.delete(storage_path)
    except (OSError, ValueError) as exc:
        logger.warning(
            "OTA package %s row deleted but artifact %s cleanup failed: %s",
            package_id,
            storage_path,
            exc,
        )
        raise AppError(
            "OTA_PACKAGE_CLEANUP_FAILED",
            "OTA 包记录已删除, 但文件清理失败",
            status_code=500,
            details={"package_id": package_id},
        ) from exc
    return package


def public_key_pem() -> str:
    """Return the configured Ed25519 public key; 503 when unavailable."""
    return load_signing_key(settings.ota_signing_key_file).public_pem
