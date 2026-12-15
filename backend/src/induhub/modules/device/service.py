from datetime import UTC, datetime, timedelta

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from induhub.core.config import settings
from induhub.core.csv_import import read_csv_rows
from induhub.core.errors import AppError
from induhub.core.mqtt_topics import DEFAULT_TENANT_CODE
from induhub.core.security import verify_password
from induhub.modules.command.models import DeviceCommand
from induhub.modules.device.models import (
    Device,
    DeviceCredential,
    hashed_secret,
    new_secret,
)
from induhub.modules.device.schemas import DeviceCode, DeviceImportIn
from induhub.modules.product.models import Product
from induhub.modules.quota import service as quota_service
from induhub.modules.shadow.models import DeviceShadow
from induhub.modules.site.models import Site
from induhub.modules.telemetry.models import ReadingLatest
from induhub.modules.tenant.models import Tenant

DEVICE_IMPORT_MAX_ROWS = 1000
# ``events`` would shadow the qualified telemetry route
# ``/ingest/http/{tenant_code}/{device_code}`` for the legacy event route
# ``/ingest/http/{device_code}/events``.
RESERVED_DEVICE_CODES = frozenset({"events"})
_NAME_MAX = 128

_CODE_ADAPTER = TypeAdapter(DeviceCode)



def parse_device_identity(value: str) -> tuple[str, str]:
    """Split a device identity into ``(tenant_code, device_code)``.

    Unqualified identities belong to the default tenant so P0 clients keep
    working unchanged.
    """
    if "/" in value:
        tenant_code, device_code = value.split("/", 1)
        return tenant_code, device_code
    return DEFAULT_TENANT_CODE, value


