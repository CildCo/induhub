import hmac
import re
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from induhub.core.config import settings
from induhub.core.db import get_db
from induhub.core.errors import AppError
from induhub.core.mqtt_topics import DEFAULT_TENANT_CODE, parse_topic
from induhub.ingest.normalize import normalize_payload
from induhub.modules.device.certificate_models import DeviceCertificate
from induhub.modules.device.models import Device
from induhub.modules.device.service import (
    authenticate_device,
    has_active_credential,
    parse_device_identity,
)
from induhub.modules.device.x509 import certificate_status
from induhub.modules.event.service import record_event
from induhub.modules.shadow.schemas import ShadowOut
from induhub.modules.shadow.service import update_reported
from induhub.modules.telemetry.service import write_readings
from induhub.modules.tenant.models import Tenant

router = APIRouter(tags=["ingest"])


# Event routes are registered before the generic telemetry routes: both
# ``.../{device_code}/events`` and ``.../{tenant_code}/{device_code}`` have two
# path segments, and Starlette matches in registration order.
@router.post("/ingest/http/{device_code}/events")
def ingest_http_event(
    device_code: str,
    payload: dict,
    x_device_secret: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    device = authenticate_device(db, device_code, x_device_secret or "")
    if device is None:
        raise AppError("AUTH_DEVICE_INVALID", "设备认证失败", status_code=401)
    return {"accepted": record_event(db, device, payload)}


@router.post("/ingest/http/{tenant_code}/{device_code}/events")
def ingest_http_event_qualified(
    tenant_code: str,
    device_code: str,
    payload: dict,
    x_device_secret: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    device = authenticate_device(
        db, f"{tenant_code}/{device_code}", x_device_secret or ""
    )
    if device is None:
        raise AppError("AUTH_DEVICE_INVALID", "设备认证失败", status_code=401)
    return {"accepted": record_event(db, device, payload)}


@router.post("/ingest/http/{device_code}")
def ingest_http(
    device_code: str,
    payload: dict,
    x_device_secret: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    device = authenticate_device(db, device_code, x_device_secret or "")
    if device is None:
        raise AppError("AUTH_DEVICE_INVALID", "设备认证失败", status_code=401)
    readings = normalize_payload(payload)
    accepted = write_readings(db, device, readings)
    return {"accepted": accepted}


@router.post("/ingest/http/{tenant_code}/{device_code}")
def ingest_http_qualified(
    tenant_code: str,
    device_code: str,
    payload: dict,
    x_device_secret: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    device = authenticate_device(
        db, f"{tenant_code}/{device_code}", x_device_secret or ""
    )
    if device is None:
        raise AppError("AUTH_DEVICE_INVALID", "设备认证失败", status_code=401)
    readings = normalize_payload(payload)
    accepted = write_readings(db, device, readings)
    return {"accepted": accepted}


@router.post("/ingest/http/{device_code}/shadow/reported")
def ingest_http_shadow_reported(
    device_code: str,
    payload: dict,
    x_device_secret: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    device = authenticate_device(db, device_code, x_device_secret or "")
    if device is None:
        raise AppError("AUTH_DEVICE_INVALID", "设备认证失败", status_code=401)
    return ShadowOut.model_validate(update_reported(db, device, payload))


@router.post("/ingest/http/{tenant_code}/{device_code}/shadow/reported")
def ingest_http_shadow_reported_qualified(
    tenant_code: str,
    device_code: str,
    payload: dict,
    x_device_secret: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    device = authenticate_device(
        db, f"{tenant_code}/{device_code}", x_device_secret or ""
    )
    if device is None:
        raise AppError("AUTH_DEVICE_INVALID", "设备认证失败", status_code=401)
    return ShadowOut.model_validate(update_reported(db, device, payload))


class MqttUserIn(BaseModel):
    username: str
    # Empty when the broker authenticates an mTLS client by certificate CN
    # (``use_identity_as_username true``); the password path is unchanged.
    password: str = ""


def _is_platform_account(username: str, password: str) -> bool:
    return hmac.compare_digest(
        username.encode(), settings.mqtt_platform_username.encode()
    ) and hmac.compare_digest(
        password.encode(), settings.mqtt_platform_password.encode()
    )


# Issued CNs are exactly ``induhub-`` + 32 lowercase hex serial characters.
# Matching the exact shape keeps password-authenticated devices whose code
# happens to start with ``induhub-`` on the unchanged password path.
_CERTIFICATE_CN = re.compile(r"induhub-[0-9a-f]{32}\Z")


def _is_certificate_cn(username: str) -> bool:
    """Whether ``username`` has the exact shape of an issued certificate CN."""
    if username == settings.mqtt_platform_username:
        return False
    return _CERTIFICATE_CN.fullmatch(username) is not None


def _certificate_for_cn(
    db: Session, username: str
) -> tuple[Tenant, Device, DeviceCertificate] | None:
    """Resolve a certificate CN to its active certificate, device and tenant.

    The CN must be an unrevoked, unexpired, already-valid certificate whose
    device and tenant are both active.  The platform account is never
    resolvable this way even if an operator configures a name that happens to
    match the CN shape.
    """
    if not _is_certificate_cn(username):
        return None
    certificate = db.scalar(
        select(DeviceCertificate).where(
            DeviceCertificate.subject_cn == username
        )
    )
    if certificate is None:
        return None
    if certificate_status(certificate, datetime.now(UTC)) != "active":
        return None
    tenant = db.get(Tenant, certificate.tenant_id)
    if tenant is None or tenant.status != "active":
        return None
    device = db.get(Device, certificate.device_id)
    if (
        device is None
        or device.tenant_id != tenant.id
        or device.lifecycle_status != "active"
    ):
        return None
    return tenant, device, certificate


@router.post("/auth/mqtt/user")
def mqtt_user(payload: MqttUserIn, db: Session = Depends(get_db)):
    if _is_platform_account(payload.username, payload.password):
        return {"ok": True}
    if payload.password == "" and _is_certificate_cn(payload.username):
        if _certificate_for_cn(db, payload.username) is None:
            raise AppError("AUTH_DEVICE_INVALID", "设备认证失败", status_code=403)
        return {"ok": True}
    if authenticate_device(db, payload.username, payload.password) is None:
        raise AppError("AUTH_DEVICE_INVALID", "设备认证失败", status_code=403)
    return {"ok": True}


class MqttAclIn(BaseModel):
    username: str
    topic: str
    acc: int


# Devices may publish their own telemetry, events, reported shadow state and
# command replies. Desired/delta state and commands are platform-only.
DEVICE_PUBLISH_TYPES = {"telemetry", "event", "shadow/reported", "command_reply"}

# The platform/driver-host account may use the device topic family and the
# trusted internal ingest topics. Internal topics are dotted
# (``iot.internal.readings``), while a ``iot.internal/#`` filter uses a slash,
# so both separators are allowed. Devices never match these.
PLATFORM_TOPIC_PREFIXES = ("iot/v1/", "iot.internal.", "iot.internal/")
PLATFORM_TOPICS = {"iot.internal"}

# Mosquitto ACL access bits, matching the broker/auth contract (the vendored
# plugin README documents READ=0x01, WRITE=0x02, SUBSCRIBE=0x04; Mosquitto 2.x
# adds UNSUBSCRIBE=0x08). ``acc`` is a bitmask, so every requested bit must be
# authorized.
MOSQ_ACL_NONE = 0
MOSQ_ACL_READ = 0x01
MOSQ_ACL_WRITE = 0x02
MOSQ_ACL_SUBSCRIBE = 0x04
MOSQ_ACL_UNSUBSCRIBE = 0x08
READ_ACCESS_BITS = MOSQ_ACL_READ | MOSQ_ACL_SUBSCRIBE | MOSQ_ACL_UNSUBSCRIBE
ALL_ACCESS_BITS = READ_ACCESS_BITS | MOSQ_ACL_WRITE

# Legacy downlink topics a default-tenant device may read/subscribe to.
# Wildcards are deliberately excluded: ``iot/v1/{device}/#`` would also match
# another tenant's ``iot/v1/{device}/{other}/...`` qualified topics.
DEFAULT_DOWNLINK_SUFFIXES = ("shadow/desired", "shadow/delta", "command")


def _device_can_publish(tenant: Tenant, device: Device, topic: str) -> bool:
    identity = parse_topic(topic)
    return (
        identity is not None
        and identity.tenant_code == tenant.code
        and identity.device_code == device.code
        and identity.message_type in DEVICE_PUBLISH_TYPES
    )


def _device_can_subscribe(tenant: Tenant, device: Device, topic: str) -> bool:
    """Authorize any subscription filter under the device's own topic prefix.

    This includes ``iot/v1/{tenant}/{device}/#`` and concrete/narrow topics such
    as ``.../shadow/desired`` or ``.../shadow/#``. The legacy wildcard
    ``iot/v1/{device}/#`` stays denied because it can overlap another tenant's
    qualified topics.
    """
    if topic.startswith(f"iot/v1/{tenant.code}/{device.code}/"):
        return True
    if tenant.code != DEFAULT_TENANT_CODE:
        return False
    return any(
        topic == f"iot/v1/{device.code}/{suffix}"
        for suffix in DEFAULT_DOWNLINK_SUFFIXES
    )


def _device_can_read(tenant: Tenant, device: Device, topic: str) -> bool:
    """Authorize reading a concrete message topic for the device.

    Concrete topics are matched by parsed identity so a default device whose
    code equals another tenant's code cannot read that tenant's qualified
    topics. Filters (``#``/``+``) have no parseable identity and are only
    allowed under the exact own qualified prefix.
    """
    if "+" in topic or "#" in topic:
        return topic.startswith(f"iot/v1/{tenant.code}/{device.code}/")
    identity = parse_topic(topic)
    return (
        identity is not None
        and identity.tenant_code == tenant.code
        and identity.device_code == device.code
    )


def _device_can_access(
    tenant: Tenant, device: Device, topic: str, acc: int
) -> bool:
    """Authorize every requested ACL bit; deny empty or unknown masks."""
    if acc <= MOSQ_ACL_NONE or acc & ~ALL_ACCESS_BITS:
        return False
    if acc & MOSQ_ACL_WRITE and not _device_can_publish(tenant, device, topic):
        return False
    if acc & MOSQ_ACL_READ and not _device_can_read(tenant, device, topic):
        return False
    if acc & (MOSQ_ACL_SUBSCRIBE | MOSQ_ACL_UNSUBSCRIBE) and not (
        _device_can_subscribe(tenant, device, topic)
    ):
        return False
    return True


def _device_for_username(db: Session, username: str) -> tuple[Tenant, Device] | None:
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
    if device is None:
        return None
    return tenant, device


@router.post("/auth/mqtt/acl")
def mqtt_acl(payload: MqttAclIn, db: Session = Depends(get_db)):
    if payload.username == settings.mqtt_platform_username:
        if payload.topic in PLATFORM_TOPICS or payload.topic.startswith(
            PLATFORM_TOPIC_PREFIXES
        ):
            return {"ok": True}
        raise AppError("PERM_DENIED", "主题越权", status_code=403)
    # Resolve the password path first. A legal device code can have the exact
    # issued-CN shape (``induhub-<32 hex>``); that device must still use its
    # password credential instead of being diverted to certificate auth.
    resolved = _device_for_username(db, payload.username)
    if resolved is not None:
        tenant, device = resolved
        if device.lifecycle_status != "active":
            raise AppError("PERM_DENIED", "设备未激活或已停用", status_code=403)
        if not has_active_credential(db, device.id):
            raise AppError("PERM_DENIED", "设备凭证已吊销或过期", status_code=403)
    elif _is_certificate_cn(payload.username):
        # The client certificate *is* the credential: no device secret exists
        # for an mTLS device, so ``has_active_credential`` is skipped.  The
        # resolver still enforces active certificate, device and tenant.
        certificate = _certificate_for_cn(db, payload.username)
        if certificate is None:
            raise AppError("AUTH_DEVICE_INVALID", "设备认证失败", status_code=403)
        tenant, device, _certificate = certificate
    else:
        raise AppError("AUTH_DEVICE_INVALID", "设备认证失败", status_code=403)
    # ``acc`` is a Mosquitto bitmask. Every requested bit is authorized
    # independently: WRITE uses the exact-identity publish allowlist, READ uses
    # the device's own topic prefix, and SUBSCRIBE/UNSUBSCRIBE use the own
    # downlink filter. The request is allowed only when all requested bits pass.
    if not _device_can_access(tenant, device, payload.topic, payload.acc):
        raise AppError("PERM_DENIED", "主题越权", status_code=403)
    return {"ok": True}