def _as_utc(value: datetime) -> datetime:
    """Treat naive timestamps (as SQLite returns them) as UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _normalize_expiry(expires_at: datetime | None) -> datetime | None:
    if expires_at is None:
        return None
    return _as_utc(expires_at)


def has_active_credential(db: Session, device_id: int) -> bool:
    """True when the device has a credential that is neither revoked nor expired.

    A device may hold several credentials; a single usable one is enough.
    SQLite returns naive timestamps, which ``_as_utc`` treats as UTC.
    """
    credentials = db.scalars(
        select(DeviceCredential).where(
            DeviceCredential.device_id == device_id,
            DeviceCredential.revoked.is_(False),
        )
    ).all()
    now = datetime.now(UTC)
    return any(
        credential.expires_at is None or _as_utc(credential.expires_at) > now
        for credential in credentials
    )


def issue_credential(
    db: Session,
    device_id: int,
    name: str = "default",
    expires_at: datetime | None = None,
) -> tuple[DeviceCredential, str]:
    device = db.get(Device, device_id)
    if device is None:
        raise AppError("NOT_FOUND_DEVICE", "设备不存在", status_code=404)
    if device.lifecycle_status not in {"pre_registered", "active"}:
        raise AppError(
            "CONFLICT_DEVICE_STATE",
            "仅预注册或已激活设备可以签发凭证",
            status_code=409,
            details={"current": device.lifecycle_status},
        )
    secret = new_secret()
    credential = DeviceCredential(
        tenant_id=device.tenant_id,
        device_id=device_id,
        type="secret",
        name=name,
        secret_hash=hashed_secret(secret),
        expires_at=_normalize_expiry(expires_at),
    )
    db.add(credential)
    db.commit()
    return credential, secret


def revoke_credential(db: Session, device_id: int, credential_id: int) -> None:
    credential = db.get(DeviceCredential, credential_id)
    if credential is None or credential.device_id != device_id:
        raise AppError("NOT_FOUND_CREDENTIAL", "凭证不存在", status_code=404)
    credential.revoked = True
    db.commit()


def authenticate_device(db: Session, username: str, password: str) -> Device | None:
    tenant_code, device_code = parse_device_identity(username)
    tenant = db.scalar(select(Tenant).where(Tenant.code == tenant_code))
    if tenant is None or tenant.status != "active":
        return None
    device = db.scalar(
        select(Device).where(
            Device.tenant_id == tenant.id,
            Device.code == device_code,
        )
    )
    if device is None or device.lifecycle_status != "active":
        return None
    credentials = db.scalars(
        select(DeviceCredential).where(
            DeviceCredential.device_id == device.id,
            DeviceCredential.revoked.is_(False),
        )
    ).all()
    now = datetime.now(UTC)
    for credential in credentials:
        if credential.expires_at is not None and _as_utc(credential.expires_at) <= now:
            continue
        if verify_password(password, credential.secret_hash):
            credential.last_used_at = now
            db.commit()
            return device
    return None


def mark_offline_devices(db: Session, threshold_minutes: int = 5) -> int:
    cutoff = datetime.now(UTC) - timedelta(minutes=threshold_minutes)
    if db.get_bind().dialect.name == "sqlite":
        cutoff = cutoff.replace(tzinfo=None)
    result = db.execute(
        update(Device)
        .where(
            Device.connectivity_status == "online",
            Device.last_seen_at.is_not(None),
            Device.last_seen_at < cutoff,
        )
        .values(connectivity_status="offline")
        .execution_options(synchronize_session=False)
    )
    db.commit()
    return result.rowcount or 0


def _valid_code(raw: str) -> str | None:
    try:
        return _CODE_ADAPTER.validate_python(raw.strip())
    except ValidationError:
        return None


def _valid_name(raw: str) -> str | None:
    name = raw.strip()
    return name if 0 < len(name) <= _NAME_MAX else None


def _failed(row: int, code: str, error: str) -> dict:
    return {"row": row, "code": code, "status": "failed", "error": error}


def import_devices(db: Session, tenant_id: int, payload: DeviceImportIn) -> dict:
    """Bulk-create devices from a mapped CSV.

    Validation, duplicate and existing-code decisions are made before any row
    is written so the quota check can reject the whole batch. Each creation
    then runs in its own SAVEPOINT: a row that loses a race to a concurrent
    create fails alone while the rest of the batch commits.
    """
    mapping = payload.mapping
    rows = read_csv_rows(
        payload.csv,
        {
            "code": mapping.code,
            "name": mapping.name,
            "product_code": mapping.product_code,
            "site_code": mapping.site_code,
        },
        max_rows=DEVICE_IMPORT_MAX_ROWS,
    )

    candidate_codes = {
        row["code"].strip() for row in rows if row["code"].strip()
    }
    product_codes = {
        row["product_code"].strip() for row in rows if row["product_code"].strip()
    }
    site_codes = {
        (row.get("site_code") or "").strip()
        for row in rows
        if (row.get("site_code") or "").strip()
    }
    products = {
        product.code: product
        for product in db.scalars(
            select(Product).where(
                Product.tenant_id == tenant_id,
                Product.code.in_(product_codes),
            )
        ).all()
    }
    sites = {
        site.code: site
        for site in db.scalars(
            select(Site).where(
                Site.tenant_id == tenant_id,
                Site.code.in_(site_codes),
            )
        ).all()
    }
    existing_devices = {
        device.code: device
        for device in db.scalars(
            select(Device).where(
                Device.tenant_id == tenant_id,
                Device.code.in_(candidate_codes),
            )
        ).all()
    }

    results: list[dict] = []
    pending: list[tuple[int, str, str, int, int | None, bool]] = []
    seen: set[str] = set()

    for index, row in enumerate(rows, start=1):
        raw_code = row["code"].strip()
        code = _valid_code(raw_code)
        if code is None:
            results.append(_failed(index, raw_code, "设备编码不合法"))
            continue
        if code in seen:
            results.append(_failed(index, code, "CSV 内设备编码重复"))
            continue
        seen.add(code)
        if code in RESERVED_DEVICE_CODES or code == settings.mqtt_platform_username:
            results.append(_failed(index, code, "设备编码为保留名称"))
            continue
        name = _valid_name(row["name"])
        if name is None:
            results.append(_failed(index, code, "名称不能为空"))
            continue
        product = products.get(row["product_code"].strip())
        if product is None:
            results.append(_failed(index, code, "产品不存在"))
            continue
        site_id: int | None = None
        raw_site_code = (row.get("site_code") or "").strip()
        if raw_site_code:
            site = sites.get(raw_site_code)
            if site is None:
                results.append(_failed(index, code, "站点不存在"))
                continue
            site_id = site.id
        existing = existing_devices.get(code)
        if existing is not None:
            if payload.skip_existing:
                results.append(
                    {
                        "row": index,
                        "code": code,
                        "status": "skipped",
                        "device_id": existing.id,
                    }
                )
            else:
                results.append(_failed(index, code, "设备编码已存在"))
            continue
        pending.append((index, code, name, product.id, site_id, product.auto_activate))
        results.append({})

    # One tenant lock covers both the quota decision and every insert. A batch
    # that would exceed ``max_devices`` is rejected before creating anything.
    quota_service.lock_tenant(db, tenant_id)
    quota_service.ensure_capacity(db, tenant_id, "max_devices", len(pending))

    created = skipped = failed = 0
    for row, code, name, product_id, site_id, auto_activate in pending:
        device = Device(
            tenant_id=tenant_id,
            product_id=product_id,
            site_id=site_id,
            code=code,
            name=name,
            lifecycle_status="active" if auto_activate else "pre_registered",
            connectivity_status="offline",
        )
        try:
            with db.begin_nested():
                db.add(device)
                db.flush()
        except IntegrityError:
            results[row - 1] = _failed(row, code, "设备编码已存在")
        else:
            results[row - 1] = {
                "row": row,
                "code": code,
                "status": "created",
                "device_id": device.id,
            }
    db.commit()

    for result in results:
        if result["status"] == "created":
            created += 1
        elif result["status"] == "skipped":
            skipped += 1
        else:
            failed += 1
    return {
        "items": results,
        "created": created,
        "skipped": skipped,
        "failed": failed,
    }


def commissioning_summary(db: Session, device: Device) -> dict:
    """Connection setup and first-traffic checks for the commissioning card."""
    tenant = db.get(Tenant, device.tenant_id)
    tenant_code = tenant.code if tenant is not None else DEFAULT_TENANT_CODE

    credential_count = int(
        db.scalar(
            select(func.count())
            .select_from(DeviceCredential)
            .where(
                DeviceCredential.tenant_id == device.tenant_id,
                DeviceCredential.device_id == device.id,
                DeviceCredential.revoked.is_(False),
            )
        )
        or 0
    )
    latest_received_at = db.scalar(
        select(func.max(ReadingLatest.received_ts)).where(
            ReadingLatest.tenant_id == device.tenant_id,
            ReadingLatest.device_id == device.id,
        )
    )
    has_telemetry = latest_received_at is not None
    has_command = (
        db.scalar(
            select(DeviceCommand.id)
            .where(
                DeviceCommand.tenant_id == device.tenant_id,
                DeviceCommand.device_id == device.id,
            )
            .limit(1)
        )
        is not None
    )
    last_command_status = db.scalar(
        select(DeviceCommand.status)
        .where(
            DeviceCommand.tenant_id == device.tenant_id,
            DeviceCommand.device_id == device.id,
        )
        .order_by(DeviceCommand.requested_at.desc(), DeviceCommand.id.desc())
        .limit(1)
    )
    has_shadow = (
        db.scalar(
            select(DeviceShadow.id)
            .where(
                DeviceShadow.tenant_id == device.tenant_id,
                DeviceShadow.device_id == device.id,
            )
            .limit(1)
        )
        is not None
    )

    return {
        "device": {
            "id": device.id,
            "code": device.code,
            "name": device.name,
            "lifecycle_status": device.lifecycle_status,
            "connectivity_status": device.connectivity_status,
        },
        "endpoints": {
            "http_ingest": f"/api/v1/ingest/http/{device.code}",
            "mqtt_topic": f"iot/v1/{tenant_code}/{device.code}/telemetry",
            "mqtt_unqualified_topic": f"iot/v1/{device.code}/telemetry",
        },
        "checks": {
            "active": device.lifecycle_status == "active",
            "credential": credential_count > 0,
            "telemetry": has_telemetry,
            "command": has_command,
            "shadow": has_shadow,
        },
        "latest_received_at": latest_received_at,
        "last_command_status": last_command_status,
        "credential_count": credential_count,
    }
